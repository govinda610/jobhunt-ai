"""One person's desk: a small server under that person's own Unix account, so their files are only ever read as them. It
listens on a Unix socket and answers only the app's account. What the bot may not have (Google, the browser) is in kabootar/safe.py.

Environment: JH_HOME (the workspace), JH_GATE (the approval socket), KABOOTAR_DESK (this server's socket), KABOOTAR_USER."""

import base64
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import uuid
from pathlib import Path
from urllib.parse import unquote

from jh import act, add_link, cmd_app, offers, profiles, remote, vetting, week, wsparse
from jh.shared import UsageError, open_db
from jh.timeutil import iso, utc_now
from kabootar import asks, company, interview, local, models, paper, words, workspace
from kabootar.live import Live

HOME = Path(os.environ["JH_HOME"]).resolve()
BOT_DIR = HOME.parent
BOT = BOT_DIR.name
PRINTING = threading.Lock()
ADDING = {}  # link -> how far the job behind it is: {"step", "id", "known", "error", "paste"}
LARGEST_FILE, LARGEST_ATTACHED = 12_000_000, 10_000_000  # Pots leaves a bigger attachment where it is
APP = workspace.APP
LIVE = None  # what the bot is writing right now; set by main()


# ---------------------------------------------------------------- reading

def data(asked):
    """Everything the app shows, in one answer. `events`: the requests that wait, so their documents are listed too."""
    wanted = [int(job) for job in asked.get("jobs", []) if str(job).isdigit()]
    return {**workspace.jobs(HOME, wanted), "applied": workspace.applied(HOME), "docs": workspace.docs(HOME, asked.get("applications", [])),
            "settings": workspace.get_settings(HOME), "looks": workspace.looks(HOME), "chats": workspace.chats(BOT_DIR), "coverage": workspace.coverage(HOME)}


def ask_bot_itself(method, path, body=None, timeout=8):
    """Pots' own socket of this bot. None: it doesn't answer."""
    content = json.dumps(body).encode() if body is not None else b""
    try:
        with socket.socket(socket.AF_UNIX) as link:
            link.settimeout(timeout)
            link.connect(str(BOT_DIR / "control.sock"))
            link.sendall(f"{method} {path} HTTP/1.0\r\nHost: bot\r\nContent-Type: application/json\r\nContent-Length: {len(content)}\r\n\r\n".encode() + content)
            answer = b"".join(iter(lambda: link.recv(65536), b""))
        said = json.loads(answer.split(b"\r\n\r\n", 1)[1])
        if not said.get("ok", True):
            print(f"pots: {method} {path}: {said.get('error')}", flush=True)
        return said["result"]
    except (OSError, ValueError, KeyError, IndexError):
        return None


def bot_status():
    """Pots' own word on the bot: awake, busy, stuck on its model."""
    found = ask_bot_itself("GET", "/status", timeout=4)
    if found is None:
        return {"awake": False, "busy": False, "stuck": None}
    return {"awake": True, "busy": bool(found.get("busy") or found.get("children")), "stuck": (found.get("waiting") or {}).get("cause")}


def stop(asked):
    """End what the bot is doing, for real (kabootar/live.py)."""
    return LIVE.stop(lambda method, path, body: ask_bot_itself(method, path, body, 60))


def which_models(asked):
    if asked.get("changes"):
        models.choose(HOME, asked["changes"])
        tend_models(once=True)
    return models.overview(HOME)


def tend_models(once=False):
    """The chosen models are in use everywhere, and the month's money lasts (kabootar/models.py)."""
    while True:
        try:
            for sentence in models.tend(HOME, BOT_DIR, ask_bot_itself, bot_status()["stuck"]):
                remote.call("said", text=sentence, chat="home")
        except Exception as error:  # noqa: BLE001 - tried again in two minutes
            print(f"models: {error!r}", flush=True)
        if once:
            return
        time.sleep(120)


def change_application(asked):
    changed = workspace.change_application(HOME, asked)
    if asked["act"] == "went" and asked["next"] not in ("no", "out"):
        wake({"id": f"debrief-{changed['event']}", "note": asks.note(HOME, "debrief", int(asked["id"]))})
    if changed.get("unnamed"):  # they gave only the link: the bot reads the rest
        wake({"id": f"applied-{changed['id']}", "note": (
            f"[Kabootar app] The person applied to job {changed['job']} themselves and gave only its link (application {changed['id']}). Open the posting, then "
            f"`jh app set {changed['id']} title=\"ROLE\" company=\"COMPANY\"`. Never apply to it again. Say nothing unless the page can't be read.")})
    return changed


