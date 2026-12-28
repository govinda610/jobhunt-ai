"""One round of an interview, to read on the way there: when and who, the brief the bot wrote, what others were asked, and how the
earlier rounds went. The files are jh's rounds (jh/rounds.py)."""

import re

from jh import applications, prefs, rounds
from jh import jobs_store as store
from jh.shared import open_db
from kabootar import company, workspace

# the parts of a brief in the order they help on the way there; a part with another name comes last, under its own
PARTS = (("round", r"the round"), ("asked", r"questions? \(reported|likely questions|reported"), ("stories", r"stor(y|ies)"), ("points", r"things to say"), ("ask", r"questions? to ask"),
         ("company", r"what the company|about the company"), ("needs", r"what the role|our evidence"), ("check", r"checklist"))


def interview(home, app_id):
    with open_db(home) as conn:
        app = store.get_row(conn, "applications", app_id, "application")
        job = store.get_row(conn, "jobs", app["job_id"], "job")
        firm = conn.execute("SELECT * FROM companies WHERE id = ?", (job["company_id"],)).fetchone()
        history = applications.history(conn, app_id)
        people = workspace.People(conn, prefs.load(home)["search"]).at(job["company_id"])
    this = rounds.current(home, app, history)
    path = this["brief"] and home / this["brief"]
    text = path.read_text(encoding="utf-8") if path else ""
    card = company.card(home, firm, prefs.load(home)["search"]) if firm else None
    invited = next((item for item in history if item["stage"] in rounds.TALKS and item["when"] and item["when"] == app["interview_at"]), None)
    return {"id": app_id, "round": this["number"], "parts": parts(text), "made": path and int(path.stat().st_mtime * 1000), "reported": (card or {}).get("interviews", []),
            "note": invited and invited["note"], "mail": invited and invited["mail"], "people": people, "earlier": earlier(home, history)}


def parts(text):
    """[{part, title, lines, rows}]: every heading of the brief with its lines, and a table as rows of cells."""
    found = []
    for heading, body in re.findall(r"^##+ +(.+?)\s*\n(.*?)(?=^##+ |\Z)", text, re.MULTILINE | re.DOTALL):
        title = re.sub(r"^\d+[.)]\s*", "", heading)
        part = next((name for name, words in PARTS if re.search(words, title, re.IGNORECASE)), "other")
        table = [line for line in body.splitlines() if line.lstrip().startswith("|")]
        rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in table if "{{" not in line and not re.fullmatch(r"[\s|:-]+", line)][1:]
        lines = [re.sub(r"^\[[ x]\]\s*", "", line) for line in company.items("\n".join(line for line in body.splitlines() if line not in table))]
        if lines or rows:
            found.append({"part": part, "title": title, "lines": lines, "rows": rows})
    order = [name for name, _ in PARTS]
    return sorted(found, key=lambda item: order.index(item["part"]) if item["part"] in order else len(order))


def earlier(home, history):
    """How the rounds before went, newest first, in the words that were written down."""
    told = [item for item in history if item["talk"]]
    return [{"round": item["talk"]["round"], "went": item["talk"]["went"], "at": item["at"], "said": words_of(home / item["talk"]["file"]) or item["note"]} for item in told]


def words_of(path):
    """What was asked and said, from a debrief file inside the workspace."""
    if not path.is_file():
        return None
    return "\n\n".join(body.strip() for body in re.findall(r"^## (?:What they asked|In their words)\s*\n(.*?)(?=^## |\Z)", path.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)) or None
