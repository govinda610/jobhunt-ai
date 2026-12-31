"""python3 -m kabootar.demo [FOLDER] [--big]: the whole app on this computer, with made-up people. Nothing goes out and nothing real is
read. The bot is played by a small script: it answers in the chat (with the model when this computer is signed in to one),
does what was approved without doing anything, and makes a place for whoever takes up an invite.

--big: as much as a real search has after a few weeks: 6,000 found jobs, 190 that passed, 1,200 people, 80 posts.

It prints a sign-in link for Asha, who has been here a while, and an invite for someone new."""

import base64
import atexit
import html
import json
import os
import random
import re
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BIG = "--big" in sys.argv
FOLDER = [word for word in sys.argv[1:] if not word.startswith("--")]
TOP = Path(FOLDER[0] if FOLDER else tempfile.mkdtemp(dir="/tmp", prefix="kb-demo-"))
PORT = int(os.environ.get("KABOOTAR_PORT", "8790"))
URL = os.environ.get("KABOOTAR_URL", f"http://localhost:{PORT}")
CHROME = next((path for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"), shutil.which("chromium")) if path and Path(path).exists()), None)
CDP, FAKE_BROWSER = PORT + 1000, PORT + 2000
os.environ.update(KABOOTAR_HOME=str(TOP / "home"), KABOOTAR_DESKS=str(TOP / "desks"), KABOOTAR_SAFES=str(TOP / "safes"), KABOOTAR_MOST_PEOPLE="50", KB_LINKED=str(TOP / "linked.txt"))

from jh import applications, cdp, db, wsparse  # noqa: E402
from kabootar import demo_later, ledger, store, web, words  # noqa: E402
from kabootar.gate import Gate  # noqa: E402
from kabootar.hub import Hub  # noqa: E402
from kabootar.workspace import APP  # noqa: E402

NOW = datetime.now(timezone.utc)
STUBS = {
    "gws": 'echo \'{"token_valid": false}\'',
    "ws": 'case "$*" in "jobs --url"*locked*) sleep 3; echo "LOGIN NEEDED: sign in to see this job"; exit 1;; "jobs --url"*gone*) echo "This job is no longer accepting applications"; exit;; '
          '"jobs --url"*--follow*) sleep 6; cat "$KB_LINKED"; printf "\\n\\n== company\\047s own posting ==\\nnot found: no matching job\\n"; exit;; "jobs --url"*) sleep 5; cat "$KB_LINKED"; exit;; '
          '"reviews employer"*) sleep 3; printf "== ambitionbox ==\\nJalebi Analytics\\n  4.2/5 | 640 employee reviews | Jalebi Analytics is rated 4.2/5.\\n  https://reviews.example/jalebi\\n"; exit;; news*) exit 1;; esac; '
          'in=$(cat "$HOME/signed-in" 2>/dev/null); case "$*" in *test*) for s in $in; do case "$*" in *$s*) echo "ready"; exit;; esac; done; echo "not ready";; *) for s in linkedin naukri indeed glassdoor; do case "$in" in *$s*) ;; *) echo "- chrome:$s [needs_login] $s";; esac; done; echo "ready: $in";; esac',
    "pots": "true",
    # the models one could be signed in to; everything else goes to the real pi, when this computer has it
    "pi": 'case "$*" in *--list-models*) cat <<END\nprovider model context max-out thinking images\n'
          + "\\n".join(f"{name.replace('/', ' ')} 1M 128K yes {'yes' if 'glm' not in name or 'flash' in name else 'no'}" for name in (
              "anthropic/claude-opus-5-6", "anthropic/claude-sonnet-5-6", "anthropic/claude-haiku-5-5", "anthropic/claude-fable-5-2", "zai/glm-5.4", "zai/glm-5.3", "zai/glm-5.3-flash",
              "minimax/MiniMax-M3.1-Flash", "kimi-coding/kimi-for-coding", "qwen-token-plan-individual/qwen4-max")).replace("\\n", "\n")
          + f'\nEND\nexit;; esac; exec {shutil.which("pi") or "false"} "$@"',
}
POSTING = """{title} at {company}

About the role
You will own reporting for our {team} team: find out what is slowing them down, build the numbers they look at every morning, and tell them plainly what the numbers mean.

What you will do
- Turn messy exports into tables people trust
- Build and look after dashboards in Power BI
- Explain one finding a week to people who do not like spreadsheets

What we ask
- {years} years with SQL and a BI tool
- Clear writing
- Python is a plus, not a must

What you get
Hybrid work, health cover for your family, and a manager who reads what you send."""
MORE = "\n\nHow we hire\nOne call with the manager, one small task you can do in an evening, one hour with the team. We answer everyone within two weeks."
JOBS = [  # title, company, place, pay, years, fit, rating, culture
    ("Senior Data Analyst", "Lotus Logistics", "Pune", "18-24 LPA", 4, 88, 4.3, 4), ("Business Analyst, Growth", "Paperboat Bank", "Mumbai", None, 3, 84, 4.1, 4),
    ("Analytics Engineer", "Tamarind Health", "Bengaluru", "22-28 LPA", 5, 81, 4.6, 5), ("Data Analyst", "Monsoon Retail", "Pune", "12-16 LPA", 3, 77, 3.8, 3),
    ("Product Analyst", "Kite & Co", "Remote, India", None, 4, 74, None, None), ("Lead Analyst, Supply Chain", "Banyan Foods", "Hyderabad", "30-36 LPA", 10, 71, 3.9, 3),
    ("Reporting Specialist", "Ganga Insurance", "Noida", "10-13 LPA", 2, 62, 3.4, 3),
]
PEOPLE = [("Farah Khan", "Analytics Manager", "Lotus Logistics", "ex-colleague", "yes"), ("Dev Pillai", "Talent Partner", "Lotus Logistics", "recruiter-inhouse", "no"), ("Leela Rao", "Head of Growth", "Paperboat Bank", "alumni", "yes"),
          ("Imran Sheikh", "Data Lead", "Tamarind Health", "hiring-manager", "no"), ("Noor Bhatia", "Senior Analyst", "Monsoon Retail", "first-degree", "yes")]


def stamp(**ago):
    return (NOW - timedelta(**ago)).strftime("%Y-%m-%dT%H:%M:%SZ")


def later(hours):
    return (NOW + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_place(person, unix_user):
    """A workspace, a desk and a stand-in bot for one person."""
    home = TOP / "people" / person
    workspace = home / ".pots" / "bots" / "career" / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "HOME": str(home), "PATH": f"{TOP / 'bin'}:{os.environ['PATH']}", "JH_HOME": str(workspace), "JH_GATE": str(TOP / f"{person}.sock"), "JH_SAFE": str(TOP / "safes" / unix_user / "safe.sock"),
           "KABOOTAR_DESK": str(TOP / "desks" / unix_user / "desk.sock"), "KABOOTAR_USER": os.environ.get("USER", "me"), "PYTHONPATH": str(REPO)}
    for secret in ("MCP_AUTH_TOKEN", "JH_CHROME_CDP", "WS_URL"):
        env.pop(secret, None)
    safe = {**env, "KABOOTAR_SAFE": env["JH_SAFE"], "KABOOTAR_BOT_USER": env["KABOOTAR_USER"], "JH_CHROME_CDP": f"http://127.0.0.1:{CDP}", "WS_URL": f"http://127.0.0.1:{FAKE_BROWSER}", "MCP_AUTH_TOKEN": person}
    subprocess.run([sys.executable, "-m", "jh.cli", "init"], cwd=REPO, env=env, check=True, capture_output=True)
    skills = workspace / ".pi" / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    if not (skills / "onboarding").exists():
        (skills / "onboarding").symlink_to(REPO / "skills" / "onboarding")
    log = sqlite3.connect(workspace.parent / "bot.sqlite")
    log.execute("CREATE TABLE IF NOT EXISTS gw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT, kind TEXT, at INTEGER, place TEXT, message TEXT, person TEXT, from_me INTEGER, text TEXT, raw TEXT)")
    for table in ("bot_working (place TEXT)", "pi_tasks (id INTEGER PRIMARY KEY, conversation_id TEXT, status TEXT, kind TEXT)", "pi_entries (id INTEGER PRIMARY KEY, conversation_id TEXT, record TEXT)"):
        log.execute(f"CREATE TABLE IF NOT EXISTS {table}")  # what Pots keeps about the work going on
    log.commit()
    log.close()
    if not (workspace.parent / "bot.json").exists():
        (workspace.parent / "bot.json").write_text(json.dumps({"name": "career", "model": "anthropic/claude-opus-5-6", "thinking": "medium", "channels": []}))
    for folder in ("desks", "safes"):
        (TOP / folder / unix_user).mkdir(parents=True, exist_ok=True)
    threading.Thread(target=Gate(TOP / f"{person}.sock", HUB.act, only={"id": person}).serve_forever, daemon=True).start()
    beside([sys.executable, "-m", "kabootar.desk"], cwd=REPO, env=env)
    beside([sys.executable, "-m", "kabootar.safe"], cwd=REPO, env=safe)
    threading.Thread(target=Bot(person, home, workspace).run, daemon=True).start()
    return workspace


class FakeBrowser(BaseHTTPRequestHandler):
    """Stands in for the browser each person has on a server, and for every website in it: Chrome runs with all names leading here,
    so nothing typed goes anywhere. A sign-in page, and an employer's application form the bot can fill in."""
    people = {}  # person -> {"tabs": their tabs, "at": the one shown, "bot": the one the bot works in, "moved": when it did, "held"}
    forms = {}  # address of a form -> {"title", "fields": [{"q", "options", "long", "file", "optional"}]}
    STYLE = ("body{margin:0;font:16px Arial;background:#f3f2ee;color:#222}.top{background:#fff;border-bottom:1px solid #ccc;padding:14px 28px;color:#555}"
             "form,.done{background:#fff;border-radius:10px;padding:26px 36px;width:600px;margin:26px auto 60px}h1{font-size:26px;margin:0 0 6px}p{color:#555;margin:0 0 10px}label,legend{display:block;font-size:14px;color:#444;margin:16px 0 5px}"
             "input,select,textarea{box-sizing:border-box;width:100%;min-height:40px;padding:8px 10px;border:1px solid #888;border-radius:5px;font:16px Arial;background:#fff}textarea{height:92px}:focus{outline:3px solid #0a66c2}"
             ".bad{border-color:#b3261e}button{width:100%;background:#0a66c2;color:#fff;border:0;border-radius:24px;height:46px;font:bold 16px Arial;margin-top:22px}")

    @classmethod
    def of(cls, person):
        return cls.people.setdefault(person, {"tabs": [], "at": "", "bot": "", "moved": 0, "held": False})

    @staticmethod
    def chrome(path="json/list"):
        with urllib.request.urlopen(f"http://127.0.0.1:{CDP}/{path}", timeout=10) as answer:
            return json.load(answer)

    @classmethod
    def tell(cls, tab, method, **params):
        with cdp.Connection(f"ws://127.0.0.1:{CDP}/devtools/page/{tab}") as chrome:
            return chrome.call(method, **params)

    @classmethod
    def open(cls, person, url):
        """A new tab, shown at once. A made-up site has no certificate, so it is http here."""
        with cdp.Connection(cls.chrome("json/version")["webSocketDebuggerUrl"]) as chrome:
            tab = chrome.call("Target.createTarget", url=re.sub("^https:", "http:", url))["targetId"]
        page = cls.of(person)
        page["at"] = tab
        page["tabs"].append(tab)
        return tab

    # ---- the websites

    def site(self):
        host, path = self.headers["Host"], self.path.partition("?")[0]
        form = self.forms.get(f"{host}{path}")
        if path == "/thanks":
            title, inner = "Thank you for applying", "<div class=done><h1>Thank you for applying</h1><p>We have received your application. (Made up: nothing went anywhere.)</p></div>"
        elif form:
            title, inner = form["title"], f"<form onsubmit=\"event.preventDefault();location='/thanks'\"><h1>{html.escape(form['title'])}</h1><p>A made-up employer's form.</p>{''.join(self.box(n, field) for n, field in enumerate(form['fields']))}<button>Submit application</button></form>"
        elif any(name in host for name in ("linkedin", "naukri", "indeed", "glassdoor")) and path != "/messages":
            title, inner = f"Sign in to {host}", ("<form onsubmit=\"event.preventDefault();fetch('/signed-in',{method:'POST'}).then(()=>this.innerHTML='<h1>You are signed in.</h1><p>This page is made up.</p>')\"><h1>Sign in</h1><p>This page is made up: nothing you type here goes anywhere.</p>"
                                                  "<label for=e>Email or phone</label><input id=e required><label for=p>Password</label><input id=p type=password required><button>Sign in</button></form>")
        else:
            title, inner = host, f"<div class=done><h1>{html.escape(host)}</h1><p>A made-up page.</p></div>"
        self.reply(f"<!doctype html><html><head><title>{html.escape(title)}</title><style>{self.STYLE}</style></head><body><div class=top>{html.escape(host)}</div>{inner}</body></html>".encode(), "text/html; charset=utf-8")

    @staticmethod
    def box(n, field):
        must = "" if field.get("optional") else "required"
        if field.get("options"):
            box = f"<select id=f{n} {must}><option value=''></option>{''.join(f'<option>{html.escape(option)}</option>' for option in field['options'])}</select>"
        elif field.get("long"):
            box = f"<textarea id=f{n} {must}></textarea>"
        else:
            box = f"<input id=f{n} {'type=file' if field.get('file') else ''} {must}>"
        return f"<div class=field><label for=f{n}>{html.escape(field['q'])}{' *' if must else ''}</label>{box}</div>"

    # ---- the browser's own server

    def do_GET(self):
        if not self.path.startswith("/ui/api/"):
            return self.site()
        page = self.of(self.person())
        there = {tab["id"]: tab for tab in self.chrome() if tab["type"] == "page"}
        page["tabs"] = [tab for tab in page["tabs"] if tab in there]
        bot, ago = page["bot"] if page["bot"] in there else "", round(time.time() - page["moved"])
        if self.path.endswith("/driving"):
            return self.reply(json.dumps({"held": page["held"], "bot": bot if ago < 120 else "", "url": there[bot]["url"] if bot else "", "ago": ago if bot else None}).encode(), "application/json")
        tab = there.get(page["at"]) or next(iter(there.values()))
        picture = base64.b64decode(self.tell(tab["id"], "Page.captureScreenshot", format="jpeg", quality=70)["data"])
        size = json.loads(self.tell(tab["id"], "Runtime.evaluate", expression="JSON.stringify([innerWidth, innerHeight])")["result"]["value"])
        self.reply(picture, "image/jpeg", json.dumps({"width": size[0], "height": size[1], "url": tab["url"], "title": tab["title"], "tab": tab["id"], "tabs": [{"id": t, "title": there[t]["title"]} for t in page["tabs"]], "bot": bot, "held": page["held"]}))

    def do_POST(self):
        if self.path == "/signed-in":
            with (TOP / "people" / "asha" / "signed-in").open("a") as file:
                file.write(f"chrome:{next(site for site in ('linkedin', 'naukri', 'indeed', 'glassdoor') if site in self.headers['Host'])} ")
            return self.reply(b"{}", "application/json")
        if "Authorization" not in self.headers:  # Chrome itself, asking its maker for something
            return self.reply(b"", "text/plain")
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        page, kind = self.of(self.person()), asked["type"]
        if kind == "hold":
            page["held"] = asked["on"]
        elif kind == "open":
            self.open(self.person(), asked["url"])
        elif kind == "tab":
            page["at"] = asked["id"]
        elif kind == "text":
            self.tell(page["at"], "Input.insertText", text=asked["text"])
        elif kind == "key":
            code = {"Enter": 13, "Backspace": 8, "Tab": 9, "Escape": 27, "Delete": 46, "ArrowUp": 38, "ArrowDown": 40}.get(asked["key"], 0)
            for how in ("keyDown", "keyUp"):
                self.tell(page["at"], "Input.dispatchKeyEvent", type=how, key=asked["key"], code=asked["key"], windowsVirtualKeyCode=code, **({"text": "\r"} if asked["key"] == "Enter" and how == "keyDown" else {}))
        elif kind == "scroll":
            self.tell(page["at"], "Input.dispatchMouseEvent", type="mouseWheel", x=asked.get("x", 100), y=asked.get("y", 100), deltaX=0, deltaY=asked.get("dy", 400))
        elif kind == "click":
            for how in ("mousePressed", "mouseReleased"):
                self.tell(page["at"], "Input.dispatchMouseEvent", type=how, x=asked["x"], y=asked["y"], button="left", clickCount=1)
        elif kind == "back":
            self.tell(page["at"], "Runtime.evaluate", expression="history.back()")
        self.reply(b'{"ok": true}', "application/json")

    def person(self):
        return self.headers["Authorization"].removeprefix("Bearer ")

    def reply(self, body, kind, info=""):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("x-info", info)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def answers_in(said):
    """[(question, answer)] of "Put these in: Q: A; Q: A"."""
    listed = re.search(r"into the open form[^:]*: ([^\n]*)", said)
    return [tuple(pair.split(": ", 1)) for pair in listed[1].split("; ") if ": " in pair] if listed else []


class Bot:
    """Plays the career bot: answers what is typed in the chat it was typed in, shows what it is doing meanwhile, and pretends
    to do what it is woken for. Some words get a scripted answer, so every state of the app can be seen."""

    def __init__(self, person, home, folder):
        self.person, self.home, self.workspace = person, home, folder
        self.typed = folder.parent / "terminal" / "platform.jsonl"
        self.busy = self.stopped = False
        self.desks, self.runs, self.turn = set(), 0, threading.Lock()
        BOTS[person] = self

    def db(self):
        return sqlite3.connect(self.workspace.parent / "bot.sqlite")

    def log(self, text, me, place=None, files=None, channel="terminal", at=None, raw=None):
        with self.db() as conn:
            conn.execute("INSERT INTO gw_events (channel, kind, at, place, message, person, from_me, text, raw) VALUES (?, 'message', ?, ?, ?, '', ?, ?, ?)",
                         (channel, at or int(time.time() * 1000), place or f"dm-{self.person}", f"m{time.time_ns()}", int(me), text, json.dumps(raw or {"files": files}) if raw or files else None))

    def work(self, place, steps):
        """What Pots' own tables show while the bot works: where, and its last tool call."""
        with self.db() as conn:
            conn.execute("INSERT INTO bot_working VALUES (?)", (place,))
            conn.execute("INSERT INTO pi_tasks (conversation_id, status, kind) VALUES ('1', 'running', 'pi.tool')")
        self.tell(at="begin")
        for command, seconds in steps:
            record = {"model": [{"role": "assistant", "content": [{"type": "toolCall", "name": "bash", "arguments": {"command": command}}]}]}
            with self.db() as conn:
                conn.execute("INSERT INTO pi_entries (conversation_id, record) VALUES ('1', ?)", (json.dumps(record),))
            self.tell(at="step", name="bash", args=json.dumps({"command": command}))
            until = time.time() + seconds
            while time.time() < until and not self.stopped:
                time.sleep(0.05)

    def rest(self, place):
        with self.db() as conn:
            conn.execute("DELETE FROM bot_working WHERE place = ?", (place,))
            conn.execute("UPDATE pi_tasks SET status = 'terminal'")

    def tell(self, **event):
        """What the add-on in Pots says (bot/live): here the demo's own words."""
        for desk in list(self.desks):
            try:
                desk.sendall(json.dumps({"run": self.runs, "main": True, "stopped": False, **event}).encode() + b"\n")
            except OSError:
                self.desks.discard(desk)

    def live(self):
        path = self.workspace.parents[2] / "live.sock"
        path.unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX) as door:
            door.bind(str(path))
            door.listen()
            while True:
                link, _ = door.accept()
                self.desks.add(link)
                threading.Thread(target=self.told, args=(link,), daemon=True).start()

    def told(self, link):
        for line in link.makefile():
            self.stopped = json.loads(line)["do"] == "stop"

    def write(self, text, place):
        """Its answer, a word at a time. Returns what was written before somebody pressed Stop."""
        said = ""
        for word in re.findall(r"\S+\s*|\s+", text):
            if self.stopped:
                return said
            self.tell(at="text", n=0, **{"from": len(said)}, text=word)
            said += word
            time.sleep(0.028)
        self.tell(at="text", n=0, **{"from": len(said)}, text="", to=place, whole=True)
        return said

    def status(self):
        """What Pots says about a bot that is awake."""
        path = self.workspace.parent / "control.sock"
        path.unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX) as door:
            door.bind(str(path))
            door.listen()
            while True:
                link, _ = door.accept()
                with link:
                    link.recv(4096)
                    link.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + json.dumps({"ok": True, "result": {"busy": self.busy, "children": 0}}).encode())

    def run(self):
        threading.Thread(target=self.status, daemon=True).start()
        threading.Thread(target=self.live, daemon=True).start()
        lines = 0
        while True:
            time.sleep(0.7)
            try:
                typed = self.typed.read_text().splitlines() if self.typed.exists() else []
                for line in map(json.loads, typed[lines:]):
                    if line["person"] == APP:
                        threading.Thread(target=self.woken, args=(line["text"],), daemon=True).start()
                    else:
                        self.log(line["text"], False, line["place"], [file["name"] for file in line.get("files") or []] or None)
                        threading.Thread(target=self.reply, args=(line["text"], line["place"]), daemon=True).start()
                lines = len(typed)
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def reply(self, said, place, channel="terminal"):
        with self.turn:
            self.busy, self.stopped, self.runs = True, False, self.runs + 1
            where = f"{channel}:#{place}"
            try:
                steps, answer = self.answer(said)
                self.work(where, steps)
                text = "" if self.stopped else answer()
                if text and not self.stopped and len(self.write(text, where)) >= len(text.rstrip()) - 1:
                    self.log(text, True, place, channel=channel)
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            self.rest(where)
            self.busy = False
            self.tell(at="end", stopped=self.stopped)

    def answer(self, said):
        """(the steps it takes, then what it does and says)."""
        asked = said.split("\n\n(I'm looking at")[0].lower()
        job = re.search(r"\bjob (\d+)", said)
        if asked.startswith(("yes, do it", "no, leave it")):
            return [("jh week", 2)], lambda: "Done. I'll go by that from the next round on." if asked.startswith("yes") else "All right, it stays as it is."
        if "stop" in asked:
            return [("jh list", 1)], lambda: "Stopped. I had only read the posting again; nothing went out."
        if "referral" in asked and "prepare" in asked and job:
            return [("jh contact list", 2), ("jh resume render", 3), ("jh act propose --kind referral_ask", 2)], lambda: self.both(int(job[1]), said)
        site = re.match(r"sign me in to (\w+)", asked)
        if site:
            return [("ws browse open", 2), ("jh code", 3), ("ws browse type", 2)], lambda: self.sign_in(site[1])
        if "browser" in asked or "fill" in asked or "open form" in asked:
            return [("ws browse open", 1)], lambda: self.fill(said)
        if any(word in asked for word in ("resume", "summary", "weakest", "shorter", "cv")):
            return [("jh resume show", 2), ("jh claims check", 2)], self.tighten
        if "brief" in asked:
            return [("jh list", 2), ("gws gmail list", 2)], self.brief
        return [("jh list", 2), ("ws jobs search", 2)], lambda: self.talk(said)

    def sign_in(self, site):
        with (TOP / "people" / self.person / "signed-in").open("a") as file:
            file.write(f"chrome:{site} ")
        return f"{site.capitalize()} is connected. They emailed a code, I read it and typed it in."

    def talk(self, said):
        with db.connect(self.workspace / "jh.db") as conn:
            jobs = "\n".join(f"{row['title']} at {row['name']}, {row['location']}, fit {row['fit']}" for row in conn.execute("SELECT j.*, c.name FROM jobs j JOIN companies c ON c.id = j.company_id ORDER BY fit DESC LIMIT 8"))
        try:
            return words.model("You are Kabootar, a dry, warm messenger pigeon who works as a career agent. Answer in at most 70 plain words. No bird noises, no emoji. Use only the facts given.",
                               f"Jobs that passed the checks:\n{jobs or 'none yet'}\nWaiting for a yes: {HUB.waiting(self.person)}\n\nThe person says: {said}")
        except words.NoWords as error:
            return str(error)

    def both(self, job_id, said):
        """A referral note first, the application ready behind it."""
        with db.connect(self.workspace / "jh.db") as conn:
            job = job_card(conn, job_id)
            friends = conn.execute("SELECT c.*, o.name AS company FROM contacts c JOIN companies o ON o.id = c.company_id WHERE o.name = ? AND c.connected = 'yes'", (job["company"],)).fetchall()
        friend = next((friend for friend in friends if friend["name"] in said), friends[0] if friends else None)
        if not friend:
            return f"I don't know anyone at {job['company']} who is connected to you. I'll look for someone."
        first = friend["name"].split()[0]
        note = propose(self.person, self.workspace, "referral_ask", f"contact:{friend['id']}", f"Ask {first} for a referral at {job['company']}",
                       f"Hi {first}, I'm applying for the {job['title']} role at {job['company']}. Would you be willing to refer me? Happy to send my resume and a two-line summary.",
                       f"{friend['name']} works at {job['company']} and you're connected. A referral gets read first.",
                       {"contact": friend["id"], "who": friend["name"], "title": friend["title"], "company": job["company"], "url": friend["profile_url"], "connected": "yes", "role": friend["kind"], "job": job})
        application(self.person, self.workspace, job_id)
        app = next(event["id"] for event in ledger.list(self.person, state="proposed")["events"] if event["kind"] == "apply" and event["target"] == f"job:{job_id}")
        return f"I wrote to {first} for a referral first: [Read the note](#/approve/{note}). The application is ready behind it, so it can go once {first} has answered: [The application](#/approve/{app})."

    def fill(self, said):
        """The application form they name or look at, open in the person's browser with the answers in, the ones only on their screen
        too. It is never submitted here."""
        waiting = [event for event in ledger.list(self.person, state="proposed")["events"] if event["kind"] == "apply"]
        named = re.search(r"request (\d+)", said)
        apply = next((event for event in waiting if named and event["id"] == int(named[1])), None if named else next(iter(waiting), None))
        if not apply:
            return "There's no application waiting, so there's no form to fill in."
        form = json.loads(apply["body"])
        typed = re.search(r"not saved yet: ([^\n]*)\)$", said)
        typed = dict(pair.split(": ", 1) for pair in typed[1].split(" | ") if ": " in pair) if typed else {}
        answers = {field["q"]: typed.get(field["q"], field.get("a")) or "" for field in form["fields"]}
        answers |= {q: a for q, a in answers_in(said) if q in answers}
        address = form["url"].partition("//")[2]
        page = FakeBrowser.of(self.person)
        there = {tab["id"]: tab["url"] for tab in FakeBrowser.chrome()}
        tab = next((tab for tab in reversed(page["tabs"]) if there.get(tab, "").endswith(address)), None) or FakeBrowser.open(self.person, form["url"])
        page["bot"], page["moved"] = tab, time.time()
        time.sleep(1.2)
        self.type_in(page, tab, answers)
        if page["held"]:
            return "You took the browser, so I stopped. Give it back when you like, and I go on from there."
        empty = [q for q, a in answers.items() if not a and not next(field for field in form["fields"] if field["q"] == q).get("optional")]
        return (f"The form is open in your browser with your answers in. {'Still empty: ' + '; '.join(q.rstrip('?') for q in empty) + '. ' if empty else ''}"
                f"I haven't submitted anything: that's yours.")

    def type_in(self, page, tab, answers):
        """Letter by letter, as fast as the real one; what stands in a box already stays."""
        with cdp.Connection(f"ws://127.0.0.1:{CDP}/devtools/page/{tab}") as chrome:
            look = lambda code: chrome.call("Runtime.evaluate", expression=code, returnByValue=True)["result"].get("value")  # noqa: E731
            for n, q in enumerate(look("[...document.querySelectorAll('.field label')].map(l => l.innerText.replace(' *', ''))") or []):
                if page["held"] or self.stopped:
                    return
                kind = look(f"(e => e.value ? '' : (e.scrollIntoView({{block:'center'}}), e.focus(), e.type))(document.getElementById('f{n}'))")
                page["moved"] = time.time()
                if kind == "file":
                    node = chrome.call("Runtime.evaluate", expression=f"document.getElementById('f{n}')")["result"]["objectId"]
                    chrome.call("DOM.setFileInputFiles", objectId=node, files=[str(TOP / "asha-verma-resume.pdf")])
                elif kind == "select-one":
                    look(f"document.getElementById('f{n}').value = {json.dumps(answers.get(q, ''))}")
                elif kind:
                    for letter in answers.get(q, ""):
                        if page["held"] or self.stopped:
                            return
                        chrome.call("Input.insertText", text=letter)
                        time.sleep(0.02)
                time.sleep(0.35)
            page["moved"] = time.time()

    def tighten(self):
        path = self.workspace / "profile" / "resume" / "main.json"
        content = json.loads(path.read_text())
        content["basics"]["summary"] = "Machine learning engineer, 7 years: **production ML and LLM systems** for payments, retail and logistics, from data pipelines to monitored services."
        path.write_text(json.dumps(content, indent=1))
        return "I tightened your summary to one sentence and kept every fact. [See it](#/docs/cv-main)"

    def brief(self):
        waiting = [event for event in ledger.list(self.person, state="proposed")["events"]][:3]
        links = ", ".join(f"[{event['card'].get('who') or event['card'].get('job', {}).get('company') or 'one'}](#/approve/{event['id']})" for event in waiting)
        return f"Since yesterday: two new jobs passed my checks, and Leela hasn't answered yet. Waiting for your yes: {links}. Nothing went out without you."

    def woken(self, wake):
        time.sleep(2)
        if demo_later.woken(self.workspace, wake, lambda *request: propose(self.person, self.workspace, *request)):
            return
        done = re.search(r"jh act start (\d+)", wake)
        if done:
            event = int(done[1])
            ledger.start(self.person, event)
            page = FakeBrowser.of(self.person)
            form = next((tab for tab, url in ((tab["id"], tab["url"].partition("//")[2]) for tab in FakeBrowser.chrome()) if tab in page["tabs"] and url in FakeBrowser.forms), None)
            page["bot"], page["moved"] = form or FakeBrowser.open(self.person, "https://www.example.com/messages"), time.time()
            if form:
                time.sleep(2)
                FakeBrowser.tell(form, "Runtime.evaluate", expression="document.querySelector('form').requestSubmit()")
            time.sleep(4 if form else 12)
            page["bot"] = ""
            HUB.act(self.person, "done", {"id": event, "seen": "It stands last in the thread."})
            job = ledger.get(self.person, event)["target"].partition("job:")[2]
            if job:  # what `jh act done` records on a server
                with db.connect(self.workspace / "jh.db") as conn:
                    applications.sent(conn, int(job), "agent")
        elif "first questions" in wake:
            self.log("Hello. I've read your CV and I know what you're after. I'm out looking now; the first jobs usually take me a few hours. If something is wrong in your resume, fix it in Documents.", True)
            fill(self.workspace, some=4)
        elif "prepare an application for job" in wake:
            job = int(re.search(r"for job (\d+)", wake)[1])
            self.work(f"terminal:#dm-{self.person}", [("jh resume render", 3), ("jh act propose --kind apply", 2)])
            self.rest(f"terminal:#dm-{self.person}")
            self.tell(at="end")
            application(self.person, self.workspace, job)
        else:
            again = re.search(r"asked for request (\d+)", wake)
            if again:
                old = ledger.get(self.person, int(again[1]))
                HUB.act(self.person, "propose", {"kind": old["kind"], "target": old["target"], "summary": old["summary"], "body": old["body"], "reason": old["reason"], "card": json.dumps(old["card"])})


