"""One person's safe: a small server under an account of its own, which holds what nobody but the person may use: their Google login,
their own key to the browser's server, and the port of the browser itself. The bot's account can't read any of it.

It answers two callers, and the kernel says who calls. The app's account gets everything: the live browser, the person's clicks in it,
the sending of what they said yes to. The bot's account gets four things (`FOR_THE_BOT`): a look at the mail without codes, a sign-in code,
a printed page, a copy of its backup put away. Nothing here is asked of a model.

Environment: KABOOTAR_SAFE (this server's socket), KABOOTAR_BOT_USER (the bot's account), KABOOTAR_USER (the app's), JH_GATE (the approval
socket), MCP_AUTH_TOKEN (the person's key), JH_CHROME_CDP, WS_URL, HOME (where the Google login is)."""

import base64
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import urllib.request
from pathlib import Path

from jh import cdp, remote
from jh.shared import UsageError
from kabootar import carry, local, mailbox
from kabootar.gate import peer_user
from kabootar.watch import Watch

WS = os.environ.get("WS_URL", "http://127.0.0.1:8765")
SITES = {"linkedin": "https://www.linkedin.com/login", "naukri": "https://www.naukri.com/nlogin/login", "indeed": "https://secure.indeed.com/auth",
         "glassdoor": "https://www.glassdoor.co.in/member/profile/login"}
FOR_THE_BOT = ("gws", "code", "print", "backup")
LARGEST_BACKUP = 1_500_000_000
SEEN = {}
WATCH = None  # the person's browser, live; set by main() where there is one
HANDED = {}  # what stood in the form when they took the browser over
CARRYING = {}  # the message on its way right now: {"id", "to", "tab"}
ONE_AT_A_TIME, PRINTING = threading.Lock(), threading.Lock()


def cached(name, seconds, make):
    at, value = SEEN.get(name, (0, None))
    if time.time() - at > seconds:
        value = make()
        SEEN[name] = (time.time(), value)
    return value


# ---------------------------------------------------------------- the browser's own server

def ws(path, body=None, timeout=60):
    """The browser server knows whose browser to use from the token. Without one it could answer as somebody else: never ask then."""
    token = os.environ.get("MCP_AUTH_TOKEN", "")
    if not token:
        raise UsageError("your own browser isn't set up yet")
    ask = urllib.request.Request(f"{WS}{path}", json.dumps(body).encode() if body is not None else None,
                                 {"Authorization": f"Bearer {token}", "x-requested-with": "web-search-ui", "Content-Type": "application/json"})
    return urllib.request.urlopen(ask, timeout=timeout)


def tell_browser(body=None):
    """Without a body it is only a look, which starts a browser that isn't running."""
    try:
        ws("/ui/api/signin", body, timeout=20).close()
    except OSError as error:
        print(f"browser: {error}", flush=True)


def driving():
    """Who has the person's browser: {"held": by the person, "bot": the tab the agent works in, "url", "ago", "doing"}. None: there is no such browser."""
    try:
        with ws("/ui/api/driving", timeout=4) as answer:
            found = json.load(answer)
    except (OSError, ValueError, UsageError):
        return None
    if CARRYING.get("tab"):
        found |= {"bot": CARRYING["tab"], "url": "https://www.linkedin.com/messaging/", "ago": 0, "doing": f"Sending your message to {CARRYING['to']}"}
    return found


def held():
    """Whether the person stopped everything in their browser. No answer counts as a stop."""
    now = driving()
    return now is None or bool(now.get("held"))


def watch_browser():
    """The browser asks before each step that could send something. The approval service answers: steps that send nothing go ahead,
    the others only behind a yes that was just started (KABOOTAR_RELAY=1)."""
    while True:
        try:
            with ws("/ui/api/approvals") as answer:
                waiting = json.load(answer)
            for item in waiting:
                if item["title"] == "Browser action needs your approval":
                    allow = remote.call("covers", what=item["text"])["allow"]
                    ws("/ui/api/approvals", {"id": item["id"], "allow": allow}).close()
        except (OSError, ValueError, remote.GateError) as error:
            print(f"browser approvals: {error}", flush=True)
            time.sleep(20)
        time.sleep(2)


