"""Where the parts meet: a bot asks, the person is told, the person decides, the bot hears of it."""

import html
import http.client
import json
import os
import re
import secrets
import socket
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote, urlsplit

from jh import audit
from jh.timeutil import iso, parse, utc_now
from kabootar import carry, ledger, notices, push, store
from kabootar.signin import Codes
from kabootar.telegram import IST, clock, describe, expired, title, verb

DESKS = Path(os.environ.get("KABOOTAR_DESKS", "/run/kabootar-desk"))
MOST_PEOPLE = int(os.environ.get("KABOOTAR_MOST_PEOPLE", "5"))
AUDIT_EVERY = 15 * 60
LATE = {None: 3, "started": 12, "apply": 30}  # minutes after a yes until the bot is asked why nothing happened: not started, started, a long form
NUDGES = 4  # then the person has been told and nothing more is said
SIGN_IN_AGAIN = 120  # seconds between looks whether they are signed in, for a yes that waits for it
HERE = 7  # seconds since a device last had the conversation on screen: then nothing rings for a line in it
NIGHT, MORNING = 23, 7  # hours, Indian time
UP = 20 * 60  # seconds since a device last asked for something: they are awake
SOON = 3  # hours before requests run out of time that the person is told, once
SITES = {"linkedin": "LinkedIn", "naukri": "Naukri", "indeed": "Indeed", "glassdoor": "Glassdoor"}


class DeskError(Exception):
    def __init__(self, text, status=502):
        super().__init__(text)
        self.status = status