class DemoTelegram:
    """The person's Telegram chat, made up: what the app writes there reaches the bot, and the bot answers there."""
    name, token = "kabootar_demo_bot", "0:demo"

    def chat(self, person):
        return 4242

    files = {}  # Telegram's id for a file -> its bytes

    def rings(self, person):
        return False

    def file(self, file_id):
        return self.files[file_id]

    def from_app(self, person, chat, text, files=()):
        bot = BOTS[person]
        for number, (name, kind, content) in enumerate(files):
            self.files[name] = content
            bot.log((not number and text) or "(a file)", False, "telegram:4242", channel="telegram", raw={"document": {"file_id": name, "file_name": name, "mime_type": kind}})
        if not files:
            bot.log(text, False, "telegram:4242", channel="telegram")
        threading.Thread(target=bot.reply, args=(text, "telegram:4242", "telegram"), daemon=True).start()

    def __getattr__(self, name):  # asking, settling, refreshing messages: there is no Telegram to show them in
        return lambda *args, **more: None


def seed_chats(person):
    """Some talk from before: the bot's own notes, Telegram, and an older chat of the app."""
    bot, day = BOTS[person], 86_400_000
    now = int(time.time() * 1000)
    lines = [
        ("Good morning. I went through 41 new postings overnight; three passed my checks. The best is Senior Data Analyst at Lotus Logistics.", True, f"dm-{person}", "terminal", now - 2 * day),
        ("Anything new today?", False, "telegram:4242", "telegram", now - day - 3_600_000),
        ("Two jobs, and a note for Leela that waits for your yes. They're in the app.", True, "telegram:4242", "telegram", now - day - 3_500_000),
        ("ok, later", False, "telegram:4242", "telegram", now - day - 3_400_000),
        ("Should I ask Farah before I apply to Lotus?", False, f"dm-{person}--lotusfarah1", "terminal", now - day),
        ("Yes. You worked with Farah, and a referral gets your application read first. Say the word and I write the note.", True, f"dm-{person}--lotusfarah1", "terminal", now - day + 60_000),
        ("Leela accepted your connection request. I'll wait two days before I ask her anything.", True, f"dm-{person}", "terminal", now - 5 * 3_600_000),
    ]
    for text, me, place, channel, at in lines:
        bot.log(text, me, place, channel=channel, at=at)
    store.put_state(person, "chats", {"lotusfarah1": {"t": "Farah before Lotus"}})
    HUB.telegram_link(person)
    store.run("UPDATE telegram_links SET chat = 4242 WHERE person = ?", person)


