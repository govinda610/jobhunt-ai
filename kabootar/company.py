"""One company's page: what jh's database, the card the bot wrote (companies/NAME.md) and the pay file know about it. Every fact
keeps where it is from and its day."""

import json
import re
from datetime import datetime, timezone

from jh import cmd_jobs, prefs, ratings, vetting
from jh import jobs_store as store
from jh.shared import UsageError, open_db
from jh.timeutil import iso, utc_now
from kabootar import workspace

SECTIONS = (("does", r"what they do|about"), ("verdict", r"verdict"), ("reviews", r"review|culture|working there"), ("interviews", r"interview"), ("pay", r"pay\b"),
            ("news", r"news|layoff|funding"), ("flags", r"red flag"), ("sources", r"source"))
KNOWN_ELSEWHERE = re.compile(r"^(rating|source count):", re.IGNORECASE)  # shown from the database, or by its own heading
MOST_JOBS, MOST_PAY = 8, 24
ACTS = {"follow": {"tier": "target", "never": 0}, "unfollow": {"tier": "discovered"}, "never": {"never": 1}, "show": {"never": 0}}


def company(home, company_id):
    now, settings = utc_now(), prefs.load(home)["search"]
    with open_db(home) as conn:
        row = store.get_row(conn, "companies", company_id, "company")
        group = [member["id"] for member in store.group_of(conn, company_id)[1]]
        marks = ", ".join("?" for _ in group)
        rated = conn.execute("SELECT * FROM company_ratings WHERE company_id = ? AND NOT wrong ORDER BY reviews DESC", (company_id,)).fetchall()
        live = [workspace.with_gaps(job, now) for job in vetting.jobs_with_company(conn, f"j.company_id IN ({marks}) AND j.label IS NOT -1", group) if workspace.is_live(job)]
        people = workspace.People(conn, settings)
        fitting = [job for job in live if (job["fit"] or 0) >= settings["fit_bar"] and job["freshness"] != "likely_closed"]
        rows = workspace.once_each(sorted(fitting, key=workspace.place_in("passed")))
        jobs = [workspace.pile_row(conn, people, job, workspace.pile_of(job)) for job in rows[:MOST_JOBS]]
        stated = conn.execute("""SELECT id AS job, title, comp_text AS pay, location AS "where", first_seen AS at FROM jobs WHERE company_id = ? AND comp_text IS NOT NULL
                                 ORDER BY fit DESC, id DESC LIMIT 5""", (company_id,)).fetchall()
        applications = [found["id"] for found in conn.execute(f"SELECT a.id FROM applications a JOIN jobs j ON j.id = a.job_id WHERE j.company_id IN ({marks})", group)]
        read = conn.execute("SELECT last_ok, found, fits FROM searches WHERE name = ?", (f"company: {row['name']}",)).fetchone()
        known = people.at(company_id)
    return {
        "id": company_id, "name": row["name"], "followed": row["tier"] == "target", "never": bool(row["never"]), "type": row["employer_type"], "careers": row["careers_url"], "site": read and dict(read),
        "culture": row["culture"], "outlook": row["outlook"], "intel": row["intel_note"], "intelAt": row["intel_at"], "ratedAt": row["rated_at"],
        "ratings": [told(rating, settings) for rating in rated if rating["rating"] is not None], "about": next((rating["about"] for rating in rated if rating["about"]), None),
        "card": card(home, row, settings), "pay": pay_seen(home, row["name"], settings["roles"]), "stated": [dict(job) for job in stated],
        "people": known, "jobs": jobs, "more": max(0, len(rows) - MOST_JOBS), "applications": applications,
    }


def told(row, settings):
    """One site's rating, with what people in the person's roles and cities say there."""
    parts = json.loads(row["breakdown"] or "{}")
    near = [item for item in parts.get("role") or [] if any(ratings.same_kind_of_role(item[0], role) for role in settings["roles"])]
    near += [item for item in parts.get("location") or [] if any(ratings.same_city(item[0], city) for city in settings["locations"])]
    return {"source": row["source"], "rating": row["rating"], "reviews": row["reviews"], "url": row["url"], "at": row["fetched_at"], "near": near, "recent": parts.get("recent")}