def watch_door():
    """What the agent's tabs want to send is held in the browser until it is answered here (kabootar/door.py decides)."""
    while True:
        try:
            with ws("/ui/api/door?wait=20", timeout=40) as answer:
                found = json.load(answer)
            for asked in found["questions"]:
                threading.Thread(target=answer_door, args=(asked,), daemon=True).start()
            if found["news"]:
                threading.Thread(target=remote.call, args=("left",), kwargs={"news": found["news"]}, daemon=True).start()
            if not found["up"] and not found["questions"]:
                time.sleep(2)
        except (OSError, ValueError) as error:
            print(f"door: {error}", flush=True)
            time.sleep(5)


def answer_door(asked):
    try:
        said = remote.call("leaving", asked=asked)
    except (remote.GateError, LookupError) as error:
        said = {"allow": False, "why": str(error)}
    page = f"{asked['method']} {asked['url'][:120]}"
    print(f"door: {page}: {'out' if said['allow'] else 'held'} {said.get('why', '')[:160]}", flush=True)
    try:
        ws("/ui/api/door", {"id": asked["id"], **said}).close()
    except OSError as error:
        print(f"door: {page}: {error}", flush=True)


# ---------------------------------------------------------------- the person in their browser

def hand_over(on):
    """They took the browser over, or gave it back: then what they changed in the form meanwhile, as [{"q", "v"}]."""
    tab = HANDED.get("tab") if not on else (driving() or {}).get("bot")
    try:
        url, there = WATCH.filled(tab) if tab else ("", {})
    except (OSError, ValueError, RuntimeError):  # no page, or it is just changing
        url, there = "", {}
    if on:
        HANDED.clear()
        HANDED.update(tab=tab, url=url, fields=there)
        return {}
    WATCH.follow()
    if not url or url != HANDED.get("url"):  # another page than the one the bot had filled in: nobody can tell who typed what
        return {"changed": []}
    return {"changed": [{"q": q, "v": v} for q, v in there.items() if HANDED["fields"].get(q, "") != v][:20]}


def site(asked):
    """The window on the person's browser: open a site or a web address, switch tabs, see it, click and type in it."""
    act = asked.get("act")
    if act == "open":
        url = SITES[asked["site"]] if asked.get("site") else str(asked.get("url") or "")[:2000]
        if not re.fullmatch(r"https?://[^\s/]+\S*", url):
            raise UsageError("that isn't a web address")
        before = {tab["id"] for tab in WATCH.tabs()} if WATCH and WATCH.page else None
        with ws("/ui/api/signin", {"type": "open", "url": url}):
            pass
        if before is not None:
            WATCH.opened(before)
        return {}
    if act == "hold":
        on = bool(asked.get("on"))
        with ws("/ui/api/signin", {"type": "hold", "on": on}):
            SEEN.pop("driving", None)
        return hand_over(on) if WATCH else {}
    if act == "end":  # their Submit button, for them to press
        return {"there": bool(WATCH and WATCH.page and WATCH.to_the_end())}
    if act == "tab":
        if WATCH:
            WATCH.pick(str(asked["id"])[:80])
        with ws("/ui/api/signin", {"type": "tab", "id": str(asked["id"])[:80]}):
            return {}
    if act == "check":
        done = subprocess.run(["ws", "setup", json.dumps({"action": "test", "source": f"chrome:{asked['site']}"})], capture_output=True, text=True, timeout=120, check=False)
        SEEN.pop("sites", None)
        return {"in": "ready" in done.stdout.lower() and "not ready" not in done.stdout.lower() and "[unknown]" not in done.stdout}
    if act in ("click", "text", "key", "scroll", "back", "close"):
        if WATCH:
            WATCH.stir()
        with ws("/ui/api/signin", {**{key: asked[key] for key in ("x", "y", "text", "key", "dy") if key in asked}, "type": act}):
            return {}
    try:
        with ws("/ui/api/signin", timeout=7) as answer:
            content, info = answer.read(), json.loads(answer.headers["x-info"])
    except OSError:  # no picture while a page is loading: the app asks again
        return {"loading": True}
    return {"picture": base64.b64encode(content).decode(), "width": info["width"], "height": info["height"], **{key: info[key] for key in ("url", "title", "tab", "tabs", "bot", "held") if key in info},
            **({"bot": CARRYING["tab"]} if CARRYING.get("tab") else {})}