def fill(workspace, some=99):
    """Jobs and people that passed every check."""
    with db.connect(workspace / "jh.db") as conn:
        for title, company, place, pay, years, fit, rating, culture in JOBS[:some]:
            conn.execute("""INSERT INTO companies (name, rating, rating_reviews, culture, outlook, intel_note, intel_at, rated_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                         (company, rating, 900 if rating else None, culture, culture, f"People like their managers; hiring in {place}; no layoffs in the last year" if culture else None, stamp(days=1), stamp(days=1), stamp(days=3), stamp(days=1)))
            company_id = conn.execute("SELECT id FROM companies WHERE name = ?", (company,)).fetchone()[0]
            if rating:
                conn.execute("INSERT INTO company_ratings (company_id, source, rating, reviews, fetched_at) VALUES (?, 'ambitionbox', ?, 700, ?), (?, 'glassdoor', ?, 200, ?)", (company_id, rating, stamp(days=1), company_id, round(rating - 0.2, 1), stamp(days=1)))
            slug = re.sub(r"\W+", "-", f"{company}-{title}".lower())
            conn.execute("""INSERT INTO jobs (company_id, canonical_url, title, location, country, comp_text, exp_text, description, posted_at, first_seen, last_seen, freshness, verified_at, verified_where, vetted_at, work_fit, goal_fit, judge_note, judged_at, fit, ghost, sources)
                            VALUES (?, ?, ?, ?, 'IN', ?, ?, ?, ?, ?, ?, 'verified_open', ?, 'employer', ?, 4, 4, ?, ?, ?, 10, 'demo')""",
                         (company_id, f"https://careers.example.com/{slug}", title, place, pay, f"{years}+ years", POSTING.format(title=title, company=company, team=place.split(",")[0], years=years) + MORE,
                          stamp(days=2), stamp(days=1), stamp(hours=2), stamp(hours=3), stamp(hours=5), "Close to what you did last year, one step up.", stamp(hours=4), fit))
        for name, title, company, kind, connected in PEOPLE:
            row = conn.execute("SELECT id FROM companies WHERE name = ?", (company,)).fetchone()
            if row:
                conn.execute("INSERT OR IGNORE INTO contacts (name, company_id, title, kind, connected, connected_as_of, as_of, strength, profile_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 3, ?, ?, ?)",
                             (name, row[0], title, kind, connected, stamp(days=2)[:10], stamp(days=2)[:10], f"https://www.linkedin.com/in/example-{name.lower().replace(' ', '-')}", stamp(days=9), stamp(days=2)))
        settings = workspace / "profile" / "preferences.toml"
        (workspace / "pay" / "rates.json").write_text(json.dumps({"currency": "INR", "at": stamp(days=0), "rates": {"USD": 90, "SGD": 70, "AED": 24.5, "EUR": 100, "GBP": 118, "CHF": 107, "JPY": 0.58}}))
        text = settings.read_text()
        settings.write_text(text.replace("roles = []", 'roles = ["Data Analyst", "Business Analyst", "Analytics Engineer"]').replace("locations = []", 'locations = ["Pune", "Mumbai"]').replace("skills = []", 'skills = ["SQL", "Power BI", "Excel", "Python"]')
                            .replace("max_years = 99", "max_years = 7") if "roles = []" in text else text)


TITLES = ["Data Analyst", "Business Analyst", "Analytics Engineer", "Product Analyst", "BI Developer", "Senior Data Analyst", "Marketing Analyst", "Data Engineer"]
FIRMS = ["Cobalt Pay", "Ginger Rail", "Saffron Labs", "Kite Grocers", "Neem Health", "Indigo Freight", "Mango Learning", "Teak Insurance", "Lantern Media", "Basil Travel", "Pepper Retail", "Jute Finance"]
PLACES = ["Pune", "Mumbai", "Bengaluru", "Hyderabad", "Remote, India", "Gurugram", "Chennai"]
BOARDS = ["linkedin_guest", "naukri", "hirist", "iimjobs", "company-site"]


def fill_found(workspace, many=180, passed=0):
    """What the bot's rounds found: most of it not checked yet, or halfway; `passed` of it through every check. Then the record
    of those rounds, and one thing it is repairing."""
    rng = random.Random(7)
    firms = FIRMS + [f"{word} {kind}" for kind in ("Systems", "Works", "Mills", "Capital", "Studio") for word in ("Amber", "Bamboo", "Cedar", "Dune", "Ember", "Fern", "Garnet", "Harbour", "Iris", "Juniper")] * (many > 1000)
    with db.connect(workspace / "jh.db") as conn:
        for firm in firms:
            rated = rng.random() < 0.6
            conn.execute("INSERT OR IGNORE INTO companies (name, rating, culture, outlook, intel_note, intel_at, rated_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (firm, round(rng.uniform(3.2, 4.7), 1) if rated else None, 4 if rated else None, 4 if rated else None, "Steady growth; managers rated well; no layoffs in the last year" if rated else None,
                          stamp(days=1) if rated else None, stamp(days=2) if rated else None, stamp(days=9), stamp(days=9)))
        conn.execute("""INSERT INTO company_ratings (company_id, source, rating, reviews, fetched_at) SELECT id, 'ambitionbox', rating, 60 + id * 7, rated_at FROM companies c
                        WHERE rating IS NOT NULL AND NOT EXISTS (SELECT 1 FROM company_ratings r WHERE r.company_id = c.id)""")
        ids = {row["name"]: row["id"] for row in conn.execute("SELECT id, name FROM companies")}
        for n in range(many + passed):
            firm, title, place, done = rng.choice(firms), rng.choice(TITLES), rng.choice(PLACES), n < passed
            seen, slug = stamp(hours=rng.randint(1, 140)), re.sub(r"\W+", "-", title.lower())
            text = POSTING.format(title=title, company=firm, team=place.split(",")[0], years=rng.randint(1, 8)) + MORE if done or n % 9 else ""
            read = done or (text and n % 3 == 0)  # read and seen open, not judged yet
            conn.execute("""INSERT INTO jobs (company_id, canonical_url, title, location, country, description, posted_at, first_seen, last_seen, fit, sources, remote, vet_problem, comp_text,
                                              freshness, verified_at, verified_where, vetted_at, work_fit, goal_fit, judge_note, judged_at, ghost)
                            VALUES (?, ?, ?, ?, 'IN', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 10)""",
                         (ids[firm], f"https://jobs.example.com/{n}-{slug}", title, place, text, seen, seen, stamp(hours=1), rng.randint(55, 92), ",".join(rng.sample(BOARDS, rng.randint(1, 2))),
                          int(place.startswith("Remote")), None if text else "The page asked to sign in", rng.choice(["12-18 LPA", "20-26 LPA", None]), "verified_open" if read else "unverified", stamp(hours=3) if read else None,
                          "board" if read else None, stamp(hours=3) if read else None, 4 if done else None, 4 if done else None, "The work you do now, with more say in it." if done else None,
                          stamp(hours=rng.randint(1, 60)) if done else None))
        for n in range(many // 25):  # read, and nothing for this person
            conn.execute("""INSERT INTO jobs (company_id, canonical_url, title, location, country, description, posted_at, first_seen, last_seen, fit, sources, freshness, verified_at, verified_where, vetted_at,
                                              work_fit, goal_fit, judge_note, judged_at, ghost, reasons)
                            VALUES (?, ?, ?, ?, 'IN', 'You will sell.', ?, ?, ?, 0, ?, 'verified_open', ?, 'board', ?, 0, 0, ?, ?, 10, ?)""",
                         (ids[rng.choice(firms)], f"https://jobs.example.com/out-{n}", rng.choice(["Sales Executive", "Java Developer", "Field Sales Lead", "Marketing Intern", "Store Manager"]), rng.choice(PLACES),
                          stamp(days=2), stamp(hours=rng.randint(1, 140)), stamp(hours=1), rng.choice(BOARDS), stamp(hours=3), stamp(hours=3), "Sales or shop work, no analysis in it.", stamp(hours=2),
                          json.dumps({"fit": ["excluded: judged irrelevant (work 0/5)"]})))
        if passed:  # a firm that passed was looked up
            conn.execute("UPDATE companies SET rated_at = COALESCE(rated_at, ?), intel_at = COALESCE(intel_at, ?) WHERE id IN (SELECT company_id FROM jobs WHERE judged_at IS NOT NULL)", (stamp(days=1), stamp(days=1)))
        for lane, searches, found, new, fails, error in (("linkedin_guest", 14, 380, 61, 0, None), ("naukri", 9, 240, 44, 0, None), ("hirist", 4, 52, 9, 0, None),
                                                         ("iimjobs", 3, 0, 0, 3, "The site changed its page; I can't read the results"), ("company-12", 1, 6, 1, 0, None), ("company-31", 1, 3, 0, 0, None)):
            for k in range(searches):
                conn.execute("INSERT OR REPLACE INTO searches (name, lane, last_at, found, fits, new, fails, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (f"{lane}:{k}", lane, stamp(hours=k + 1), found // searches, found // searches // 3, new // searches, fails, error))
        week = {"asked": {"today": 31, "week": 212}, "found": {"today": 140, "week": 1180}, "new": {"today": 22, "week": 236}, "failed": {"today": 3, "week": 19},
                "read": {"today": 48, "week": 301}, "unreadable": {"today": 2, "week": 17}, "judged": {"today": 12, "week": 64}}
        repairs = [{"what": "iimjobs stopped returning results: its page changed. I'm reading it another way.", "since": stamp(days=2), "days": 2}]
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('doctor', ?)", (json.dumps({"ok": False, "findings": repairs, "stages": week, "at": stamp(hours=1)}),))


FIRST = ["Aarav", "Meera", "Kabir", "Zoya", "Rohan", "Ishita", "Vikram", "Sana", "Arjun", "Nandini", "Faiz", "Tara", "Dhruv", "Lakshmi", "Omar", "Ritu", "Sameer", "Anaya", "Gautam", "Hina"]
LAST = ["Iyer", "Kapoor", "Menon", "Qureshi", "Das", "Reddy", "Bose", "Joshi", "Nair", "Sethi", "Chawla", "Ghosh", "Patil", "Mirza", "Kulkarni", "Dutta"]
WORK = ["Data Lead", "Analytics Manager", "Talent Partner", "Senior Analyst", "Head of Data", "Recruiter", "Product Manager", "Data Scientist", "Director, Analytics", "Software Engineer"]
POSTS = ["We're growing the analytics team and I'm looking for a {title} in {place}. You'd work with me directly: messy data, real decisions, no dashboards nobody opens. {years}+ years of SQL. Comment or send me a message with two lines about yourself.",
         "Hiring! {title}, {place}. We just closed a big quarter and need somebody who can tell us why. If you like explaining numbers to people who don't like numbers, write to me. Referrals welcome.",
         "My team at {company} has an opening for a {title} ({place}, hybrid). I read every application myself. Tell me about one analysis that changed what somebody did."]


def fill_people(workspace, connections=26, posts=9):
    """Connections at companies that are hiring, companies where nobody is known, and people who posted an opening."""
    rng = random.Random(11)
    with db.connect(workspace / "jh.db") as conn:
        firms = [firm for n, firm in enumerate(conn.execute("SELECT id, name FROM companies ORDER BY id").fetchall()) if n % 5]  # one in five: nobody there
        for n in range(connections + posts):
            firm, title, name = rng.choice(firms), rng.choice(WORK), f"{FIRST[n % len(FIRST)]} {LAST[(n * 7 + n // len(FIRST)) % len(LAST)]}{f' {chr(65 + n // 320)}.' if n >= 320 else ''}"
            poster = n >= connections
            slug = re.sub(r"\W+", "-", name.lower())
            conn.execute("INSERT OR IGNORE INTO contacts (name, company_id, title, kind, connected, connected_as_of, as_of, strength, last_contact, profile_url, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (name, firm["id"], title, "hiring-manager" if poster else "first-degree", ("yes" if n % 4 == 0 else "no") if poster else "yes", stamp(days=20)[:10], stamp(days=20)[:10], rng.randint(1, 4),
                          stamp(days=rng.randint(100, 700)) if rng.random() < 0.3 else None, f"https://www.linkedin.com/in/example-{slug}-{n}", stamp(days=9), stamp(days=2)))
            if poster:
                role, place = rng.choice(TITLES), rng.choice(["Pune", "Mumbai", "Remote, India", "Bengaluru"])
                text = rng.choice(POSTS).format(title=role, place=place, company=firm["name"], years=rng.randint(2, 6)) + "\n\n#hiring #analytics"
                seen = stamp(hours=rng.randint(1, 150))
                conn.execute("INSERT INTO jobs (company_id, canonical_url, title, location, country, description, posted_at, first_seen, last_seen, fit, sources, freshness, verified_at, verified_where, vetted_at) VALUES (?, ?, ?, ?, 'IN', ?, ?, ?, ?, ?, 'linkedin-post', 'verified_open', ?, 'post', ?)",
                             (firm["id"], f"https://www.linkedin.com/posts/example-{slug}-{n}", role, place, f"{text}\n\nPosted by {name}, {title} at {firm['name']}. Asks for {role}.", seen, seen, seen, rng.randint(62, 90), stamp(hours=2), stamp(hours=2)))


def propose(person, workspace, kind, target, summary, body, reason, card, hours=46):
    result = HUB.act(person, "propose", {"kind": kind, "target": target, "summary": summary, "body": body, "reason": reason, "card": json.dumps(card)})
    if hours < 0:
        with ledger.opened(person) as conn:
            conn.execute("UPDATE events SET expires_at = ?, created_at = ? WHERE id = ?", (later(hours), later(hours - 48), result["id"]))
    return result["id"]


def job_card(conn, job_id):
    return dict(conn.execute("SELECT j.id, j.title, j.canonical_url AS url, j.fit, c.name AS company FROM jobs j JOIN companies c ON c.id = j.company_id WHERE j.id = ?", (job_id,)).fetchone())


def application(person, workspace, job_id):
    with db.connect(workspace / "jh.db") as conn:
        job = job_card(conn, job_id)
    folder = workspace / "out" / f"job-{job_id}"
    folder.mkdir(parents=True, exist_ok=True)
    resume = workspace / "profile" / "resume" / "main.json"
    content = json.loads(resume.read_text()) if resume.exists() else json.loads((REPO / "jh" / "resume_templates" / "sample.json").read_text())
    (folder / "resume.json").write_text(json.dumps(demo_later.tailored(content), indent=1))
    (folder / "keywords.md").write_text(f"# Keywords: {job['title']}, {job['company']} (job {job_id})\n")
    shutil.copyfile(REPO / "jh" / "resume_templates" / "modern" / "preview.png", folder / "resume.png")
    me = content["basics"]
    (folder / "letter.md").write_text(f"Dear hiring team,\n\nI'd like to be your {job['title']}. For the last years I have turned messy exports into numbers people act on.\n\nYour posting asks for clear writing. I explain one finding a week to people who don't like spreadsheets, and they come back for more.\n\nRegards,\n{me['name']}\n")
    form = {"url": job["url"], "template": "modern", "resume": f"out/job-{job_id}/resume.json", "letter": f"out/job-{job_id}/letter.md", "fields": [
        {"q": "Full name", "a": me["name"], "from": "Your resume"}, {"q": "Email", "a": me.get("email", ""), "from": "Your resume"}, {"q": "Phone", "a": me.get("phone", ""), "from": "Your resume"},
        {"q": "Why this role?", "a": f"It is the work I already do, one step up, and {job['company']} seems to read what analysts send.", "from": "I wrote this", "long": True},
        {"q": "Notice period", "a": "" if job_id % 2 else "60 days", "from": "Your saved answers"}, {"q": "Can you start in Pune?", "a": "", "options": ["Yes", "No"]}, {"q": "Anything else?", "a": "", "optional": True}]}
    FakeBrowser.forms[job["url"].partition("//")[2]] = {"title": f"Apply: {job['title']}", "fields": [*form["fields"][:3], {"q": "Resume", "file": True}, *form["fields"][3:]]}
    propose(person, workspace, "apply", f"job:{job_id}", f"Apply: {job['title']} at {job['company']}", json.dumps(form), "It fits what you want and closes soon.", {"job": job})


def settle_asha(workspace):
    """Someone who has been here a while: a resume, jobs, requests of every kind, some of them asleep."""
    fill(workspace)
    fill_found(workspace, *((6000, 185) if BIG else ()))
    fill_people(workspace, *((1200, 80) if BIG else ()))
    with db.connect(workspace / "jh.db") as conn:  # as the rounds store it: the pay in figures, the years as a label
        for row in conn.execute("SELECT DISTINCT comp_text FROM jobs WHERE comp_text IS NOT NULL").fetchall():
            pay = wsparse.parse_pay(row["comp_text"])
            conn.execute("UPDATE jobs SET comp_min = ?, comp_max = ?, comp_currency = ? WHERE comp_text = ?", (pay["comp_min"], pay["comp_max"], pay["comp_currency"], row["comp_text"]))
        for row in conn.execute("SELECT id, description FROM jobs WHERE exp_text IS NULL AND vetted_at IS NOT NULL").fetchall():
            conn.execute("UPDATE jobs SET exp_text = ? WHERE id = ?", (wsparse.years_asked(row["description"]), row["id"]))
    folder = workspace / "profile" / "resume"
    folder.mkdir(exist_ok=True)
    content = json.loads((REPO / "jh" / "resume_templates" / "sample.json").read_text())
    (folder / "main.json").write_text(json.dumps(content, indent=1))
    (folder / "library.json").write_text(json.dumps({"main": {"name": "My resume", "template": "modern"}}))
    with db.connect(workspace / "jh.db") as conn:
        jobs = [job_card(conn, row["id"]) for row in conn.execute("SELECT id FROM jobs WHERE sources = 'demo' ORDER BY fit DESC").fetchall()]
        people = {row["name"]: dict(row) for row in conn.execute("SELECT c.*, o.name AS company FROM contacts c JOIN companies o ON o.id = c.company_id")}
    apply_as_before(workspace, jobs[6]["id"])
    demo_later.settle(workspace)
    application("asha", workspace, jobs[0]["id"])
    for job in jobs[1:4]:  # written for a job, and not asked about yet
        folder = shutil.copytree(workspace / "out" / f"job-{jobs[0]['id']}", workspace / "out" / f"{job['company'].lower().replace(' ', '-')}-2026-12")
        (folder / "keywords.md").write_text(f"# Keywords: {job['title']}, {job['company']} (job {job['id']})\n")

    def to(name, job):
        p = people[name]
        return {"contact": p["id"], "who": name, "title": p["title"], "company": p["company"], "url": p["profile_url"], "connected": p["connected"], "as_of": p["connected_as_of"], "role": p["kind"], "job": job}

    propose("asha", workspace, "referral_ask", f"contact:{people['Leela Rao']['id']}", "Ask Leela for a referral at Paperboat Bank", "Hi Leela, it's been a while since college. I saw that Paperboat is hiring a Business Analyst for Growth, which is the work I do now at my logistics firm. Would you be willing to refer me, or tell me whether the team is a good one? Happy to send my resume.",
            "Leela runs Growth at Paperboat Bank and you studied together. A referral there gets read first.", to("Leela Rao", jobs[1]))
    know_leela("asha", workspace, people["Leela Rao"])
    propose("asha", workspace, "connect", f"contact:{people['Imran Sheikh']['id']}", "Connect with Imran, Data Lead at Tamarind Health", "Hi Imran, I build reporting for a logistics firm in Pune and saw your Analytics Engineer opening. I'd like to hear how your team works. Glad to connect.",
            "Imran is hiring for the Analytics Engineer role.", to("Imran Sheikh", jobs[2]))
    for days in (4, 9):  # two of the month's three LinkedIn notes are used
        note = propose("asha", workspace, "connect", f"contact:{8000 + days}", "Connect with somebody who posted", "Hi, I liked your post about reporting for small shops. Glad to connect.", "They posted an opening.", {"who": ("Maya Dutta", "Omar Qureshi")[days > 5], "connected": "no"})
        with ledger.opened("asha") as conn:
            conn.execute("UPDATE events SET state = 'done', approved_by = 'app', created_at = ?, approved_at = ?, started_at = ?, done_at = ? WHERE id = ?", (stamp(days=days), stamp(days=days), stamp(days=days), stamp(days=days), note))
    propose("asha", workspace, "email_send", "email:careers@monsoonretail.example", "Email Monsoon Retail about the Data Analyst role", "Hello, I'm applying for the Data Analyst role in Pune. My resume is attached. I have built daily reporting for retail stock for four years and can start after a 60 day notice period.\n\nRegards,\nAsha",
            "The posting asks for an email instead of a form.", {"to": "careers@monsoonretail.example", "subject": "Data Analyst, Pune", "attachments": ["out/resume.pdf"], "job": jobs[3]})
    propose("asha", workspace, "message", f"contact:{people['Noor Bhatia']['id']}", "Reactivate Noor at Monsoon Retail", None, "Noor works on the team you'd join.", to("Noor Bhatia", jobs[3]))
    for name, job in (("Farah Khan", jobs[0]), ("Dev Pillai", jobs[0])):
        propose("asha", workspace, "message", f"contact:{people[name]['id']}", f"Write to {name}", f"Hi {name.split()[0]}, are you still hiring analysts? I'd love to hear about the team.", f"{name} works at Lotus Logistics.", to(name, job), hours=-30)


def apply_as_before(workspace, sent_by_bot):
    """Applications at every stage, known from every source, and a pile of old ones nobody ever answered."""
    def mail(number, sender, subject):
        return {"source": "mail", "mail": {"id": f"demo{number}", "thread": f"demo{number}", "subject": subject, "from": sender}}

    rng = random.Random(5)
    with db.connect(workspace / "jh.db") as conn:
        add = lambda company, title, days, **how: applications.add(conn, company, title, **{"source": how.get("by") or "person", "at": stamp(days=days), **how})["id"]  # noqa: E731
        said = lambda app, stage, how, **more: applications.record(conn, app, stage, **{"source": "agent", **how}, **more)  # noqa: E731
        first = add(*conn.execute("SELECT c.name, j.title FROM jobs j JOIN companies c ON c.id = j.company_id WHERE j.id = ?", (sent_by_bot,)).fetchone(), 6, by="agent")
        said(first, "seen", mail(1, "jobs-noreply@linkedin.com", "Your application was viewed by Ganga Insurance"), at=stamp(hours=20))
        talk = add("Marigold Foods", "Senior Analyst, Pricing", 16, by="agent")
        said(talk, "screening", mail(2, "ritu@marigoldfoods.example", "Quick call about your application?"), at=stamp(days=9))
        said(talk, "interview", mail(3, "ritu@marigoldfoods.example", "Invitation: interview with the pricing team"), at=stamp(hours=26), when=later(50)[:14] + "30:00Z", note="Round 1 with Ritu Sethi, 45 minutes, video call")
        applications.note(conn, talk, "Ritu said the team is six people and reports to the CFO.")
        test = add("Juniper Works", "Analytics Engineer", 11, by="agent")
        said(test, "assessment", mail(4, "no-reply@tests.example", "Your take-home task for Juniper Works"), at=stamp(days=1), when=later(96)[:10] + "T00:00:00Z", note="SQL and a short write-up, about two hours")
        met = add("Harbour Capital", "Business Analyst", 24)
        said(met, "interview", {"source": "person"}, at=stamp(days=7), when=stamp(days=1))
        said(add("Teak Insurance", "Lead Analyst", 33, by="agent"), "offer", mail(5, "offers@teakinsurance.example", "Your offer from Teak Insurance"), at=stamp(days=2), when=later(140)[:10] + "T00:00:00Z", note="24 LPA fixed, 2 LPA variable")
        said(add("Neem Health", "Product Analyst", 19, by="agent"), "rejected", mail(6, "careers@neemhealth.example", "About your application"), at=stamp(days=8))
        said(add("Cobalt Pay", "Data Analyst", 12, by="agent"), "seen", {"source": "portal"}, at=stamp(days=4))
        add("Saffron Labs", "BI Developer", 25)
        add("Lantern Media", "Marketing Analyst", 8, **mail(7, "no-reply@greenhouse-mail.io", "Thank you for applying to Lantern Media"))
        add("Basil Travel", "Data Analyst", 3, by="agent")
        for n in range(80):  # years of applying by hand, brought in from a LinkedIn export
            old = add(rng.choice(FIRMS) + rng.choice([" Labs", " Group", " Digital", " India"]), f"{rng.choice(TITLES)}{rng.choice(['', ', Growth', ', Risk', ' II', ', Supply'])}", rng.randint(120, 900))
            if n % 9 == 0:
                said(old, "rejected", {"source": "person"}, at=stamp(days=100))


def know_leela(person, workspace, leela):
    """What passed between Asha and one friend: a message that went out, the answer, notes, and a next step."""
    note = propose(person, workspace, "message", f"contact:{leela['id']}", "Say hello to Leela", "Hi Leela, I saw your talk on store dashboards. It made me rethink ours. How is Mumbai treating you?", "You studied together and lost touch.",
                   {"contact": leela["id"], "who": leela["name"], "title": leela["title"], "company": leela["company"], "url": leela["profile_url"], "connected": "yes", "role": leela["kind"]})
    with ledger.opened(person) as conn:
        conn.execute("UPDATE events SET state = 'done', created_at = ?, approved_at = ?, started_at = ?, done_at = ? WHERE id = ?", (*[stamp(days=12)] * 4, note))
    with db.connect(workspace / "jh.db") as conn:
        card = json.dumps({"from": "agent", "at": stamp(days=11)})
        conn.execute("INSERT INTO events (created_at, direction, kind, target, state, summary, card) VALUES (?, 'in', 'reply', ?, 'logged', ?, ?)",
                     (stamp(days=11), f"contact:{leela['id']}", "Asha! So good to hear from you. Mumbai is loud and I love it. We are growing the team, by the way.", card))
        conn.execute("UPDATE contacts SET notes_path = 'people/leela-rao.md', last_contact = ?, next_step = 'Ask how the new team is shaping up', next_at = ? WHERE id = ?", (stamp(days=11), later(72)[:10] + "T00:00:00Z", leela["id"]))
    (workspace / "people" / "leela-rao.md").write_text("Same batch in college, ran the photography club with me.\nPrefers messages to calls. Has a daughter who started school this year.\n")


def beside(command, **how):
    """Runs a program for as long as the demo runs."""
    atexit.register(subprocess.Popen(command, **how).terminate)


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit())  # so what runs beside it is stopped too
    (TOP / "bin").mkdir(parents=True, exist_ok=True)
    for name, body in STUBS.items():
        (TOP / "bin" / name).write_text(f"#!/bin/sh\n{body}\n")
        (TOP / "bin" / name).chmod(0o755)
    (TOP / "linked.txt").write_text("Senior Reporting Analyst · Jalebi Analytics · Pune\nposted: " + stamp(days=2)[:10] + " · experience: 4-6 yrs · salary: ₹20-26 LPA\nskills: SQL, Power BI, Python\nurl: https://jobs.example/jalebi/reporting-analyst\n\n"
                                    + POSTING.format(title="Senior Reporting Analyst", company="Jalebi Analytics", team="sales", years=4))  # what any job link reads as, except .../locked and .../gone
    (TOP / "asha-verma-resume.pdf").write_bytes(b"%PDF-1.4 made up")
    store.prepare()
    try:
        os.environ["ZAI_API_KEY"] = words.key_of("zai") or ""  # for pi, handed on in memory; nothing is copied
    except (OSError, KeyError):
        print("no model login on this computer: the bird can't write")
    if CHROME:
        beside([CHROME, "--headless=new", f"--remote-debugging-port={CDP}", f"--user-data-dir={TOP / 'chrome'}", "--window-size=1280,860", f"--host-resolver-rules=MAP * 127.0.0.1:{FAKE_BROWSER}", "--disable-features=HttpsUpgrades,HttpsFirstBalancedModeAutoEnable", "--no-first-run", "--mute-audio", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", FAKE_BROWSER), FakeBrowser).serve_forever, daemon=True).start()
    HUB.deliver = lambda person, event, name, note: HUB.desk(person, "wake", {"id": name, "note": note})  # the stand-in bot sends everything here, never the safe
    threading.Thread(target=HUB.release, daemon=True).start()
    HUB.telegram = DemoTelegram()
    store.add_person("asha", "Asha Verma", "kb-asha", owner=True, state="ready")
    settle_asha(make_place("asha", "kb-asha"))
    seed_chats("asha")
    web.serve(HUB, PORT, os.environ.get("KABOOTAR_ADDRESS", "127.0.0.1"))
    print(f"Asha, who has been here a while: {HUB.invite('asha')}\nSomeone new:                     {HUB.invite(name='')}", flush=True)
    requests = TOP / "home" / "requests"
    while True:  # what deploy/person.sh does on a server
        time.sleep(1)
        for request in requests.iterdir() if requests.exists() else ():
            person = request.name
            request.unlink()
            time.sleep(6)
            make_place(person, store.person(person)["unix_user"])
            store.set_person(person, state="setup")


HUB = Hub(URL)
BOTS = {}  # person -> the stand-in bot
if __name__ == "__main__":
    main()
