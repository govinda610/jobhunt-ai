"""python3 -m kabootar.demo [FOLDER]: the whole app on this computer, with made-up people. Nothing goes out and nothing real is
read. The bot is played by a small script: it answers in the chat (with the model when this computer is signed in to one),
does what was approved without doing anything, and makes a place for whoever takes up an invite.

It prints a sign-in link for Asha, who has been here a while, and an invite for someone new."""

import base64
import json
import os
import re
import shutil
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
TOP = Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(dir="/tmp", prefix="kb-demo-"))
PORT = int(os.environ.get("KABOOTAR_PORT", "8790"))
URL = os.environ.get("KABOOTAR_URL", f"http://localhost:{PORT}")
CHROME = next((path for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome"), shutil.which("chromium")) if path and Path(path).exists()), None)
CDP, FAKE_BROWSER = PORT + 1000, PORT + 2000
os.environ.update(KABOOTAR_HOME=str(TOP / "home"), KABOOTAR_DESKS=str(TOP / "desks"), KABOOTAR_MOST_PEOPLE="50")

from jh import db  # noqa: E402
from kabootar import ledger, store, web, words  # noqa: E402
from kabootar.gate import Gate  # noqa: E402
from kabootar.hub import Hub  # noqa: E402

NOW = datetime.now(timezone.utc)
STUBS = {
    "gws": 'echo \'{"token_valid": false}\'',
    "ws": 'in=$(cat "$HOME/signed-in" 2>/dev/null); case "$*" in *test*) for s in $in; do case "$*" in *$s*) echo "ready"; exit;; esac; done; echo "not ready";; *) echo "ready: $in";; esac',
    "pots": 'printf "%s\\n" "$8 $*" >> "$HOME/wakes.log"',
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
    env = {**os.environ, "HOME": str(home), "PATH": f"{TOP / 'bin'}:{os.environ['PATH']}", "JH_HOME": str(workspace), "JH_GATE": str(TOP / f"{person}.sock"), "JH_CHROME_CDP": f"http://127.0.0.1:{CDP}",
           "KABOOTAR_DESK": str(TOP / "desks" / unix_user / "desk.sock"), "WS_URL": f"http://127.0.0.1:{FAKE_BROWSER}", "MCP_AUTH_TOKEN": person, "KABOOTAR_USER": os.environ.get("USER", "me"), "PYTHONPATH": str(REPO)}
    subprocess.run([sys.executable, "-m", "jh.cli", "init"], cwd=REPO, env=env, check=True, capture_output=True)
    skills = workspace / ".pi" / "skills"
    skills.mkdir(parents=True, exist_ok=True)
    if not (skills / "onboarding").exists():
        (skills / "onboarding").symlink_to(REPO / "skills" / "onboarding")
    log = sqlite3.connect(workspace.parent / "bot.sqlite")
    log.execute("CREATE TABLE IF NOT EXISTS gw_events (id INTEGER PRIMARY KEY AUTOINCREMENT, channel TEXT, kind TEXT, at INTEGER, place TEXT, message TEXT, person TEXT, from_me INTEGER, text TEXT, raw TEXT)")
    log.commit()
    log.close()
    (TOP / "desks" / unix_user).mkdir(parents=True, exist_ok=True)
    threading.Thread(target=Gate(TOP / f"{person}.sock", HUB.act, only={"id": person}).serve_forever, daemon=True).start()
    subprocess.Popen([sys.executable, "-m", "kabootar.desk"], cwd=REPO, env=env)
    threading.Thread(target=Bot(person, home, workspace).run, daemon=True).start()
    return workspace


class FakeBrowser(BaseHTTPRequestHandler):
    """Stands in for the browser each person has on a server: one made-up sign-in page, drawn by Chrome."""
    pages = {}  # person -> what is on their page
    PAGE = """<!doctype html><html><head><style>body{{margin:0;font:18px Arial;background:#f3f2ee;display:grid;place-items:center;height:760px}}form{{background:#fff;border-radius:10px;padding:36px;width:340px}}
      h1{{font-size:30px;margin:0 0 4px}}p{{color:#555}}div{{border:1px solid #777;border-radius:5px;height:50px;line-height:50px;padding:0 12px;margin:14px 0;color:#777}}.on{{outline:3px solid #0a66c2}}.full{{color:#111}}b{{display:block;background:#0a66c2;color:#fff;text-align:center;border-radius:28px;line-height:52px;margin-top:20px}}</style></head><body><form><h1>{title}</h1>{form}</form></body></html>"""

    def do_GET(self):
        page = self.pages.setdefault(self.person(), {"site": "a made-up site", "fields": ["", ""], "at": 0, "in": False})
        shown = [text or hint for text, hint in zip(page["fields"], ("Email or phone", "Password"), strict=True)]
        shown[1] = "•" * len(page["fields"][1]) if page["fields"][1] else shown[1]
        form = "<p>You are signed in. This page is made up.</p>" if page["in"] else f"<p>This page is made up: nothing you type here goes anywhere.</p>{''.join(f'<div class={chr(34)}{'on ' * (page['at'] == n)}{'full' * bool(page['fields'][n])}{chr(34)}>{text}</div>' for n, text in enumerate(shown))}<b>Sign in</b>"
        from jh import cdp
        with urllib.request.urlopen(f"http://127.0.0.1:{CDP}/json/version") as answer:
            address = json.load(answer)["webSocketDebuggerUrl"]
        with cdp.Connection(address) as chrome:
            target = chrome.call("Target.createTarget", url="about:blank")["targetId"]
            session = chrome.call("Target.attachToTarget", targetId=target, flatten=True)["sessionId"]
            frame = chrome.call("Page.getFrameTree", session=session)["frameTree"]["frame"]["id"]
            chrome.call("Emulation.setDeviceMetricsOverride", session=session, width=1280, height=760, deviceScaleFactor=1, mobile=False)
            chrome.call("Page.setDocumentContent", session=session, frameId=frame, html=self.PAGE.format(title=page["site"], form=form))
            picture = base64.b64decode(chrome.call("Page.captureScreenshot", session=session, format="jpeg", quality=70)["data"])
            chrome.call("Target.closeTarget", targetId=target)
        self.reply(picture, "image/jpeg")

    def do_POST(self):
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        page = self.pages.setdefault(self.person(), {"site": "", "fields": ["", ""], "at": 0, "in": False})
        if asked["type"] == "open":
            page |= {"site": asked["url"].split("/")[2].removeprefix("www."), "fields": ["", ""], "at": 0, "in": False}
        elif asked["type"] == "text":
            page["fields"][page["at"]] += asked["text"]
        elif asked["type"] == "key" and asked["key"] == "Backspace":
            page["fields"][page["at"]] = page["fields"][page["at"]][:-1]
        elif asked["type"] == "key" and asked["key"] == "Tab":
            page["at"] = 1 - page["at"]
        elif asked["type"] == "click" and asked["y"] < 452:
            page["at"] = int(asked["y"] > 388)
        elif all(page["fields"]):
            page["in"] = True
            with (TOP / "people" / self.person() / "signed-in").open("a") as file:
                file.write(f"chrome:{next(site for site in ('linkedin', 'naukri', 'indeed', 'glassdoor') if site in page['site'])} ")
        self.reply(b'{"ok": true}', "application/json")

    def person(self):
        return self.headers["Authorization"].removeprefix("Bearer ")

    def reply(self, body, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("x-info", '{"width": 1280, "height": 760}')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Bot:
    """Plays the career bot: answers what is typed, and pretends to do what it is woken for."""

    def __init__(self, person, home, workspace):
        self.person, self.home, self.workspace = person, home, workspace
        self.typed, self.wakes = workspace.parent / "terminal" / "platform.jsonl", home / "wakes.log"

    def log(self, text, me):
        with sqlite3.connect(self.workspace.parent / "bot.sqlite") as conn:
            conn.execute("INSERT INTO gw_events (channel, kind, at, place, message, person, from_me, text) VALUES ('terminal', 'message', ?, 'terminal:#dm', ?, '', ?, ?)",
                         (int(time.time() * 1000), f"m{time.time_ns()}", int(me), text))

    def status(self):
        """What Pots says about a bot that is awake."""
        path = self.workspace.parent / "control.sock"
        path.unlink(missing_ok=True)
        body = json.dumps({"ok": True, "result": {"busy": False, "children": 0}}).encode()
        with socket.socket(socket.AF_UNIX) as door:
            door.bind(str(path))
            door.listen()
            while True:
                link, _ = door.accept()
                with link:
                    link.recv(4096)
                    link.sendall(b"HTTP/1.1 200 OK\r\nConnection: close\r\n\r\n" + body)

    def run(self):
        threading.Thread(target=self.status, daemon=True).start()
        lines, wakes = 0, 0
        while True:
            time.sleep(0.7)
            try:
                typed = self.typed.read_text().splitlines() if self.typed.exists() else []
                for line in typed[lines:]:
                    said = json.loads(line)["text"]
                    self.log(said, False)
                    self.log(self.answer(said), True)
                lines = len(typed)
                woken = self.wakes.read_text().split("\ncareer ") if self.wakes.exists() else []
                for wake in woken[wakes:]:
                    self.woken(wake)
                wakes = len(woken)
            except Exception:  # noqa: BLE001
                traceback.print_exc()

    def answer(self, said):
        with db.connect(self.workspace / "jh.db") as conn:
            jobs = "\n".join(f"{row['title']} at {row['name']}, {row['location']}, fit {row['fit']}" for row in conn.execute("SELECT j.*, c.name FROM jobs j JOIN companies c ON c.id = j.company_id ORDER BY fit DESC LIMIT 8"))
        waiting = HUB.waiting(self.person)
        try:
            return words.model("You are Kabootar, a dry, warm messenger pigeon who works as a career agent. Answer in at most 70 plain words. No bird noises, no emoji. Use only the facts given.",
                               f"Jobs that passed the checks:\n{jobs or 'none yet'}\nWaiting for a yes: {waiting}\n\nThe person says: {said}")
        except words.NoWords as error:
            return str(error)

    def woken(self, wake):
        time.sleep(2)
        done = re.search(r"jh act start (\d+)", wake)
        if done:
            event = int(done[1])
            ledger.start(self.person, event)
            time.sleep(3)
            HUB.act(self.person, "done", {"id": event})
        elif "first questions in the app" in wake:
            self.log("Hello. I've read your CV and I know what you're after. I'm out looking now; the first jobs usually take me a few hours. If something is wrong in your resume, fix it in Documents.", True)
            fill(self.workspace, some=4)
        elif "prepare an application for job" in wake:
            job = int(re.search(r"for job (\d+)", wake)[1])
            application(self.person, self.workspace, job)
        else:
            again = re.search(r"asked for request (\d+)", wake)
            if again:
                old = ledger.get(self.person, int(again[1]))
                HUB.act(self.person, "propose", {"kind": old["kind"], "target": old["target"], "summary": old["summary"], "body": old["body"], "reason": old["reason"], "card": json.dumps(old["card"])})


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
        text = settings.read_text()
        settings.write_text(text.replace("roles = []", 'roles = ["Data Analyst", "Business Analyst", "Analytics Engineer"]').replace("locations = []", 'locations = ["Pune", "Mumbai"]').replace("skills = []", 'skills = ["SQL", "Power BI", "Excel", "Python"]')
                            .replace("max_years = 99", "max_years = 7") if "roles = []" in text else text)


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
    (folder / "resume.json").write_text(json.dumps(content, indent=1))
    me = content["basics"]
    (folder / "letter.md").write_text(f"Dear hiring team,\n\nI'd like to be your {job['title']}. For the last years I have turned messy exports into numbers people act on.\n\nYour posting asks for clear writing. I explain one finding a week to people who don't like spreadsheets, and they come back for more.\n\nRegards,\n{me['name']}\n")
    form = {"url": job["url"], "template": "modern", "resume": f"out/job-{job_id}/resume.json", "letter": f"out/job-{job_id}/letter.md", "fields": [
        {"q": "Full name", "a": me["name"], "from": "Your resume"}, {"q": "Email", "a": me.get("email", ""), "from": "Your resume"}, {"q": "Phone", "a": me.get("phone", ""), "from": "Your resume"},
        {"q": "Why this role?", "a": f"It is the work I already do, one step up, and {job['company']} seems to read what analysts send.", "from": "I wrote this", "long": True},
        {"q": "Notice period", "a": ""}, {"q": "Can you start in Pune?", "a": "", "options": ["Yes", "No"]}, {"q": "Anything else?", "a": "", "optional": True}]}
    propose(person, workspace, "apply", f"job:{job_id}", f"Apply: {job['title']} at {job['company']}", json.dumps(form), "It fits what you want and closes soon.", {"job": job})


def settle_asha(workspace):
    """Someone who has been here a while: a resume, jobs, requests of every kind, some of them asleep."""
    fill(workspace)
    folder = workspace / "profile" / "resume"
    folder.mkdir(exist_ok=True)
    content = json.loads((REPO / "jh" / "resume_templates" / "sample.json").read_text())
    (folder / "main.json").write_text(json.dumps(content, indent=1))
    (folder / "library.json").write_text(json.dumps({"main": {"name": "My resume", "template": "modern"}}))
    with db.connect(workspace / "jh.db") as conn:
        jobs = [job_card(conn, row["id"]) for row in conn.execute("SELECT id FROM jobs ORDER BY fit DESC").fetchall()]
        people = {row["name"]: dict(row) for row in conn.execute("SELECT c.*, o.name AS company FROM contacts c JOIN companies o ON o.id = c.company_id")}
        conn.execute("INSERT INTO applications (job_id, stage, created_at, updated_at) VALUES (?, 'applied', ?, ?)", (jobs[6]["id"], stamp(days=6), stamp(days=5)))
        conn.execute("UPDATE jobs SET status = 'applied' WHERE id = ?", (jobs[6]["id"],))
    application("asha", workspace, jobs[0]["id"])

    def to(name, job):
        p = people[name]
        return {"contact": p["id"], "who": name, "title": p["title"], "company": p["company"], "url": p["profile_url"], "connected": p["connected"], "as_of": p["connected_as_of"], "role": p["kind"], "job": job}

    propose("asha", workspace, "referral_ask", f"contact:{people['Leela Rao']['id']}", "Ask Leela for a referral at Paperboat Bank", "Hi Leela, it's been a while since college. I saw that Paperboat is hiring a Business Analyst for Growth, which is the work I do now at my logistics firm. Would you be willing to refer me, or tell me whether the team is a good one? Happy to send my resume.",
            "Leela runs Growth at Paperboat Bank and you studied together. A referral there gets read first.", to("Leela Rao", jobs[1]))
    propose("asha", workspace, "connect", f"contact:{people['Imran Sheikh']['id']}", "Connect with Imran, Data Lead at Tamarind Health", "Hi Imran, I build reporting for a logistics firm in Pune and saw your Analytics Engineer opening. I'd like to hear how your team works. Glad to connect.",
            "Imran is hiring for the Analytics Engineer role.", to("Imran Sheikh", jobs[2]))
    propose("asha", workspace, "email_send", "email:careers@monsoonretail.example", "Email Monsoon Retail about the Data Analyst role", "Hello, I'm applying for the Data Analyst role in Pune. My resume is attached. I have built daily reporting for retail stock for four years and can start after a 60 day notice period.\n\nRegards,\nAsha",
            "The posting asks for an email instead of a form.", {"to": "careers@monsoonretail.example", "subject": "Data Analyst, Pune", "attachments": ["out/resume.pdf"], "job": jobs[3]})
    propose("asha", workspace, "message", f"contact:{people['Noor Bhatia']['id']}", "Reactivate Noor at Monsoon Retail", None, "Noor works on the team you'd join.", to("Noor Bhatia", jobs[3]))
    for name, job in (("Farah Khan", jobs[0]), ("Dev Pillai", jobs[0])):
        propose("asha", workspace, "message", f"contact:{people[name]['id']}", f"Write to {name}", f"Hi {name.split()[0]}, are you still hiring analysts? I'd love to hear about the team.", f"{name} works at Lotus Logistics.", to(name, job), hours=-30)


def main():
    (TOP / "bin").mkdir(parents=True, exist_ok=True)
    for name, body in STUBS.items():
        (TOP / "bin" / name).write_text(f"#!/bin/sh\n{body}\n")
        (TOP / "bin" / name).chmod(0o755)
    store.prepare()
    try:
        os.environ["KABOOTAR_MODEL_KEY"] = words.model_key()  # handed on in memory; nothing is copied
    except (OSError, KeyError):
        print("no model login on this computer: the bird can't write")
    if CHROME:
        subprocess.Popen([CHROME, "--headless=new", f"--remote-debugging-port={CDP}", f"--user-data-dir={TOP / 'chrome'}", "--no-first-run", "--mute-audio", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=ThreadingHTTPServer(("127.0.0.1", FAKE_BROWSER), FakeBrowser).serve_forever, daemon=True).start()
    threading.Thread(target=HUB.release, daemon=True).start()
    store.add_person("asha", "Asha Verma", "kb-asha", owner=True, state="ready")
    settle_asha(make_place("asha", "kb-asha"))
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
if __name__ == "__main__":
    main()