class Line(http.client.HTTPConnection):
    """HTTP over a Unix socket."""

    def __init__(self, path, timeout):
        super().__init__("desk", timeout=timeout)
        self.path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class Hub:
    def __init__(self, public_url):
        self.url = public_url
        self.codes = Codes()
        self.telegram = None  # set when there is a Telegram bot
        self.active = {}  # person -> when a device of theirs last asked for anything
        self.here = {}  # person -> when a device last showed them the conversation

    # ------------------------------------------------------------ the person's desk

    def desk(self, person, path, body=None, timeout=200):
        """Ask the server that runs under the person's own account. Returns JSON, or bytes for a GET."""
        line = Line(DESKS / store.person(person)["unix_user"] / "desk.sock", timeout)
        try:
            line.request("GET" if body is None else "POST", f"/{path}", None if body is None else json.dumps(body).encode())
            answer = line.getresponse()
            content = answer.read()
            if body is None and answer.status == 200:
                return content
            result = json.loads(content)
        except (OSError, http.client.HTTPException, ValueError) as error:
            raise DeskError("I can't reach your files right now. Try again in a minute.", 503) from error
        finally:
            line.close()
        if answer.status != 200:
            raise DeskError(result.get("error", "something went wrong"), answer.status)
        return result

    def live(self, person, what="live"):
        """The lines of one of the desk's streams (kabootar/live.py, kabootar/watch.py), one by one."""
        line = Line(DESKS / store.person(person)["unix_user"] / "desk.sock", 40)  # it gives a sign of life every 15 seconds
        try:
            line.request("GET", f"/{what}")
            answer = line.getresponse()
            if answer.status == 200:
                yield from iter(answer.readline, b"")
            elif answer.status == 404:  # nothing of the kind here: the app does without
                yield b'{"at": "none"}\n'
        except (OSError, http.client.HTTPException) as error:
            raise ConnectionError(str(error)) from error
        finally:
            line.close()

    # ------------------------------------------------------------ the bot's side

    def act(self, person, op, fields):
        """One request from a bot through the socket."""
        if op == "said":
            return self.said(person, str(fields["text"]), str(fields.get("chat") or "home"))
        if op == "stopped":  # the person took the browser over while it was being sent
            ledger.stopped(person, int(fields["id"]))
            self.in_telegram("refresh", person, int(fields["id"]))
            return {}
        if op == "stuck":  # their own desk could not send what they approved
            event = ledger.get(person, int(fields["id"]))
            store.put_meta(f"stuck:{person}:{event['id']}", str(fields["text"])[:400])
            self.in_telegram("settle", person, event["id"], str(fields["text"])[:400], final=False)
            return self.notify(person, f"Not sent: {title(event)}", str(fields["text"])[:400], f"#/approve/{event['id']}", f"ask-{event['id']}")
        if op == "covers":
            return self.covers(person, fields["what"])
        if op not in ledger.ASKED_BY_BOT:
            raise ledger.Refused(f"a bot cannot do {op!r}")
        result = getattr(ledger, op)(person, **fields)
        if op == "propose":
            result["link"] = f"#/approve/{result['id']}"  # what the bot can link to in a chat of the app
            if "replaced" in result:
                self.in_telegram("settle", person, result["replaced"], "Replaced by a newer version.")
                self.desk(person, "doc/heir", {"was": result["replaced"], "id": result["id"]})
                notices.settled(person, result["replaced"])
            if result["needs_approval"] and not result["existing"]:
                event = ledger.get(person, result["id"])
                self.in_telegram("ask", person, event)
                self.ring_for(person, event)
        elif op == "done":
            self.in_telegram("settle", person, int(fields["id"]), f"✅ Sent, {clock()}")
            event = ledger.get(person, int(fields["id"]))
            self.notify(person, f"Sent: {title(event)}", event["card"].get("seen") or "It went out as you approved it.", f"#/approve/{event['id']}", f"ask-{event['id']}")
        elif op == "withdraw":
            self.in_telegram("settle", person, int(fields["id"]), "I took this one back: it no longer makes sense.")
            notices.settled(person, int(fields["id"]))
        return result

    def covers(self, person, what):
        """May the browser do this now? Only an outward step needs a yes, and then one that was started and fits."""
        asked = re.match(r"Allow this on (\S+)\?\s+(.*)", what, re.DOTALL)
        site, step = (asked[1], asked[2]) if asked else ("", what)
        if not audit.is_outward({"outcome": "unasked", "action": step}) and not audit.CONNECT.match(re.sub(r'^.*?"', "", step)):
            return {"allow": True}
        with ledger.opened(person) as conn:
            if not audit.covered(conn, utc_now(), step):
                return {"allow": False}
        under_way = [event for event in ledger.list(person, state="approved")["events"] if event["started_at"]]
        return {"allow": any(event["kind"] != "apply" or same_site(site, form_address(event)) for event in under_way)}  # an application's yes is for its own form

    def in_telegram(self, what, *args, **more):
        """Telegram is a second window on the ledger: if it is down, nothing else stops."""
        if self.telegram:
            try:
                getattr(self.telegram, what)(*args, **more)
            except Exception as error:  # noqa: BLE001
                print(f"telegram {what}: {error}", flush=True)

    def notify(self, person, title, body, page, tag, event=None, act=None):
        """Ring every device of theirs that asked for it."""
        notices.add(person, title, body, page, tag, event, act)
        if not self.asleep(person):
            threading.Thread(target=push.send, args=(person, self.url), daemon=True).start()
        return {}

    def asleep(self, person):
        """At night nothing rings, unless they are up, or want it to. What came meanwhile rings once in the morning (`wake_up`)."""
        hour = datetime.now(IST).hour
        return (hour >= NIGHT or hour < MORNING) and time.time() - self.active.get(person, 0) > UP and not store.get_state(person).get("loud")

    def wake_up(self, person):
        """What arrived in the night and no device has shown yet."""
        today = datetime.now(IST).strftime("%Y-%m-%d")
        if self.asleep(person) or store.get_meta(f"woken:{person}") == today or datetime.now(IST).hour < MORNING:
            return
        store.put_meta(f"woken:{person}", today)
        newest = store.one("SELECT MAX(id) FROM notices WHERE person = ? AND at > ?", person, time.time() - 12 * 3600)[0]
        if newest and store.one("SELECT 1 FROM push WHERE person = ? AND told < ?", person, newest):
            threading.Thread(target=push.send, args=(person, self.url), daemon=True).start()

    def interviews(self, person):
        """The evening before an interview and an hour before it."""
        for soon in self.desk(person, "interviews", {"hours": 16})["coming"]:
            at = parse(soon["at"])
            left = at - utc_now()
            when = "hour" if left < timedelta(minutes=75) else "day"
            name = f"interview:{person}:{soon['id']}:{soon['at']}:{when}"
            if store.get_meta(name) or (when == "day" and datetime.now(IST).hour < 17 and left > timedelta(hours=6)):
                continue
            store.put_meta(name, "told")
            local = at.astimezone(IST)
            self.notify(person, f"Interview at {local.strftime('%-I:%M %p').lower()}{'' if local.date() == datetime.now(IST).date() else ' tomorrow'}: {soon['company'] or soon['title']}",
                        "Your brief is ready: who you meet, what they ask, what to say.", f"#/round/{soon['id']}", f"interview-{soon['id']}")

    def ring_for(self, person, event):
        """A request, with its exact words; a short message can be answered on the notification itself."""
        words = event["body"] or ""
        short = event["kind"] != "apply" and bool(words) and len(words) <= notices.SHORT and not event["card"].get("attachments") and not self.before_yes(person, event)
        body = words if short else notices.plain(event["reason"] or event["summary"] or words)[:300]
        if short and event["card"].get("subject"):
            body = f"{event['card']['subject']}\n{words}"
        self.notify(person, title(event), body, f"#/approve/{event['id']}", f"ask-{event['id']}", event["id"], verb(event) if short else None)

    def said(self, person, text, chat):
        """The bot wrote something, in the app or in Telegram: the phone rings, unless they are reading along."""
        if time.time() - self.here.get(person, 0) < HERE:
            return {}
        return self.notify(person, "Kabootar", notices.plain(text)[:400], f"#/chat/{chat}", f"chat-{chat}")

    # ------------------------------------------------------------ the person's side

    def decide(self, person, event_id, yes, by, body=None, subject=None, seen=None, plain=False, again=False):
        event = ledger.get(person, event_id)
        if yes and event["kind"] == "apply" and event["state"] == "proposed":
            form = json.loads(body or event["body"] or "{}")
            made = self.desk(person, "doc/finish", {"id": event_id, "seen": seen})
            body = json.dumps({**form, **{key: value for key, value in made.items() if key != "fields"}}, ensure_ascii=False)
        event = ledger.decide(person, event_id, yes, by, body, subject, plain, again)
        self.tell_decided(person, event, yes)
        return event

    def tell_decided(self, person, event, yes):
        notices.settled(person, event["id"])
        where = "in the app" if (event["approved_by"] or "").startswith("app") else "here"
        changed = " with your changes" if event["card"].get("changed_by_person") else ""
        line = f"✅ You said yes {where}{changed}, {clock()}" if yes else f"Skipped, {clock()}"
        self.in_telegram("settle", person, event["id"], line, undo=yes, final=not yes)

    def send_own(self, person, kind, contact, body, reason, card, subject=None, plain=False):
        event = ledger.send_own(person, "app", kind, f"contact:{int(contact)}", body, reason, card, subject, plain)
        return event

    def by_hand(self, person, event_id):
        event = ledger.by_hand(person, event_id)
        self.in_telegram("settle", person, event_id, f"✅ You sent this one yourself, {clock()}")
        if event["target"].startswith("job:"):
            self.desk(person, "app", {"act": "sent", "job": event["target"].removeprefix("job:")})
        self.desk(person, "wake", {"id": f"by-hand-{event_id}", "note": (
            f"[Kabootar app] The person submitted application {event_id} ({event['target']}) themselves on the site. It is recorded as applied, today. Never submit it again. "
            "Say nothing about it unless something is missing.")})
        return event

    def never(self, person, contact, on):
        """The person never wants this one contacted, or changed their mind. Said to the ledger, which the bot can't write, and to its own list."""
        who = self.desk(person, "contact", {"id": contact, "never": on})
        for event_id in ledger.set_never(person, contact, who if on else None):
            self.in_telegram("settle", person, event_id, f"Stopped: never contact {who['name']}.")
        return {"never": on}

    def undecide(self, person, event_id):
        by_hand = ledger.get(person, event_id)
        ledger.undecide(person, event_id)
        if by_hand["state"] == "done" and by_hand["target"].startswith("job:"):
            self.desk(person, "app", {"act": "unsent", "job": by_hand["target"].removeprefix("job:")})
        event = ledger.get(person, event_id)
        self.in_telegram("refresh", person, event_id)
        return event

    def again(self, person, event_id):
        """A request that ran out of time: the bot looks whether it still makes sense, and asks anew."""
        event = ledger.get(person, event_id)
        if event["state"] != "proposed" or not expired(event):
            raise ledger.Refused("this one is still open: you can answer it now")
        self.desk(person, "wake", {"id": f"again-{event_id}-{int(time.time() // 3600)}", "note": (
            f"[Kabootar app] The person asked for request {event_id} after all; it had run out of time ({event['kind']}, {event['target']}: {event['summary'] or event['reason']}). "
            "Check that it still makes sense (the posting is open, the person is still the right one, nothing was sent already), then propose it again. If it makes no sense any more, "
            "tell them why in one sentence.")})

    def waiting(self, person):
        return sum(ledger.ready(event) and not expired(event) for event in ledger.list(person, state="proposed")["events"])

    # ------------------------------------------------------------ people

    def invite(self, person=None, name="", days=7):
        """A link that lets one new person in, or gives someone who is here a new way to sign in."""
        return f"{self.url}/join/{self.codes.put(None, 'invite', {'person': person, 'name': name}, days * 86400)}"

    def new_person(self, name):
        """A place for someone who used an invite. deploy/person.sh makes their account from the request file."""
        if len(store.people()) >= MOST_PEOPLE:
            raise ledger.Refused(f"This server has room for {MOST_PEOPLE} people, and it's full.")
        base = re.sub(r"[^a-z0-9]", "", name.lower().split()[0] if name.split() else "")[:12]
        base = base if re.match(r"[a-z]{2}", base) else "friend"
        person = next(slug for slug in (base, *(f"{base}{number}" for number in range(2, 99))) if not store.person(slug))
        store.add_person(person, name.strip()[:60], f"kb-{person}")
        folder = store.HOME / "requests"
        folder.mkdir(exist_ok=True)
        (folder / person).write_text(name.strip()[:60] + "\n")
        return person

    def telegram_link(self, person, renew=False):
        """The person's made-up bot token; made on first use."""
        row = store.one("SELECT token FROM telegram_links WHERE person = ?", person)
        if row is None:
            number = (self.telegram.token if self.telegram else "0").split(":")[0]
            store.run("INSERT INTO telegram_links (person, token) VALUES (?, ?)", person, f"{number}:here-{secrets.token_urlsafe(24)}")
            row = store.one("SELECT token FROM telegram_links WHERE person = ?", person)
        return row["token"]

    def say_in_telegram(self, person, text, files=()):
        """The person writes in their Telegram chat from the app. A bot can't post as them, so the chat shows what they wrote as
        a quote, and their bot gets it like any other message of theirs."""
        chat = self.telegram and self.telegram.chat(person)
        if not chat or not (text or files):
            raise ledger.Refused("nothing to say" if chat else "Telegram isn't connected yet")
        self.telegram.from_app(person, chat, text, [(str(file["name"]), str(file.get("type") or ""), self.desk(person, f"kept/{quote(str(file['url']))}")) for file in files])
        return {}

    def telegram_off(self, person):
        """Only the app from now on. Connecting it again is the same as the first time."""
        self.desk(person, "telegram/off", {})
        store.run("UPDATE telegram_links SET chat = NULL WHERE person = ?", person)
        store.run("DELETE FROM telegram_asks WHERE person = ?", person)
        return {}

    def telegram_linked(self, person, chat):
        self.desk(person, "telegram", {"token": self.telegram_link(person), "chat": chat})
        self.in_telegram("catch_up", person)

    # ------------------------------------------------------------ in the background

    def release(self):
        """Tell the bot of a yes once it can no longer be called back. A bot that does not answer is told again."""
        while True:
            for row in ledger.due_releases():
                try:
                    event = ledger.get(row["person"], row["event"])
                    if event["state"] == "approved" and not event["started_at"] and self.waits_for_sign_in(row["person"], event):
                        store.run("UPDATE releases SET at = ? WHERE person = ? AND event = ?", time.time() + SIGN_IN_AGAIN, row["person"], row["event"])
                        continue
                    if event["state"] == "approved" and not event["started_at"]:
                        self.deliver(row["person"], event, f"yes-{row['event']}-{event['approved_at']}", yes_note(event))
                    store.run("DELETE FROM releases WHERE person = ? AND event = ?", row["person"], row["event"])
                    self.in_telegram("settle", row["person"], row["event"], f"✅ You said yes, {clock()}. I'm on it.", final=False)
                except Exception as error:  # noqa: BLE001 - one request that can't be told must not keep everyone else's waiting
                    print(f"release {row['person']} {row['event']}: {error}", flush=True)
                    store.run("UPDATE releases SET at = ? WHERE person = ? AND event = ?", time.time() + 60, row["person"], row["event"])
            time.sleep(1)

    def deliver(self, person, event, name, note):
        """A LinkedIn message is sent by a program that checks whose thread it is in (kabootar/carry.py); all else by the bot."""
        if event["kind"] in carry.KINDS:
            answer = self.desk(person, "carry", {"id": event["id"]})
            if answer["taken"]:
                return
            note = (f"[Kabootar app] The person said yes to request {event['id']} ({event['target']}), but {answer['why']}. Messages on LinkedIn are sent by a program, never by you: find the right profile or thread "
                    f"(read only), write it down with `jh contact set CONTACT_ID profile_url=URL`, and it goes by itself within minutes. For somebody who isn't a connection, `jh act withdraw {event['id']}` and propose the same words again with --thread URL.")
        self.desk(person, "wake", {"id": name, "note": note})

    def chase(self):
        """A yes must not get lost: the bot is asked again, and the person hears that it has not gone out yet."""
        while True:
            for person in store.people():
                try:
                    self.late(person["id"])
                except Exception as error:  # noqa: BLE001 - tried again in a minute
                    print(f"late {person['id']}: {error}", flush=True)
            time.sleep(60)

    def late(self, person):
        for event in ledger.tidy(person):
            self.notify(person, f"Still send this? {title(event)}", "You said yes days ago and it never went out. Have a look and say yes again, or skip it.", f"#/approve/{event['id']}", f"ask-{event['id']}")
            self.in_telegram("refresh", person, event["id"])
        held = {row["event"] for row in store.every("SELECT event FROM releases WHERE person = ?", person)}  # called back in time, or waiting for a sign-in
        for event in ledger.list(person, state="approved")["events"]:
            since = event["started_at"] or event["hold_until"] or event["approved_at"]
            if event["id"] in held or event["direction"] != "out":
                continue
            limit = LATE["apply" if event["kind"] == "apply" else "started"] if event["started_at"] else LATE[None]
            name = f"late:{person}:{event['id']}:{'started' if event['started_at'] else 'waiting'}"
            asked = int(store.get_meta(name) or 0)
            minutes = (utc_now() - parse(since)).total_seconds() / 60
            if asked >= NUDGES or minutes < limit * 2 ** asked:
                continue
            store.put_meta(name, str(asked + 1))
            name = f"late-{event['id']}-{event['approved_at']}-{'s' if event['started_at'] else 'w'}{asked}"
            if event["started_at"]:
                self.desk(person, "wake", {"id": name, "note": late_note(event, round(minutes))})
            else:
                self.deliver(person, event, name, late_note(event, round(minutes)))
            if asked == 1:
                self.notify(person, f"Not sent yet: {title(event)}", f"You said yes {round((utc_now() - parse(event['approved_at'])).total_seconds() / 60)} minutes ago. I'm still at it, and I'll tell you when it's out.",
                            f"#/approve/{event['id']}", f"ask-{event['id']}")

    def signed_out(self, person, site, fresh=False):
        """Whether their browser is signed out of a site for certain: when nobody knows, nothing waits for it."""
        try:
            return site is not None and self.desk(person, "status", {"fresh": fresh})["sites"].get(site) is False
        except (DeskError, KeyError):
            return False

    def waits_for_sign_in(self, person, event):
        """A yes to something their account is needed for stays here until they are signed in, as long as a yes is good for."""
        too_old = parse(event["approved_at"] or event["created_at"]) + timedelta(hours=ledger.policy(person)["approval_ttl_hours"]) < utc_now()
        return not too_old and self.signed_out(person, event["site"]) and self.signed_out(person, event["site"], fresh=True)

    def before_yes(self, person, event):
        """What they should know before a yes, for where only words can be shown (Telegram)."""
        words = []
        if self.signed_out(person, event["site"]):
            words.append(f"{SITES[event['site']]} is signed out. You can say yes now: it goes once you sign in, in the app.")
        if event["kind"] == "connect" and ledger.notes_left(person) == 0:
            words.append(f"LinkedIn's {ledger.NOTES_A_MONTH} notes for this month are used. Open the app to send this one without a note.")
        return " ".join(words)

    def running_out(self, person):
        """Requests that end within a few hours: said once, together."""
        told = json.loads(store.get_meta(f"running-out:{person}") or "[]")
        limit = iso(utc_now() + timedelta(hours=SOON))
        ending = [event for event in ledger.list(person, state="proposed")["events"] if ledger.ready(event) and not expired(event) and event["expires_at"] and event["expires_at"] < limit]
        if any(event["id"] not in told for event in ending):
            many = len(ending) > 1
            self.notify(person, f"{len(ending)} requests run out soon" if many else f"Runs out soon: {title(ending[0])}", "; ".join(title(event) for event in ending[:6]),
                        "#/approve/all" if many else f"#/approve/{ending[0]['id']}", "ending")
            store.put_meta(f"running-out:{person}", json.dumps([event["id"] for event in ending]))

    def watch(self):
        """The audit: outward steps in the browser with no yes behind them go to the person directly."""
        while True:
            for person in store.people():
                self.in_telegram("catch_up", person["id"])
                for look in (self.running_out, self.wake_up, self.interviews):
                    try:
                        look(person["id"])
                    except Exception as error:  # noqa: BLE001 - tried again next time
                        print(f"{look.__name__} {person['id']}: {error}", flush=True)
                settings = json.loads(store.get_meta(f"audit:{person['id']}") or "{}")
                if not settings:
                    continue
                try:
                    folder = ledger.home(person["id"])
                    with ledger.LOCK:
                        found = audit.run(folder, settings, utc_now())
                    if found.get("uncovered") and self.telegram and self.telegram.chat(person["id"]):
                        self.telegram.call("sendMessage", chat_id=self.telegram.chat(person["id"]), text=audit.summary(found))
                    if found.get("uncovered"):
                        self.notify(person["id"], "I did something without your yes", audit.summary(found), "#/chat/home", "audit")
                        self.desk(person["id"], "wake", {"id": f"audit-{int(time.time())}", "note": audit.summary(found)})
                    audit.mark_read(folder, found)
                except Exception as error:  # noqa: BLE001 - tried again next time: the lines are not marked as read
                    print(f"audit {person['id']}: {error}", flush=True)
            time.sleep(AUDIT_EVERY)


