"""The app's web server: pages, sign-in and the API. It runs behind nginx, which holds the certificate.

Every request that changes something needs the session cookie and the session's own token in a header, and comes from
this site. A session belongs to one person, and nothing in a request can name another."""

import gzip
import json
import mimetypes
import re
import secrets
import threading
import time
import traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from kabootar import agents, door, ledger, notices, push, signin, store
from kabootar.hub import DeskError
from kabootar.telegram import verify_app

PAGES = Path(__file__).parent / "web"
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self'; font-src 'self' data:; connect-src 'self'; "
       "manifest-src 'self'; worker-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
LARGEST = 17_000_000
SQUEEZED = re.compile(r"text/|font/|application/(json|javascript|manifest)")  # what is sent compressed
REMEMBERED = ("text", "form", "sure", "subject", "was", "asks", "seen", "tab", "city", "sky", "setup", "preparing", "chats", "read", "visit", "later", "listed", "chatw", "jobfilter", "asked", "tgring", "ringlater", "loud", "still")  # what may be kept in `state`
LARGEST_STATE = 400_000
PAST_DAYS = 45
DECISIONS = ("approved", "done", "rejected")
JOINING, SAYING = threading.Lock(), threading.Lock()
SAID = {}  # person -> the names of the messages that came from the app lately
SHOWN = re.compile(r"image/(png|jpe?g|webp|gif)|application/pdf|(audio|video)/[\w.+-]+")
SENTENCES = (signin.SignInError, ledger.Refused, ledger.act.remote.GateError, DeskError, LookupError, ValueError, KeyError, TypeError)
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/manifest+json", ".webmanifest")


def build():
    """Which version of the app's files is on the disk."""
    return signin.digest("".join(f"{file.name}{file.stat().st_mtime_ns}" for file in sorted(PAGES.iterdir()) if file.suffix in (".js", ".css", ".html")))[:10]


class Refuse(Exception):
    def __init__(self, status, text):
        super().__init__(text)
        self.status = status


