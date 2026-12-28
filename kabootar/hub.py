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
from datetime import timedelta
from pathlib import Path

from jh import audit
from jh.timeutil import parse, utc_now
from kabootar import ledger, push, store
from kabootar.signin import Codes
from kabootar.telegram import IST, clock, describe, expired

DESKS = Path(os.environ.get("KABOOTAR_DESKS", "/run/kabootar-desk"))
MOST_PEOPLE = int(os.environ.get("KABOOTAR_MOST_PEOPLE", "5"))
AUDIT_EVERY = 15 * 60
SIGN_IN_AGAIN = 120  # seconds between looks whether they are signed in, for a yes that waits for it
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

    # ------------------------------------------------------------ the bot's side

    def act(self, person, op, fields):
        """One request from a bot through the socket."""
        if op == "said":
            return self.notify(person)
        if op == "covers":
            return self.covers(person, fields["what"])
        if op not in ledger.ASKED_BY_BOT:
            raise ledger.Refused(f"a bot cannot do {op!r}")
        result = getattr(ledger, op)(person, **fields)
        if op == "propose":
            result["link"] = f"#/approve/{result['id']}"  # what the bot can link to in a chat of the app
            if "replaced" in result:
                self.in_telegram("settle", person, result["replaced"], "Replaced by a newer version.")
            if result["needs_approval"] and not result["existing"]:
                self.in_telegram("ask", person, ledger.get(person, result["id"]))
                self.notify(person)
        elif op == "done":
            self.in_telegram("settle", person, int(fields["id"]), f"✅ Sent, {clock()}")
        elif op == "withdraw":
            self.in_telegram("settle", person, int(fields["id"]), "I took this one back: it no longer makes sense.")
        return result

    def covers(self, person, what):
        """May the browser do this now? Only an outward step needs a yes, and then one that was started and fits."""
        if not audit.is_outward({"outcome": "unasked", "action": what}):
            return {"allow": True}
        with ledger.opened(person) as conn:
            return {"allow": audit.covered(conn, utc_now(), what)}

    def in_telegram(self, what, *args, **more):
        """Telegram is a second window on the ledger: if it is down, nothing else stops."""
        if self.telegram:
            try:
                getattr(self.telegram, what)(*args, **more)
            except Exception as error:  # noqa: BLE001
                print(f"telegram {what}: {error}", flush=True)

    def notify(self, person):
        threading.Thread(target=push.send, args=(person, self.url), daemon=True).start()
        return {}

    # ------------------------------------------------------------ the person's side

    def decide(self, person, event_id, yes, by, body=None, subject=None, seen=None, plain=False):
        event = ledger.get(person, event_id)
        if yes and event["kind"] == "apply" and event["state"] == "proposed":
            form = json.loads(body or event["body"] or "{}")
            made = self.desk(person, "doc/finish", {"id": event_id, "seen": seen})
            body = json.dumps({**form, **{key: value for key, value in made.items() if key != "fields"}}, ensure_ascii=False)
        event = ledger.decide(person, event_id, yes, by, body, subject, plain)
        self.tell_decided(person, event, yes)
        return event

    def tell_decided(self, person, event, yes):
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
        ledger.undecide(person, event_id)
        event = ledger.get(person, event_id)
        self.in_telegram("refresh", person, event_id)
        return event

    def again(self, person, event_id):
        """A request that ran out of time: the bot looks whether it still makes sense, and asks anew."""
        event = ledger.get(person, event_id)
        if event["state"] != "proposed" or not expired(event):
            raise ledger.Refused("this one is still open: you can answer it now")
        self.desk(person, "wake", {"id": f"again-{event_id}", "note": (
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

    def say_in_telegram(self, person, text):
        """The person writes in their Telegram chat from the app. A bot can't post as them, so the chat shows what they wrote as
        a quote, and their bot gets it like any other message of theirs."""
        chat = self.telegram and self.telegram.chat(person)
        if not chat or not text:
            raise ledger.Refused("Telegram isn't connected yet" if text else "nothing to say")
        self.telegram.from_app(person, chat, text)
        return {}

    def telegram_linked(self, person, chat):
        self.desk(person, "telegram", {"token": self.telegram_link(person), "chat": chat})
        for event in ledger.list(person, state="proposed")["events"][:3]:
            if not expired(event):
                self.in_telegram("ask", person, event)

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
                        self.desk(row["person"], "wake", {"id": f"yes-{row['event']}-{event['approved_at']}", "note": yes_note(event)})
                    store.run("DELETE FROM releases WHERE person = ? AND event = ?", row["person"], row["event"])
                    self.in_telegram("settle", row["person"], row["event"], f"✅ You said yes, {clock()}. I'm on it.", final=False)
                except Exception as error:  # noqa: BLE001 - one request that can't be told must not keep everyone else's waiting
                    print(f"release {row['person']} {row['event']}: {error}", flush=True)
                    store.run("UPDATE releases SET at = ? WHERE person = ? AND event = ?", time.time() + 60, row["person"], row["event"])
            time.sleep(1)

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

    def watch(self):
        """The audit: outward steps in the browser with no yes behind them go to the person directly."""
        while True:
            for person in store.people():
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
                        self.desk(person["id"], "wake", {"id": f"audit-{int(time.time())}", "note": audit.summary(found)})
                    audit.mark_read(folder, found)
                except Exception as error:  # noqa: BLE001 - tried again next time: the lines are not marked as read
                    print(f"audit {person['id']}: {error}", flush=True)
            time.sleep(AUDIT_EVERY)


def yes_note(event):
    text, _ = describe(event)
    plain = html.unescape(re.sub(r"<[^>]+>", "", text))[:1500]
    changed = " Send the request without a note." if event["card"].get("without_note") else " They changed the wording, so use exactly what start returns." if event["card"].get("changed_by_person") else ""
    return (f"[Kabootar app] The person said yes to request {event['id']} ({event['kind']}, {event['target']}).{changed} Run `jh act start {event['id']} --json` now, do exactly what it returns, "
            f"then `jh act done {event['id']}`. Say nothing unless it fails or something came of it: they see the result in the app.\n\n{plain}")


__all__ = ["Hub", "DeskError", "IST"]