def site_status():
    """{site: True (signed in), False (signed out, for certain), or None (nobody knows)}: a yes waits for a site that is False."""
    done = subprocess.run(["ws", "setup", '{"action":"status","group":"logins"}'], capture_output=True, text=True, timeout=60, check=False)
    ready = re.search(r"^ready: (.*)$", done.stdout, re.MULTILINE)
    signed_in = re.findall(r"chrome:(\w+)", ready[1]) if ready else []
    signed_out = re.findall(r"chrome:(\w+) \[needs_(?:login|setup)\]", done.stdout)
    return {name: True if name in signed_in else False if name in signed_out else None for name in SITES}


def way_out():
    """The person's own device the server's browser leaves through for sites that turn servers away: {"name", "join"} (name empty when none is
    online, join: the link that lets the server into their Tailscale network, until it is in). None when this server has no such thing."""
    note = Path(os.environ.get("JH_WAY_OUT_NOTE", "/run/wsm-tailscale-exit.json"))
    try:
        found = json.loads(note.read_text())
    except (OSError, ValueError):
        return None
    return {"name": found.get("name") or "", "join": found.get("join") or ""}


def status(asked):
    if asked.get("fresh"):
        SEEN.clear()
    return {"google": cached("google", 1800, mailbox.works), "sites": cached("sites", 900, site_status), "way_out": way_out()}


def google(asked):
    """Keep the permission Google gave, where gws reads it."""
    folder = Path.home() / ".config" / "gws"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    path = Path(os.environ.get("GOOGLE_WORKSPACE_CLI_CREDENTIALS_FILE") or folder / "credentials.json")
    draft = path.with_name(f".{path.name}.new")
    draft.touch(0o600)
    draft.write_text(json.dumps({"type": "authorized_user", **{key: asked[key] for key in ("client_id", "client_secret", "refresh_token")}}))
    draft.replace(path)
    (folder / "token_cache.json").unlink(missing_ok=True)
    SEEN.pop("google", None)
    return {"works": mailbox.works()}


# ---------------------------------------------------------------- sending what they said yes to

def carry_out(asked):
    """Send one approved request, and say how it went: {"sent": what shows it}, {"stopped": the person took over}, or {"problem"};
    with {"picture"} where there is something to see. The words come from the ledger right before, which notes that it was started."""
    card, number, started = asked["card"], int(asked["id"]), []

    def go():
        started.append(True)
        return remote.call("start", id=number)["body"]

    if asked["how"] == "mail":
        try:
            return {"sent": mailbox.send(card, asked.get("target") or "", asked.get("asked") or "", [(one["name"], base64.b64decode(one["content"])) for one in asked.get("files", [])], go)}
        except Exception as error:  # noqa: BLE001 - whatever it was, somebody must hear of it
            print(f"mail {number}: {error!r}", flush=True)
            return {"problem": str(error)[:400]}
    tab, picture = None, {}
    with ONE_AT_A_TIME:
        try:
            tab = carry.Tab()
            CARRYING.update(id=number, to=card["who"], tab=tab.id)
            now = driving()
            if now is None:
                raise carry.NotSent("your browser on the server doesn't answer")
            if now.get("held"):
                raise carry.Stopped("you have the browser")
            seen = carry.send(tab, card, asked["body"], go, held)
            return {"sent": seen, "picture": base64.b64encode(tab.picture()).decode()}
        except carry.Stopped:
            return {"stopped": True}
        except Exception as error:  # noqa: BLE001
            print(f"message {number}: {error!r}", flush=True)
            if started and tab:
                try:
                    picture = {"picture": base64.b64encode(tab.picture()).decode()}
                except (OSError, RuntimeError):
                    pass
            return {"problem": str(error)[:400], "lost": isinstance(error, carry.Lost), **picture}
        finally:
            if tab and started:
                time.sleep(4)  # whoever watches sees it land
            CARRYING.clear()
            SEEN.pop("driving", None)
            if tab:
                try:
                    tab.close()
                except (OSError, RuntimeError):
                    pass