def chat(asked):
    """What is new: lines of the conversation, what the bot is doing, and `jobs`, which changes when the jobs do."""
    after = int(asked.get("after") or 0)
    said = workspace.talk(BOT_DIR, after)
    return {"said": said, "more": bool(after and said) and bool(workspace.talk(BOT_DIR, max(line["n"] for line in said), limit=1)), **bot_status(), **workspace.doing(BOT_DIR), "jobs": workspace.jobs_stamp(HOME), "written": workspace.written_by_bot(HOME)}


def me():
    """The person's name in the bot's terminal channel, as Pots makes it from the account."""
    return re.sub(r"[^\w-]+", "-", Path.home().name.lower())


def say(asked):
    """What the person typed, into one chat of the bot's terminal channel: the same bot, the same memory everywhere."""
    text, files = str(asked.get("text") or "").strip()[:12000], [attached(file) for file in (asked.get("files") or [])[:6]]
    if not text and not files:
        raise UsageError("nothing to say")
    LIVE.go()
    write_line(me(), text or "(a file)", str(uuid.uuid4()), asked.get("chat"), files)
    return {}


def history(asked):
    """The lines of one chat before the oldest on screen, and whether there are older ones still."""
    chat = str(asked["chat"])
    said = workspace.talk(BOT_DIR, chat=chat, before=asked.get("before"), limit=60)
    return {"said": said, "more": bool(said) and bool(workspace.talk(BOT_DIR, chat=chat, before=min(line["n"] for line in said), limit=1))}


def attached(file):
    """A file `attach` kept, as a message names it."""
    url = str(file["url"])
    if not re.fullmatch(r"uploads/[0-9a-f-]{36}/[^/]+", url) or not (BOT_DIR / "terminal" / url).is_file():
        raise UsageError("that file is gone: choose it again")
    return {"name": url.rsplit("/", 1)[1], "type": str(file.get("type") or "application/octet-stream")[:100], "url": url, "size": (BOT_DIR / "terminal" / url).stat().st_size}


def attach(asked):
    """Keep a file for the next message, where the bot's terminal channel keeps them (Pots: terminal/dm.js, saveFile)."""
    content = base64.b64decode(asked["content"])
    if len(content) > LARGEST_ATTACHED:
        raise UsageError("that file is too big: 10 MB is the most")
    name = re.sub(r"[\x00-\x1f\x7f/\\]", "", str(asked["name"])).strip().lstrip(".")[-120:] or "file"
    folder = f"uploads/{uuid.uuid4()}"
    (BOT_DIR / "terminal" / folder).mkdir(parents=True, mode=0o700)
    (BOT_DIR / "terminal" / folder / name).write_bytes(content)
    return {"name": name, "type": str(asked.get("type") or "")[:100], "url": f"{folder}/{name}"}


def place_of(chat):
    if chat in (None, "", "home"):
        return f"dm-{me()}"
    if not workspace.CHAT.fullmatch(str(chat)):
        raise UsageError("no such chat")
    return f"dm-{me()}--{chat}"


