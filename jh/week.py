"""The last seven days in numbers, from the records alone: what came back, where jobs came from, and the review's own proposals. What
went out and what waits is in the applications (jh/applications.py) and the requests (jh/act.py)."""

import re
from datetime import timedelta

from jh import applications, prefs
from jh.shared import open_db, require_workspace
from jh.timeutil import iso, utc_now

DAYS = 7
MOST_PROPOSALS = 2


def week(home, now=None):
    now = now or utc_now()
    since = iso(now - timedelta(days=DAYS))
    settings = prefs.load(home)["search"]
    with open_db(home) as conn:
        return {"since": since, "until": iso(now), "back": came_back(conn, since), "replies": replies(conn, since), "answered_by": answered_by(conn),
                **found(conn, since, settings["fit_bar"]), "proposals": proposals(home, now)}


def came_back(conn, since):
    """Each news from a company in these days, newest first; what the person or the bot did is not news."""
    rows = conn.execute("""SELECT e.*, a.id AS app, j.title, c.name AS company FROM events e JOIN applications a ON a.id = CAST(substr(e.target, 5) AS INTEGER) JOIN jobs j ON j.id = a.job_id
                           LEFT JOIN companies c ON c.id = j.company_id WHERE e.target >= 'app:' AND e.target < 'app;' AND e.state = 'logged' AND e.created_at >= ?""", (since,)).fetchall()
    news = [{**applications.told(row), "app": row["app"], "title": row["title"], "company": row["company"]} for row in rows]
    kept = [item for item in news if item["at"] >= since and not item["talk"] and (applications.is_answer(item) or item["stage"] == "seen") and item["stage"] != "accepted"]
    return [{key: item[key] for key in ("app", "title", "company", "at", "stage", "kind", "from", "when", "talk")} for item in sorted(kept, key=lambda item: item["at"], reverse=True)]


def replies(conn, since):
    """Answers from people in these days."""
    rows = conn.execute("""SELECT e.*, p.id AS person, p.name FROM events e JOIN contacts p ON p.id = CAST(substr(e.target, 9) AS INTEGER)
                           WHERE e.target >= 'contact:' AND e.target < 'contact;' AND e.direction = 'in' AND e.kind = 'reply' AND e.state = 'logged' AND e.created_at >= ?""", (since,)).fetchall()
    return [{"contact": row["person"], "name": row["name"], "at": applications.told(row)["at"]} for row in rows]


def answered_by(conn):
    """{contact id: the last day they wrote back}, to see which kind of message gets answers."""
    rows = conn.execute("SELECT target, MAX(created_at) AS at FROM events WHERE target >= 'contact:' AND target < 'contact;' AND direction = 'in' AND kind = 'reply' AND state = 'logged' GROUP BY target")
    return {row["target"].partition(":")[2]: row["at"] for row in rows}


def found(conn, since, bar):
    """The jobs first seen in these days, by the site that had them first, and how many are worth reading. One the person applied to
    themselves was not found by a search."""
    rows = conn.execute("""SELECT CASE WHEN instr(sources, ',') THEN substr(sources, 1, instr(sources, ',') - 1) ELSE sources END AS source, COUNT(*) AS found,
                           COALESCE(SUM(fit >= ? AND freshness NOT IN ('likely_closed', 'closed')), 0) AS fits FROM jobs WHERE first_seen >= ? AND sources IS NOT ? GROUP BY 1 ORDER BY fits DESC, found DESC""", (bar, since, applications.ELSEWHERE)).fetchall()
    return {"found": sum(row["found"] for row in rows), "fits": sum(row["fits"] for row in rows), "sources": [dict(row) for row in rows if row["source"]]}


def proposals(home, now):
    """What the newest review (weekly-review skill) asks the person: numbered lines under "Proposed changes", "QUESTION? Why: NUMBERS"."""
    newest = max((home / "out" / "weekly").glob("review-*.md"), default=None)
    day = newest and re.search(r"(\d{4}-\d\d-\d\d)", newest.name)
    if not day or day[1] < iso(now - timedelta(days=DAYS + 1))[:10]:
        return []
    part = re.search(r"^## [\d. ]*Proposed changes[^\n]*\n(.*?)(?=^## |\Z)", newest.read_text(encoding="utf-8"), re.MULTILINE | re.DOTALL)
    lines = re.findall(r"^\d+\. +(.+?\?)(?: +Why: *(.+))?$", part[1] if part else "", re.MULTILINE)
    return [{"id": f"{day[1]}-{number}", "ask": ask, "why": why} for number, (ask, why) in enumerate(lines[:MOST_PROPOSALS], 1) if "{{" not in ask]


def register(commands, common):
    commands.add_parser("week", parents=[common], help="the last seven days in numbers").set_defaults(handler=lambda args: week(require_workspace(args)))