def whose(asked):
    """The address of the profile behind one of LinkedIn's numbers for people ("me": their own), as LinkedIn itself says it."""
    number = str(asked["number"])
    if not re.fullmatch(r"me|ACoA[\w-]{20,80}", number):
        raise UsageError("that is no number of a person")
    tab = carry.Tab()
    try:
        tab.open(f"https://www.linkedin.com/in/{number}")
        landed = tab.until(lambda url: carry.member(url) and carry.member(url) != number.lower(), 10, "location.href")
        return {"url": landed if carry.member(landed) not in ("", number.lower()) else ""}
    finally:
        tab.close()


# ---------------------------------------------------------------- what the bot may ask

def print_page(asked):
    with PRINTING:
        return {"pdf": base64.b64encode(cdp.print_pdf(str(asked["html"]), asked.get("page_size"), float(asked.get("scale") or 1))).decode()}


def code(asked):
    return mailbox.code(str(asked["site"]), int(asked.get("minutes") or 10), int(asked.get("wait") or 0), lambda host: remote.call("signing_in", site=host))


ROUTES = {"site": site, "status": status, "google": google, "carry": carry_out, "whose": whose, "driving": lambda asked: {"browser": cached("driving", 2, driving)},
          "gws": lambda asked: mailbox.look(asked["argv"]), "code": code, "print": print_page}


class Answer(local.Answer):
    def routes(self):
        return ROUTES

    def may(self, name):
        caller = peer_user(self.request)
        return caller == self.server.friends[0] or caller == self.server.friends[1] and name in FOR_THE_BOT

    def do_GET(self):
        name = self.path.strip("/")
        if WATCH and name in ("watch", "watch/still"):
            return self.stream(WATCH.events(pictures=name == "watch"), name)
        self.work(None, None, name)

    def do_POST(self):
        name = self.path.strip("/")
        if name.startswith("backup/"):
            return self.work(self.put_away, name.removeprefix("backup/"), "backup")
        super().do_POST()

    def put_away(self, name):
        left = int(self.headers.get("Content-Length") or 0)
        if not 0 < left < LARGEST_BACKUP:
            raise UsageError("a backup of 1 byte to 1.5 GB")
        with tempfile.NamedTemporaryFile(suffix=".gz") as file:
            while left:
                part = self.rfile.read(min(left, 1 << 20))
                if not part:
                    raise UsageError("the backup was cut off")
                file.write(part)
                left -= len(part)
            file.flush()
            return mailbox.keep_copy(Path(file.name), name)


def main():
    global WATCH
    os.umask(0o077)
    os.environ.pop("JH_SAFE", None)  # this is the safe
    if os.environ.get("JH_CHROME_CDP") and os.environ.get("MCP_AUTH_TOKEN"):
        WATCH = Watch(os.environ["JH_CHROME_CDP"], about=lambda: cached("driving", 0.6, driving), show=lambda tab: tell_browser({"type": "tab", "id": tab}), start=tell_browser)
    if os.environ.get("KABOOTAR_RELAY") == "1":
        threading.Thread(target=watch_browser, daemon=True).start()
        threading.Thread(target=watch_door, daemon=True).start()
    friends = (os.environ.get("KABOOTAR_USER", "kabootar"), os.environ["KABOOTAR_BOT_USER"])
    print(f"safe for {friends[1]}", flush=True)
    local.Server(os.environ["KABOOTAR_SAFE"], Answer, friends).serve_forever()


if __name__ == "__main__":
    main()