def write_line(person, text, name, chat=None, files=()):
    line = {"id": f"m-{name}", "type": "message", "at": int(time.time() * 1000), "place": place_of(chat), "person": person, "text": text, **({"files": files} if files else {})}
    folder = BOT_DIR / "terminal"
    folder.mkdir(exist_ok=True, mode=0o700)
    with (folder / "platform.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(line, ensure_ascii=False) + "\n")


def keep_proof(asked):
    """What the thread looked like after a message went out, for the person."""
    folder = HOME / "out" / "sent"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{int(asked['id'])}.png").write_bytes(base64.b64decode(asked["picture"]))
    return {}


def files_of(asked):
    """The files of a request, as they are now: only from what was made for an application, or their own documents."""
    found = []
    for name in asked["names"]:
        path = (HOME / str(name)).resolve()
        if not any(path.is_relative_to(HOME / folder) for folder in ("out", "profile")) or not path.is_file():
            raise UsageError(f"there is no file {name}")
        found.append({"name": path.name, "content": base64.b64encode(path.read_bytes()).decode()})
    return {"files": found}


def reach(asked):
    """The profile and address of the contact a request goes to, for a card that doesn't name them; an error for someone who may not be written to."""
    with open_db(HOME) as conn:
        act.require_allowed(conn, asked["kind"], asked["target"], asked.get("to"))
        contact = profiles.contact_for(conn, str(asked["target"]))
    return {"url": contact["profile_url"] if contact else None, "email": contact["email"] if contact and "email" in contact.keys() else None}


def touched(asked):
    """A message of theirs went out: when they last spoke with this contact."""
    with open_db(HOME) as conn:
        contact = profiles.contact_for(conn, str(asked["target"]))
        if contact:
            conn.execute("UPDATE contacts SET last_contact = ?, updated_at = ? WHERE id = ?", (iso(utc_now()), iso(utc_now()), contact["id"]))
            act.log_event(conn, "contact_touch", target=f"contact:{contact['id']}", summary=contact["name"])
    return {}


# ---------------------------------------------------------------- a job the person found themselves

def add(asked):
    """Read a job from its link, or from the pasted text of a page that won't open. It takes a while, so it goes on by itself
    and the app asks how far it is (`look`): read, then rate, then judge, then done."""
    url = add_link.job_link(str(asked.get("url") or "")[:3000])
    if not url:
        raise UsageError("I need the whole link, the part that starts with https://")
    if asked.get("look"):
        return ADDING.get(url) or {"step": "done"}
    if ADDING.get(url, {}).get("step") in (None, "done"):
        ADDING[url] = {"step": "read"}
        threading.Thread(target=add_job, args=(url, str(asked.get("text") or "").strip()[:40_000]), daemon=True).start()
    return ADDING[url]


def add_job(url, text):
    now = utc_now()
    try:
        page = None
        if text:
            said = words.read_posting(text)
            page = {"title": said["title"], "company": said.get("company"), "location": said.get("location"), "description": text, "exp_text": said.get("years") or wsparse.years_asked(text),
                    "comp_text": said.get("pay"), **wsparse.parse_pay(said.get("pay"))}
        found = add_link.add_link(HOME, url, now, page, source="you")
    except add_link.Unreadable as error:
        ADDING[url] = {"step": None, "error": why_unread(str(error)), "paste": True}
        return
    except UsageError as error:
        ADDING[url] = {"step": None, "error": f"{str(error)[:1].upper()}{str(error)[1:]}."}
        return
    except Exception:  # noqa: BLE001 - the person waits for an answer, whatever went wrong
        traceback.print_exc()
        ADDING[url] = {"step": None, "error": "Something went wrong on my side while I read it.", "paste": True}
        return
    if not found["created"]:
        ADDING[url] = {"step": "done", "id": found["id"], "known": True}
        return
    workspace.mark_job(HOME, found["id"], "save")  # they brought it: it waits among the saved ones, and is never cleared away
    ADDING[url] = {"step": "rate", "id": found["id"]}
    try:
        vetting.enrich_job(HOME, found["id"], now, follow=True)
        ADDING[url] = {"step": "judge", "id": found["id"]}
        subprocess.run([sys.executable, str(Path(__file__).resolve().parent.parent / "scripts" / "judge.py"), str(HOME), "--job", str(found["id"])], capture_output=True, timeout=240, check=False)
    except Exception:  # noqa: BLE001 - the job is there; what is left is done in the usual rounds
        traceback.print_exc()
    ADDING[url] = {"step": "done", "id": found["id"]}


def why_unread(problem):
    said = problem.lower()
    if re.search(r"log ?in|sign ?in|authwall", said):
        return "That page asks for a sign-in before it shows the job."
    if "timed out" in said:
        return "That page took too long to answer."
    return "I couldn't find a job on that page. It may block readers like me."


# ---------------------------------------------------------------- setting up

def upload(asked):
    """Keep a file the person sends, and read it when it is a CV."""
    name = re.sub(r"[^\w. -]", "", Path(str(asked["name"])).name).strip(". ")[-80:] or "cv.txt"
    content = base64.b64decode(asked["content"])
    if len(content) > LARGEST_FILE:
        raise words.NoWords("That file is too big. 12 MB is the most I can carry.")
    folder = HOME / "profile" / "sources"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    if path.exists() and path.read_bytes() != content:
        path = folder / f"{path.stem}-{time.strftime('%Y%m%d-%H%M%S')}{path.suffix}"
    path.write_bytes(content)
    read = words.read_cv(words.text_of(path))
    stem = "main" if asked.get("first") else re.sub(r"[^a-z0-9]+", "-", path.stem.lower()).strip("-") or "cv"
    target = HOME / "profile" / "resume" / f"{stem}.json"
    target.parent.mkdir(exist_ok=True)
    if target.exists():
        shutil.copyfile(target, target.with_name(f".{stem}.{int(time.time())}.json"))
    workspace.write_content(target, read["resume"])
    workspace.describe_doc(HOME, stem, name="My resume" if asked.get("first") else workspace.pretty(path.stem), template="modern")
    master = HOME / "profile" / "master_cv.md"
    if not master.exists():
        master.write_text(words.master_cv(read["resume"], path.name))
    return {"doc": f"cv-{stem}", **{key: read[key] for key in ("years", "roles", "city", "unsure")}, "basics": read["resume"]["basics"], "work": read["resume"].get("work", [])[:3]}


def begin(asked):
    """The first questions are answered: settings saved, the checklist filled in, the bot told to start."""
    answers = asked["answers"]
    years = int(answers.get("years") or 0)
    settings = {key: answers[key] for key in ("want", "roles", "places", "remote", "pay", "pay_remote", "notice", "expected_pay", "current_pay", "authorised") if answers.get(key) not in (None, "", [])}
    workspace.put_settings(HOME, {**settings, "min_years": max(0, years - 5), "max_years": years + 3, "countries": ["India"]})
    profile = HOME / "profile" / "profile.md"
    if not profile.exists():
        profile.write_text(f"# {answers.get('name', '')}\n\n- Lives in: {answers.get('home', 'not said')}\n- Years of experience: {years}\n- What they said they want: {answers.get('want') or 'not said'}\n")
    checklist = HOME / "profile" / "onboarding.md"
    if not checklist.exists():
        text = (HOME / ".pi" / "skills" / "onboarding" / "templates" / "onboarding.md").read_text()
        today = iso(utc_now())[:10]
        for number, given in ((1, "main"), (4, settings.get("roles")), (7, settings.get("places")), (13, "main")):
            if given:
                text = re.sub(rf"^({number}\. .*?): todo.*$", rf"\1: done {today} (in the app)", text, flags=re.MULTILINE)
        checklist.write_text(re.sub(r"^Started:.*$", f"Started: {today}", text, flags=re.MULTILINE))
    routines = Path.home() / "jobhuntai" / "bot" / "routines.sh"
    if routines.exists():  # the bot's daily rounds start once there is something to look for
        done = subprocess.run(["sh", str(routines), BOT], capture_output=True, text=True, timeout=180, check=False)
        if done.returncode:
            print(f"routines: {done.stderr[-500:]}", flush=True)
    return wake({"id": "first-day", "note": FIRST_DAY.format(account=me())})


def cv_text():
    path = HOME / "profile" / "master_cv.md"
    return path.read_text(encoding="utf-8")[:6000] if path.exists() else ""


FIRST_DAY = ("The person just finished the first questions in the app. Their CV is in profile/resume/main.json and profile/master_cv.md, what they want is in "
             "profile/preferences.toml and profile/profile.md. 1. Say hello in the app, by name, in two or three short sentences (send to the address terminal:@{account}): what you understood they want, and that you "
             "are starting now. If their Gmail is connected, sign their browser in to LinkedIn, Naukri, Indeed and Glassdoor yourself (signin skill), and say which worked. 2. Load the sources skill and set up sources for their roles and places. 3. Run jh scan, then vet and judge until at least three jobs are "
             "ready (discover skill). 4. Tell them in one short message what you found. Ask no question they already answered, and at most one question a day.")


def wake(asked):
    """A word from the app to the bot, in its own channel: a bot that is busy hears it while it works, one that is down when it is
    back. It is written as from "kabootar", so the conversation does not show it as the person's words (workspace.talk)."""
    if str(asked["id"]).startswith("yes-"):
        LIVE.go()  # they said yes after a Stop: this must not be ended by it
    write_line(APP, str(asked["note"])[:6000], str(asked["id"]), asked.get("chat"))
    return {}


def ask_bot(asked):
    """A button that gives the bot one piece of work (asks.py); pressed twice in an hour it is still one."""
    what, number = str(asked["what"]), int(asked["id"])
    return wake({"id": f"{what}-{number}-{int(time.time() // 3600)}", "note": asks.note(HOME, what, number, " ".join(str(asked.get("said") or "").split())[:300])})


def change_offer(asked):
    """What the person corrects in the figures of an offer, or of what they earn now."""
    until = str(asked.get("until") or "")
    with open_db(HOME) as conn:
        if asked["id"] == "present":
            offers.change_present(HOME, asked["changes"], "person")
        else:
            offers.change(conn, int(asked["id"]), asked["changes"], "person", cmd_app.moment(until) if until else None)
        return offers.overview(conn, HOME)


def last_week(asked):
    found = week.week(HOME)
    for source in found["sources"]:
        source["name"] = workspace.SOURCE_NAMES.get(source["source"], workspace.cap(source["source"]))
    return found


def all_offers(asked):
    with open_db(HOME) as conn:
        return offers.overview(conn, HOME)


def telegram(asked):
    """Give the bot its Telegram channel: through Kabootar, with a token that works only there."""
    secrets = Path(os.environ.get("POTS_HOME") or Path.home() / ".pots") / "secrets"
    secrets.mkdir(exist_ok=True, mode=0o700)
    path = secrets / "telegram-kabootar.env"
    path.touch(0o600)
    path.write_text(f"TELEGRAM_BOT_TOKEN={asked['token']}\n")
    file = BOT_DIR / "bot.json"
    bot = json.loads(file.read_text())
    channel = {"id": "telegram", "type": "telegram", "secrets": str(path), "wakeFrom": [f"telegram:@{int(asked['chat'])}"]}
    bot["channels"] = [*(item for item in bot["channels"] if item["id"] != "telegram"), channel]
    write_bot(file, bot)
    return {}


def telegram_off(asked):
    """Without the channel the bot writes on its own in the app only."""
    file = BOT_DIR / "bot.json"
    bot = json.loads(file.read_text())
    write_bot(file, {**bot, "channels": [item for item in bot["channels"] if item["id"] != "telegram"]})
    return {}


def write_bot(file, bot):
    draft = file.with_name(".bot.json.new")
    draft.write_text(json.dumps(bot, indent=2))
    draft.replace(file)


# ---------------------------------------------------------------- the server

def locked(work):
    def one_at_a_time(asked):
        with PRINTING:
            return work(asked)
    return one_at_a_time


ROUTES = {
    "go": lambda asked: LIVE.go() or {}, "add": add, "stop": stop, "models": which_models,
    "data": data, "chat": chat, "say": say, "status": lambda asked: bot_status(), "upload": upload, "begin": begin, "wake": wake, "telegram": telegram,
    "attach": attach, "history": history,
    "resumes": lambda asked: workspace.resumes(HOME), "doc/open": lambda asked: {"id": str(asked["id"]), "kind": "resume", **workspace.read_doc(HOME, str(asked["id"]))},
    "proof/keep": keep_proof, "files": files_of, "reach": reach, "touched": touched, "interviews": lambda asked: {"coming": workspace.coming_interviews(HOME, float(asked["hours"]))}, "telegram/off": telegram_off,
    "chatfile": lambda asked: workspace.chat_file(BOT_DIR, asked["line"], asked["number"]),
    "found": lambda asked: {"said": workspace.find_said(BOT_DIR, asked["words"])},
    "ask": lambda asked: {"text": words.ask(asked)}, "title": lambda asked: {"title": words.title(str(asked["text"])[:2000])},
    "roles": lambda asked: {"roles": words.suggest_roles(str(asked.get("want") or "")[:1000], str(asked.get("now") or "")[:400], cv_text())},
    "spent": lambda asked: models.add_cost(HOME, float(asked["usd"])) or {}, "inside": lambda asked: workspace.insiders(HOME, int(asked["job"])), "application": lambda asked: workspace.application(HOME, int(asked["id"])), "app": change_application,
    "person": lambda asked: workspace.person(HOME, int(asked["id"])), "contact": lambda asked: workspace.change_contact(HOME, int(asked["id"]), asked),
    "company": lambda asked: company.company(HOME, int(asked["id"])), "company/change": lambda asked: company.change(HOME, int(asked["id"]), asked["act"]), "askbot": ask_bot,
    "week": last_week, "offers": all_offers, "offer/change": change_offer,
    "round": lambda asked: interview.interview(HOME, int(asked["id"])),
    "network": lambda asked: workspace.network(HOME), "more": lambda asked: workspace.more(HOME, int(asked["id"])), "rest": lambda asked: workspace.rest(HOME, asked["pile"], asked.get("after")), "find": lambda asked: workspace.find(HOME, asked["words"], asked.get("filter")),
    "filter": lambda asked: workspace.filtered(HOME, asked["filter"], asked.get("skip") or {}),
    "job": lambda asked: workspace.mark_job(HOME, int(asked["id"]), asked["act"], str(asked.get("why") or "")[:200]),
    "settings": lambda asked: workspace.put_settings(HOME, asked["changes"]),
    "doc/save": lambda asked: workspace.save_doc(HOME, asked["id"], asked["data"], str(asked.get("why") or "You typed"), asked.get("rev")),
    "doc/undo": lambda asked: workspace.undo_doc(HOME, asked["id"]),
    "doc/copy": lambda asked: workspace.copy_doc(HOME, asked["id"], str(asked["name"])),
    "doc/heir": lambda asked: workspace.heir_look(HOME, int(asked["was"]), int(asked["id"])),
    "doc/look": lambda asked: workspace.set_look(HOME, asked["id"], asked["template"]),
    "doc/swap": lambda asked: workspace.swap_doc(HOME, asked["id"], asked["for"]),
    "doc/page": lambda asked: paper.page(HOME, asked["id"], asked.get("data")),
    "doc/show": locked(lambda asked: workspace.show_doc(HOME, asked["id"])),
    "doc/word": lambda asked: workspace.word_doc(HOME, asked["id"]),
    "doc/finish": locked(lambda asked: workspace.finish_application(HOME, int(asked["id"]), asked.get("seen"))),
}


def look_picture(template):
    from jh import resume
    path = resume.find_template(HOME, template) / "preview.png" if re.fullmatch(r"[\w-]+", template) else None
    if not path or not path.is_file():
        raise workspace.NotFound("no picture")
    return path.read_bytes()


class Answer(local.Answer):
    def routes(self):
        return ROUTES

    def do_GET(self):
        folder, _, name = self.path.strip("/").partition("/")
        if folder == "live":
            return self.stream(LIVE.events(), folder)
        self.work({"made": workspace.made, "font": paper.font, "look": look_picture, "sent": lambda name: workspace.sent_file(HOME, name), "resume": lambda name: workspace.resume_picture(HOME, name), "proof": lambda name: workspace.proof(HOME, name), "kept": lambda name: workspace.kept(BOT_DIR, unquote(name))}.get(folder), name)

    def why(self, error):
        if isinstance(error, workspace.Stale):
            return 409, "This changed somewhere else a moment ago. I've loaded the newest version."
        return (400, str(error)) if isinstance(error, words.NoWords) else super().why(error)


def watch_chat():
    """Tell the app when the bot says something, in the app or in Telegram, so the phone can ring."""
    newest = None
    while True:
        try:
            lines = workspace.ask_log(BOT_DIR, f"SELECT id, channel, place, text, from_me FROM gw_events WHERE {workspace.IN_CHAT} AND id > ? ORDER BY id", newest or 0)
            if newest is not None:
                last = {workspace.chat_of(line["channel"], line["place"]): line["text"] for line in lines if line["from_me"]}
                for chat, text in last.items():
                    remote.call("said", text=text[:600], chat=chat)
            newest = lines[-1]["id"] if lines else newest or 0
        except (sqlite3.Error, remote.GateError) as error:
            print(f"ringing: {error}", flush=True)
        time.sleep(3)


def keep_ready():
    """Put the lists of jobs together before anyone asks: with 17,000 jobs, on a busy server, whoever opens the app would wait ten seconds."""
    while True:
        try:
            workspace.jobs(HOME, [])
        except Exception as error:  # noqa: BLE001 - tried again in a minute
            print(f"jobs made ready: {error!r}", flush=True)
        time.sleep(60)


def main():
    global LIVE
    os.umask(0o077)
    LIVE = Live(BOT_DIR)
    threading.Thread(target=tend_models, daemon=True).start()
    threading.Thread(target=watch_chat, daemon=True).start()
    threading.Thread(target=keep_ready, daemon=True).start()
    print(f"desk of {Path.home().name}: {HOME}", flush=True)
    local.Server(os.environ["KABOOTAR_DESK"], Answer, (os.environ.get("KABOOTAR_USER", "kabootar"), Path.home().name)).serve_forever()


if __name__ == "__main__":
    main()