class Web(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    hub = None  # set by serve()

    # ------------------------------------------------------------ plumbing

    def do_GET(self):
        self.answer(self.get)

    def do_POST(self):
        self.answer(self.post)

    def answer(self, work):
        self.set_cookies = []
        try:
            work()
        except Refuse as error:
            self.json({"error": str(error)}, error.status)
        except DeskError as error:
            self.json({"error": str(error)}, error.status)
        except SENTENCES as error:
            plain = isinstance(error, (signin.SignInError, ledger.act.remote.GateError))
            if not plain and not isinstance(error, LookupError):
                traceback.print_exc()
            self.json({"error": str(error) if plain else "That didn't work. Try again."}, 400)
        except BrokenPipeError:
            pass
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self.json({"error": "Something broke on my side. Try again in a minute."}, 500)

    def reply(self, status, body, kind, cache="no-store", **headers):
        if len(body) > 1400 and SQUEEZED.match(kind) and "gzip" in (self.headers.get("Accept-Encoding") or ""):
            body, headers = gzip.compress(body, 5), {**headers, "Content_Encoding": "gzip", "Vary": "Accept-Encoding"}
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(self), geolocation=()")
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        for cookie in self.set_cookies:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)

    def json(self, result, status=200):
        self.reply(status, json.dumps(result, ensure_ascii=False).encode(), "application/json; charset=utf-8")

    def go(self, where):
        self.reply(303, b"", "text/plain", Location=where)

    def cookie(self, name):
        found = SimpleCookie(self.headers.get("Cookie") or "").get(self.cookie_name(name))
        return found and found.value

    def cookie_name(self, name):
        return f"__Host-{name}" if self.hub.url.startswith("https") else name

    def give_cookie(self, name, value, seconds):
        secure = "; Secure" if self.hub.url.startswith("https") else ""
        self.set_cookies.append(f"{self.cookie_name(name)}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={seconds}{secure}")

    def address(self):
        return (self.headers.get("X-Real-IP") or self.client_address[0])[:60]

    def device(self):
        agent = self.headers.get("User-Agent") or ""
        kind = next((name for word, name in (("iPhone", "an iPhone"), ("iPad", "an iPad"), ("Android", "an Android phone"), ("Mac OS", "a Mac"), ("Windows", "a Windows computer"), ("Linux", "a Linux computer")) if word in agent), "a device")
        browser = next((name for word, name in (("Edg/", "Edge"), ("Firefox", "Firefox"), ("Chrome", "Chrome"), ("Safari", "Safari")) if word in agent), "")
        return f"{kind}{f' ({browser})' if browser else ''}"

    def session(self):
        found = signin.session(self.cookie("kb"))
        if found is None:
            raise Refuse(401, "Please sign in again.")
        if time.time() - found["seen_at"] > 3600:  # it lives on with every use; so must the browser's copy
            self.give_cookie("kb", self.cookie("kb"), signin.SESSION_DAYS * 86400)
        return found

    def begin(self, person):
        """Signed in: a fresh session, and the old one of this browser is gone."""
        signin.end_session(self.cookie("kb"))
        self.give_cookie("kb", signin.begin_session(person, self.device()), signin.SESSION_DAYS * 86400)

    def body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 <= length <= LARGEST:
            self.close_connection = True
            raise Refuse(413, "That's too big to carry.")
        raw = self.rfile.read(length)
        if not (self.headers.get("Content-Type") or "").startswith("application/json"):
            raise Refuse(415, "That didn't work. Try again.")
        origin = self.headers.get("Origin")
        if origin and origin != self.hub.url:
            raise Refuse(403, "That came from another site.")
        asked = json.loads(raw or b"{}")
        if not isinstance(asked, dict):
            raise Refuse(400, "That didn't work. Try again.")
        return asked

    # ------------------------------------------------------------ pages and files

    def get(self):
        parts = urlsplit(self.path)
        path, query = parts.path, {key: values[0] for key, values in parse_qs(parts.query).items()}
        if path == "/mcp":  # nothing is ever sent to an agent unasked, and it has no session here
            return self.reply(405, b"", "text/plain", Allow="POST")
        if path == "/":
            return self.page("app.html" if signin.session(self.cookie("kb")) else "in.html")
        if re.fullmatch(r"/(join/[\w-]+|in)", path):
            return self.page("in.html")
        if path.startswith("/tg/"):
            return self.page("tg.html")
        if path == "/share":  # another app on the phone shared a job (app.webmanifest, share_target)
            shared = quote(" ".join(query[key] for key in ("url", "text", "title") if key in query)[:2000], safe="")
            return self.go(f"/{'' if signin.session(self.cookie('kb')) else 'in'}#/add/{shared}")
        if path in ("/about", "/privacy"):
            return self.page(f"{path[1:]}.html")
        if path in ("/google/in", "/google/join", "/google/connect"):
            return self.to_google(path.rsplit("/", 1)[1], query)
        if path == "/google/callback":
            return self.from_google(query)
        if path.startswith("/api/"):
            return self.api_get(path[5:], query)
        return self.file(path, query.get("v"))

    def page(self, name):
        text = (PAGES / name).read_text(encoding="utf-8")
        if name == "app.html":  # each version of the app's files has its own address, so a device can keep them (web/worker.js)
            version = build()
            text = re.sub(r'(?<=="/)([\w-]+\.(?:css|js))(?=")', rf"\1?v={version}", text).replace("<html ", f'<html data-build="{version}" ', 1)
        self.reply(200, text.encode(), "text/html; charset=utf-8", "no-cache")

    def file(self, path, version=None):
        full = (PAGES / path.lstrip("/")).resolve()
        if not re.fullmatch(r"/[\w./-]+\.\w+", path) or path.endswith(".html") or not full.is_relative_to(PAGES.resolve()) or not full.is_file():
            return self.reply(404, b"Not found", "text/plain")
        stat = full.stat()
        tag = f'"{stat.st_mtime_ns:x}-{stat.st_size:x}"'
        cache = "public, max-age=604800" if path.startswith(("/img/", "/fonts/")) else "no-cache"
        if version and version == build():
            cache = "public, max-age=31536000, immutable"
        if self.headers.get("If-None-Match") == tag:
            return self.reply(304, b"", "text/plain", cache, ETag=tag)
        self.reply(200, full.read_bytes(), mimetypes.guess_type(full.name)[0] or "application/octet-stream", cache, ETag=tag)

    # ------------------------------------------------------------ signing in

    def to_google(self, purpose, query):
        """in: who are you; join: with an invite; connect: also Gmail and Calendar, for the person who is signed in."""
        if not signin.google_client():
            raise signin.SignInError("Signing in with Google isn't set up on this server yet.")
        data = {"purpose": purpose, "invite": query.get("invite", ""), "back": query.get("back", "")[:60]}
        if purpose == "connect":
            data["person"] = self.session()["person"]
        browser = secrets.token_urlsafe(24)
        self.give_cookie("kb-google", browser, 900)
        state = self.hub.codes.put(None, "google", {**data, "browser": signin.digest(browser)}, 900)
        self.go(signin.google_url(state, f"{self.hub.url}/google/callback", more=purpose == "connect"))

    def from_google(self, query):
        found = self.hub.codes.take(query.get("state"), ("google",))
        if not found or found[1]["browser"] != signin.digest(self.cookie("kb-google") or ""):
            return self.go("/in?say=late")
        data = found[1]
        home = "/#/setup" if data["back"] == "setup" else "/#/me"
        if "code" not in query:
            return self.go(f"{home}/google-no" if data["purpose"] == "connect" else "/in?say=google-no")
        who = signin.google_answer(query["code"], f"{self.hub.url}/google/callback")
        if data["purpose"] == "connect":
            return self.connect_google(data["person"], who, home)
        if data["purpose"] == "join":
            person = self.use_invite(data["invite"], who["name"], lambda person: signin.add_login(person, "google", who["sub"], who["email"]))
            self.begin(person)
            return self.go("/")
        person = signin.person_of_google(who)
        if person is None:
            return self.go("/in?say=google-unknown")
        self.begin(person)
        self.go("/")

    def connect_google(self, person, who, home):
        if self.session()["person"] != person:
            raise Refuse(403, "That was for someone else.")
        if not who["refresh_token"]:
            return self.go(f"{home}/google-no")
        client = signin.google_client()
        self.hub.safe(person, "google", {"client_id": client["client_id"], "client_secret": client["client_secret"], "refresh_token": who["refresh_token"]})
        owner = signin.person_of("google", who["sub"])
        if owner is None:
            signin.add_login(person, "google", who["sub"], who["email"])
        store.put_state(person, "google", {"email": who["email"], "missing": who["missing"], "at": time.time()})
        self.go(f"{home}/google-{'part' if who['missing'] else 'yes'}")

    def use_invite(self, code, name, add_login):
        """The person an invite is for: made now when they are new. The invite is used up only when the login worked. One at a
        time, or a link opened several times at once would let several people in."""
        with JOINING:
            return self.join(code, name, add_login)

    def join(self, code, name, add_login):
        found = self.hub.codes.look(code, ("invite",))
        if not found:
            raise signin.SignInError("This invite has been used or has run out. Ask for a new one.")
        person = found[1]["person"]
        if person:
            add_login(person)
            signin.end_sessions(person)  # a new way in is asked for when the old one is lost, or in someone else's hands
        else:
            person = self.hub.new_person(name or found[1]["name"] or "Friend")
            try:
                add_login(person)
            except signin.SignInError:
                store.run("DELETE FROM people WHERE id = ?", person)
                (store.HOME / "requests" / person).unlink(missing_ok=True)
                raise
        self.hub.codes.take(code, ("invite",))
        return person

    def open_door(self, path, asked):
        """The calls that need no session. Returns False when `path` is not one of them."""
        if path == "signin":
            self.begin(signin.with_password(str(asked.get("email", "")), str(asked.get("password", "")), self.address()))
            return self.json({"ok": True})
        if path == "join/look":
            found = self.hub.codes.look(str(asked.get("code")), ("invite",))
            if not found:
                raise signin.SignInError("This invite has been used or has run out. Ask for a new one.")
            person = found[1]["person"] and store.person(found[1]["person"])
            return self.json({"name": person["name"] if person else found[1]["name"], "known": bool(person), "google": bool(signin.google_client())})
        if path == "join":
            name, email, password = (str(asked.get(key) or "").strip() for key in ("name", "email", "password"))
            signin.check_new_password(email, password)
            person = self.use_invite(str(asked.get("code")), name, lambda person: signin.set_password(person, email, password))
            self.begin(person)
            return self.json({"ok": True})
        if path == "ways":
            return self.json({"google": bool(signin.google_client())})
        if path == "telegram/app":  # opened inside Telegram, which vouches for the account
            chat = self.hub.telegram and verify_app(self.hub.telegram.token, str(asked.get("data") or ""))
            link = chat and store.one("SELECT person FROM telegram_links WHERE chat = ?", chat)
            if not link:
                raise signin.SignInError("I don't know this Telegram account yet. Open the app in your browser and pick Connect Telegram.")
            current = signin.session(self.cookie("kb"))
            if not current or current["person"] != link["person"]:
                self.begin(link["person"])
            return self.json({"ok": True})
        return False

    # ------------------------------------------------------------ the API

    def api_get(self, path, query):
        session = self.session()
        person, hub = session["person"], self.hub
        hub.active[person] = time.time()
        if path == "all":
            return self.json(self.everything(person, session))
        if path == "pulse":
            if query.get("here"):
                hub.here[person] = time.time()
            return self.json({**self.chat(person, query), "stamp": self.stamp(person), "build": build()} if self.settled(person) else {"state": store.person(person)["state"]})
        if path == "live":
            return self.stream(person, "live")
        if path == "watch":
            return self.stream(person, "watch/still" if query.get("still") else "watch")
        if path == "chat":
            return self.json(self.chat(person, query))
        if re.fullmatch(r"request/\d{1,9}", path):
            try:
                return self.json(ledger.look(person, int(path[8:])))
            except LookupError:
                raise Refuse(404, "I don't know that one.") from None
        if path == "status":
            return self.json({**hub.desk(person, "status", {}), **self.beside(person, "status", {"fresh": query.get("fresh") == "1"}, {"google": None, "sites": {}, "way_out": None})})
        if path == "notice":  # what a notification says, asked by the device itself
            return self.json({"notices": notices.for_device(person, query.get("to", "")), "waiting": hub.waiting(person), "csrf": session["csrf"]})
        if path == "chatfile":
            return self.chat_file(person, int(query["line"]), int(query["n"]))
        if re.fullmatch(r"made/[\w.-]+", path):
            kind = mimetypes.guess_type(path)[0] or "application/octet-stream"
            shown = "inline" if path.endswith(".pdf") else "attachment"
            extra = {"Content_Disposition": f"{shown}; filename*=UTF-8''{quote(query['name'][:90])}"} if "name" in query else {}
            return self.reply(200, hub.desk(person, path), kind, "private, max-age=600", **extra)
        if re.fullmatch(r"sent/\d+/(resume|letter)", path):
            return self.reply(200, hub.desk(person, path[::-1].replace("/", "-", 1)[::-1]), "application/pdf", "private, max-age=600")
        if re.fullmatch(r"proof/\d{1,9}", path):
            return self.reply(200, hub.desk(person, path), "image/png", "private, max-age=600")
        if re.fullmatch(r"resume/[\w.-]+", path):
            return self.reply(200, hub.desk(person, path), "image/png", "private, max-age=600")
        if re.fullmatch(r"font/[a-z0-9-]+", path):
            return self.reply(200, hub.desk(person, path), "font/ttf", "private, max-age=31536000, immutable")
        if re.fullmatch(r"look/[\w-]+", path):
            return self.reply(200, hub.desk(person, path), "image/png", "private, max-age=86400")
        self.json({"error": "no such thing"}, 404)

    def chat(self, person, query):
        """What is new in the conversation, and who has the browser."""
        return {**self.hub.desk(person, "chat", {"after": int(query.get("after") or 0)}), **self.beside(person, "driving", {}, {"browser": None}), "door": door.open_asks(person)}

    def beside(self, person, what, asked, without):
        """Something of their safe's that belongs to an answer; the answer comes all the same when the safe is silent."""
        try:
            return self.hub.safe(person, what, asked, timeout=70)
        except DeskError as error:
            print(f"safe {person} {what}: {error}", flush=True)
            return without

    def stream(self, person, what):
        """What the bot writes, or what the person's browser shows, while it happens (server-sent events)."""
        self.send_response(200)
        for name, value in (("Content-Type", "text/event-stream"), ("Cache-Control", "no-store"), ("X-Accel-Buffering", "no"), ("X-Content-Type-Options", "nosniff"), ("Connection", "close")):
            self.send_header(name, value)
        self.end_headers()
        self.close_connection = True
        looked = time.time()
        try:
            for line in self.hub.live(person, what):
                if time.time() - looked > 15:
                    looked = time.time()
                    if not signin.session(self.cookie("kb")):  # signed out meanwhile, on this device or from another
                        return
                self.wfile.write(b"data: " + line + b"\n" if line.strip() else b": still here\n")
                self.wfile.write(b"\n")
                self.hub.active[person] = time.time()
        except OSError:
            pass  # closed, or the desk went away: the app opens a new one

    def settled(self, person):
        return store.person(person)["state"] != "new"

    def everything(self, person, session):
        row = store.person(person)
        mine = {"me": {"id": person, "name": row["name"], "owner": bool(row["owner"]), "state": row["state"], "problem": row["problem"], "csrf": session["csrf"],
                       "logins": [{"kind": login["kind"], "label": login["label"]} for login in store.every("SELECT kind, label FROM logins WHERE person = ?", person)],
                       "telegram": bool(store.one("SELECT 1 FROM telegram_links WHERE person = ? AND chat IS NOT NULL", person)), "policy": ledger.policy(person), "notes": ledger.notes(person), "agents": agents.keys(person)},
                "build": build(), "state": store.get_state(person), "push": push.public_key(), "ways": {"google": bool(signin.google_client()), "telegram": self.hub.telegram.name if self.hub.telegram else None}}
        if row["owner"]:
            mine["people"] = [{"id": other["id"], "name": other["name"], "state": other["state"]} for other in store.people() if other["id"] != person]
        if row["state"] == "new":
            return mine
        events = self.events(person)
        behind = [event["card"]["job"]["id"] for event in events if event["card"].get("job")]
        applications = [{"id": event["id"], "body": event["body"]} for event in events if event["kind"] == "apply" and event["body"] and event["state"] == "proposed"]
        return {**mine, "events": events, "stamp": self.stamp(person), **self.hub.desk(person, "data", {"jobs": behind, "applications": applications})}

    def events(self, person):
        """What waits, and what was decided lately, newest first."""
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - PAST_DAYS * 86400))
        found = ledger.list(person)["events"]
        shown = [event for event in found if event["direction"] == "out" and event["kind"] != "test"
                 and (event["state"] == "proposed" or event["state"] in DECISIONS) and event["created_at"] > since]
        return [{**event, "stuck": store.get_meta(f"stuck:{person}:{event['id']}")} if event["state"] == "approved" else event for event in shown]

    def stamp(self, person):
        """Changes whenever anything about a request does."""
        return signin.digest(json.dumps([[event["id"], event["state"], event["started_at"], event.get("stuck")] for event in self.events(person)]))[:12]

    def say(self, person, asked):
        """One message to the bot. The app names each: when the line dropped after it arrived, the app sends it again, and it counts once."""
        name, hub = str(asked.get("id") or "")[:60], self.hub
        with SAYING:
            if name and name in SAID.get(person, []):
                return {}
            if asked.get("chat") == "home" and hub.telegram and hub.telegram.chat(person):
                hub.desk(person, "go", {})  # a Stop that still waits for its moment must not end the answer to this
                hub.say_in_telegram(person, str(asked.get("text") or "").strip()[:12000], (asked.get("files") or [])[:6])
            else:
                hub.desk(person, "say", asked)
            SAID[person] = [*SAID.get(person, []), name][-60:]
        return {}

    def chat_file(self, person, line, number):
        """A file from the conversation. Pictures, PDFs and sound are shown; anything else is only saved, because it came from outside."""
        file = self.hub.desk(person, "chatfile", {"line": line, "number": number})
        content = self.hub.telegram.file(file["telegram"]) if "telegram" in file else self.hub.desk(person, f"kept/{quote(file['kept'])}")
        shown = bool(SHOWN.fullmatch(file["type"]))
        self.reply(200, content, file["type"] if shown else "application/octet-stream", "private, max-age=86400",
                   Content_Disposition=f"{'inline' if shown else 'attachment'}; filename*=UTF-8''{quote(file['name'][:90])}")

    def post(self):
        path = urlsplit(self.path).path.removeprefix("/api/")
        if path == "/share":  # the worker (worker.js) takes these before they come here; without it, what was shared is not kept
            self.close_connection = True
            return self.go("/#/shared")
        asked = self.body()
        if path == "/mcp":
            return self.for_agent(asked)
        if self.open_door(path, asked) is not False:
            return
        session = self.session()
        if not secrets.compare_digest(self.headers.get("X-Kabootar") or "", session["csrf"]):
            raise Refuse(403, "This page is old. Reload it.")
        self.json(self.api_post(path, asked, session["person"]) or {"ok": True})

    def for_agent(self, message):
        """Another agent of the person, with the key they gave it. Its visits don't count as theirs."""
        key = agents.owner(self.headers.get("Authorization"))
        if key is None:
            return self.reply(401, b'{"error": "no such key"}', "application/json", WWW_Authenticate="Bearer")
        said = agents.answer(self.hub, key, message)
        self.json(said) if said else self.reply(202, b"", "text/plain")

    def api_post(self, path, asked, person):
        hub = self.hub
        if path == "decide":
            return {"event": hub.decide(person, int(asked["id"]), bool(asked["yes"]), "app", asked.get("body"), asked.get("subject"), asked.get("seen"), bool(asked.get("plain")), bool(asked.get("again"))), "notes": ledger.notes(person)}
        if path == "byhand":
            return {"event": hub.by_hand(person, int(asked["id"]))}
        if path == "door":
            return hub.door_answer(person, int(asked["id"]), asked.get("allow") is True, asked.get("always") is True)
        if path == "undecide":
            return {"event": hub.undecide(person, int(asked["id"]))}
        if path == "anew":
            return {"event": ledger.anew(person, int(asked["id"]))}
        if path == "own":
            return {"event": hub.send_own(person, str(asked["kind"]), asked["contact"], str(asked["body"]), str(asked["reason"])[:300], clean_card(asked["card"]), asked.get("subject"), bool(asked.get("plain"))), "notes": ledger.notes(person)}
        if path == "application":
            found = hub.desk(person, path, {"id": int(asked["id"])})
            return {**found, "requests": ledger.about_job(person, found["job"])}
        if path == "person":
            found = hub.desk(person, path, {"id": int(asked["id"])})
            return {**found, "never": found["never"] or str(found["id"]) in ledger.never(person), "requests": ledger.about_contact(person, found["id"], found)}
        if path == "never":
            return hub.never(person, int(asked["id"]), bool(asked["on"]))
        if path == "contact":
            return hub.desk(person, path, {key: asked[key] for key in ("id", "notes", "rev", "kind", "next_step", "next_at") if key in asked})
        if path == "again":
            return hub.again(person, int(asked["id"]))
        if path == "prepare":
            job = int(asked["job"])
            return hub.desk(person, "wake", {"id": f"prepare-{job}-{int(time.time() // 3600)}", "note": (
                f"[Kabootar app] The person asked you to prepare an application for job {job}. Mark it shortlisted, load the apply skill and do it now: tailored resume, every form field, then `jh act propose --kind apply`. "
                "If the posting closed, or something only they know is missing, say so in one short message."), "chat": chat_id(asked)})
        if path == "state":
            key, value = asked["key"], asked["value"]
            if key not in REMEMBERED or len(json.dumps(value)) > LARGEST_STATE:
                raise Refuse(400, "I can't keep that.")
            return store.put_state(person, key, value)
        if path == "policy":
            return self.change_policy(person, asked)
        if path == "push":
            if not push.known(str(asked["endpoint"])):
                raise Refuse(400, "This browser's notifications don't work with me.")
            if store.one("SELECT 1 FROM push WHERE endpoint = ? AND person = ?", asked["endpoint"], person):  # said again at every start, in case it was lost here
                return {}
            store.run("DELETE FROM push WHERE endpoint IN (?, ?)", asked["endpoint"], str(asked.get("was") or ""))
            newest = store.one("SELECT MAX(id) FROM notices WHERE person = ?", person)[0] or 0
            store.run("INSERT INTO push (endpoint, person, told) VALUES (?, ?, ?)", asked["endpoint"], person, newest)
            if asked.get("first"):
                hub.notify(person, "I'll ring like this", "When something needs your yes, or I have news. Tap to open me.", "#/today", "hello")
            return {}
        if path == "push/test":
            return hub.notify(person, "Coo", "Yes, I can reach this device.", "#/me", "hello")
        if path == "push/off":
            return store.run("DELETE FROM push WHERE endpoint = ? AND person = ?", asked["endpoint"], person) and {}
        if path == "telegram/link":
            if not hub.telegram or not hub.telegram.name:
                raise signin.SignInError("Telegram isn't set up on this server.")
            hub.telegram_link(person)
            return {"link": f"https://t.me/{hub.telegram.name}?start={hub.codes.put(None, 'telegram-link', {'person': person}, 1800)}"}
        if path == "password":
            signin.confirm(person, str(asked.get("old") or ""), self.address())
            signin.set_password(person, str(asked["email"]), str(asked["password"]))
            return signin.end_sessions(person, but=self.cookie("kb"))
        if path == "signout":
            signin.end_session(self.cookie("kb"))
            return self.give_cookie("kb", "", 0)
        if path == "signout/others":
            return signin.end_sessions(person, but=self.cookie("kb"))
        if path == "agents/new":
            return {"key": agents.make_key(person, str(asked.get("name") or "")), "url": f"{hub.url}/mcp", "agents": agents.keys(person)}
        if path == "agents/drop":
            agents.drop_key(person, str(asked["id"]))
            return {"agents": agents.keys(person)}
        if path == "invite":
            if not store.person(person)["owner"]:
                raise Refuse(403, "Only the owner can invite people.")
            who = asked.get("person")
            if who and not store.person(who):
                raise Refuse(404, "I don't know them.")
            return {"link": hub.invite(who or None, str(asked.get("name") or "")[:60])}
        if path == "begin":  # the last step of the setup
            hub.desk(person, "begin", {"answers": asked["answers"]})
            return store.set_person(person, state="ready")
        if path == "telegram/off":
            return hub.telegram_off(person)
        if path == "say":
            return self.say(person, asked)
        if path == "site":
            return hub.safe(person, path, asked)
        if path in ("add", "stop", "models", "attach", "history", "found", "title", "more", "rest", "find", "filter", "network", "inside", "upload", "ask", "roles", "job", "app", "settings", "company", "company/change", "askbot", "round", "week", "offers", "offer/change", "doc/save", "doc/undo", "doc/copy", "doc/look", "doc/swap", "doc/show", "doc/page", "doc/word", "doc/open", "resumes"):
            return hub.desk(person, path, asked)
        raise Refuse(404, "no such thing")

    def change_policy(self, person, asked):
        """How much the bot may do without asking. The first words to anyone, money and anything public always ask."""
        own = json.loads(store.person(person)["policy"])
        for kind, mode in (asked.get("modes") or {}).items():
            if mode not in ("ask", "auto") or not re.fullmatch(r"[a-z_]{3,30}", kind):
                raise Refuse(400, "I don't know that setting.")
            own.setdefault("modes", {})[kind] = mode
        for kind, cap in (asked.get("caps") or {}).items():
            own.setdefault("caps", {})[str(kind)[:30]] = max(0, min(50, int(cap)))
        if "premium" in asked:
            own["premium"] = bool(asked["premium"])
        store.set_person(person, policy=json.dumps(own))
        return {"policy": ledger.policy(person), "notes": ledger.notes(person)}

    def log_message(self, *args):
        pass


def chat_id(asked):
    return asked.get("chat") if asked.get("chat") != "telegram" else None


def clean_card(card):
    """Only the facts the app shows, from what it sent."""
    kept = {key: str(card[key])[:300] for key in ("who", "title", "company", "url", "connected") if card.get(key)}
    if isinstance(card.get("job"), dict):
        kept["job"] = {key: card["job"].get(key) for key in ("id", "title", "company", "url", "fit")}
    if card.get("contact"):
        kept["contact"] = int(card["contact"])
    return kept


def serve(hub, port, address="127.0.0.1"):
    Web.hub = hub
    server = ThreadingHTTPServer((address, port), Web)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, name="web", daemon=True).start()
    return server