def form_address(event):
    try:
        return json.loads(event["body"] or "{}").get("url") or ""
    except ValueError:
        return ""


def same_site(site, address):
    """The form's own site: jobs.acme.com and apply.acme.com are one, acme.wd5.myworkdayjobs.com and other.wd5.myworkdayjobs.com are not."""
    host = urlsplit(address).hostname or ""
    shared = any(name in host for name in ("myworkdayjobs", "greenhouse", "lever", "ashbyhq", "smartrecruiters", "oraclecloud", "successfactors"))
    return bool(site and host) and (site == host if shared else site.split(".")[-2:] == host.split(".")[-2:])


def yes_note(event):
    text, _ = describe(event)
    plain = html.unescape(re.sub(r"<[^>]+>", "", text))[:1500]
    changed = " Send the request without a note." if event["card"].get("without_note") else " They changed the wording, so use exactly what start returns." if event["card"].get("changed_by_person") else ""
    changed += " Is its form open and filled in already: don't fill it in again, compare it with what start returns, correct what differs, and submit." if event["kind"] == "apply" else ""
    return (f"[Kabootar app] The person said yes to request {event['id']} ({event['kind']}, {event['target']}).{changed} Run `jh act start {event['id']} --json` now, do exactly what it returns, "
            f"look at the page to see that it is out, and close it with `jh act done {event['id']} --seen \"what shows it\" --shot PICTURE`. It comes before whatever else you do: your browser tab is your own, "
            f"no child can be in the way, so never put it off with a timer. The app shows them each step, and what you saw. Say something only if it fails, or if they asked to be told.\n\n{plain}")


def late_note(event, minutes):
    if event["started_at"]:
        return (f"[Kabootar app] Request {event['id']} ({event['kind']}, {event['target']}) was started {minutes} minutes ago and never closed. Look now whether it went out (the thread, the sent folder, the application). "
                f"It did: `jh act done {event['id']} --seen \"what shows it\" --shot PICTURE`. It did not: `jh act start {event['id']} --not-sent \"what you saw\"`, then send it. You can't: tell them why, in the chat.")
    return (f"[Kabootar app] They said yes to request {event['id']} ({event['kind']}, {event['target']}) {minutes} minutes ago and nothing happened. Do it now, before anything else: `jh act start {event['id']} --json`, send it, "
            f"look that it is out, `jh act done {event['id']} --seen \"what shows it\" --shot PICTURE`. If it can't go, tell them why, in the chat.")


__all__ = ["Hub", "DeskError", "IST"]