# ---------------------------------------------------------------- the card

def card_file(home, row):
    path = (home / (row["card_path"] or f"companies/{re.sub(r'[^a-z0-9]+', '-', row['name'].lower()).strip('-')}.md")).resolve()
    return path if path.is_relative_to(home.resolve()) and path.suffix == ".md" and path.is_file() else None


def card(home, row, settings):
    """The card's parts as lists of lines, and its day; None when there is none. What people say in the person's roles and cities comes
    first and is marked."""
    path = card_file(home, row)
    if not path:
        return None
    text = path.read_text(encoding="utf-8")
    day = re.search(r"^Card date:\s*(\d{4}-\d\d-\d\d)", text, re.MULTILINE)
    parts = {}
    for heading, body in re.findall(r"^##+ +(.+?)\s*\n(.*?)(?=^##+ |\Z)", text, re.MULTILINE | re.DOTALL):
        name = next((name for name, words in SECTIONS if re.search(words, heading, re.IGNORECASE)), None)
        lines = [line for line in items(body) if not KNOWN_ELSEWHERE.match(line)]
        if name and lines:
            parts.setdefault(name, []).extend(lines)
    about_them = lambda line: near_them(line, settings)  # noqa: E731
    reviews = sorted(parts.pop("reviews", []), key=about_them, reverse=True)
    return {**parts, "reviews": [{"text": line, "near": about_them(line)} for line in reviews], "at": day[1] if day else iso_day(path)}


def items(body):
    """The bullets (or paragraphs) of a part of the card, one string each; a line that was never filled in is left out."""
    found = []
    for line in body.splitlines():
        words = re.sub(r"^\s*([-*]|\d+[.)])\s+", "", line).strip()
        if not words:
            found.append("")
        elif found and found[-1] and words == line.strip():  # it goes on from the line before
            found[-1] += f" {words}"
        else:
            found.append(words)
    return [line for line in found if line and "{{" not in line]


def near_them(line, settings):
    """Whether a line speaks of one of the person's roles or cities."""
    words, text = set(re.split(r"[^a-z0-9]+", line.lower())), line.lower()
    return any(ratings.title_words(role) and ratings.title_words(role) <= words for role in settings["roles"]) or any(re.search(rf"\b{re.escape(city.lower())}\b", text) for city in settings["locations"])


def iso_day(path):
    return iso(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc))[:10]


# ---------------------------------------------------------------- pay

def pay_seen(home, name, roles):
    """Pay noted for this company (pay/observations.jsonl), the low and the high end of one note together; the person's roles first,
    then the newest."""
    path = home / "pay" / "observations.jsonl"
    found = {}
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            seen = json.loads(line)
            if not store.same_company(seen["company"], name):
                continue
            key = tuple(seen.get(part) for part in ("date", "role_family", "city", "currency", "basis", "source"))
            figure = float(seen["figure"])
        except (ValueError, KeyError, TypeError, AttributeError):
            continue  # a line written wrongly says nothing
        row = found.setdefault(key, {"date": key[0] or "", "role": key[1] or "", "city": key[2], "currency": key[3], "basis": key[4], "source": key[5], "url": seen.get("url"), "low": figure, "high": figure,
                                     "near": any(ratings.same_kind_of_role(key[1] or "", role) for role in roles)})
        row["low"], row["high"] = min(row["low"], figure), max(row["high"], figure)
    newest = sorted(found.values(), key=lambda row: row["date"], reverse=True)
    return sorted(newest, key=lambda row: not row["near"])[:MOST_PAY]


# ---------------------------------------------------------------- what the person says about it

def change(home, company_id, act):
    """follow: its career site is read twice a day and its jobs count more. never: its jobs are left out everywhere, until show."""
    if act not in ACTS:
        raise UsageError("nothing to change")
    with open_db(home) as conn:
        name = store.get_row(conn, "companies", company_id, "company")["name"]
    cmd_jobs.change_company(home, name, dict(ACTS[act]))
    workspace.look_again()
    return {"name": name}
