"""What the app shows from one person's workspace: jobs, people, documents, settings. Read and written as that person."""

import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import tomllib
import zipfile
from collections import Counter
from datetime import timedelta
from pathlib import Path
from xml.sax.saxutils import escape

from jh import applications, cdp, cmd_app, cmd_network, cmd_people, ground, prefs, referral, remote, resume, rounds, score, templating, vetting, worth
from jh import jobs_store as jobs_store
from jh.shared import UsageError, open_db
from jh.timeutil import iso, utc_now

YEARS = re.compile(r"(\d+)\s*(?:\+|(?:-|–|to)\s*\d+)?\s*(?:\+\s*)?(?:years|yrs)", re.IGNORECASE)
PART = re.compile(r"(\w+) (\d+)/(\d+): (.*)")
MOST_ROWS, MOST_PEOPLE, MOST_TEXT, MOST_HITS = 500, 8, 12_000, 200
AT_HOME = re.compile(r"remote|work from home|anywhere", re.IGNORECASE)
PASSED_ON = re.compile(r"\b(likes?|loves?|supports?|celebrates?|reposted|commented on|finds?) this", re.IGNORECASE)
SOURCE_NAMES = {"linkedin_guest": "LinkedIn", "linkedin-posts": "LinkedIn posts", "mail": "Your mail", "naukri": "Naukri", "hirist": "Hirist", "iimjobs": "iimjobs", "remoteok": "Remote OK", "weworkremotely": "We Work Remotely",
                "workingnomads": "Working Nomads", "workatastartup": "Work at a Startup (YC)", "company-site": "Company career site", "linkedin-post": "LinkedIn post", "linkedin-saved": "Saved on LinkedIn", "you": "a link you gave me"}
DOC = re.compile(r"(cv|made)-([\w.-]{1,80})|(app|letter)-(\d{1,9})")
FOLDER = re.compile(r"\w[\w.-]{0,79}")  # of an application in out/
KEEP_VERSIONS = 30
APP = "kabootar"  # who the app is in the bot's own channel
SAME_EDIT = 20  # seconds: typing is one change, not one per pause
LETTER = """<!doctype html><html><head><meta charset="utf-8"><style>@page{{size:{page};margin:.8in .9in}}
body{{font:10.5pt/1.55 "Liberation Sans",Arial,sans-serif;color:#14181f}}h1{{font-size:18pt;margin:0;text-align:center}}
.c{{text-align:center;font-size:8.8pt;color:#333;border-bottom:1px solid #888;padding:4px 0 10px;margin-bottom:26px}}p{{margin:0 0 12pt;white-space:pre-line}}</style></head>
<body><h1>{name}</h1><div class="c">{contact}</div>{body}</body></html>"""


class NotFound(LookupError):
    pass


class Stale(Exception):
    """The document changed since the app read it."""


# ---------------------------------------------------------------- jobs

def asked_years(job):
    """The years the posting asks for, as its label says it (jh keeps one for every posting it read), and the fewest of them."""
    label = YEARS.search(job["exp_text"] or "")
    return (job["exp_text"], int(label[1])) if label else (None, None)


def town_of(where):
    """The city alone, by its present name: "Bangalore, Karnataka" is Bengaluru."""
    town = re.split(r"[,(]", where or "Place not stated")[0].strip().lower().replace("bangalore", "bengaluru").replace("gurgaon", "gurugram")
    return cap(town)


def towns_of(job):
    return list(dict.fromkeys(town_of(place) for place in (job["location"], *job.get("also", ()))))


def is_remote(job):
    return bool(job["remote"] or AT_HOME.search(job["location"] or ""))


def pile_of(job):
    """passed: through every check; found: still being checked; out: ruled out, with the reason (fit 0)."""
    return "passed" if not job["missing"] else "found" if (job["fit"] or 0) > 0 else "out"


def place_in(pile):
    """The order of a pile: the best first; of what was ruled out, the latest first."""
    return (lambda job: -job["id"]) if pile == "out" else (lambda job: (-(job["fit"] or 0), job["id"]))


KEPT, KEEPING = {}, threading.Lock()  # the piles as they were last made, and for which state of the jobs
KEPT_SECONDS = 600  # what the rounds change shows after this at the latest, as in jobs_stamp


def piles(home, now, without=()):
    """Every open job in its pile, in order; none of a company they never want to see. One row for the same title at one company in several cities, except where it passed.
    Made once for as long as nothing changed (`jobs_stamp`): with 15,000 jobs it takes a second."""
    without = frozenset(without)
    with KEEPING:  # one at a time: whoever comes second finds them made
        made_for = (home, jobs_stamp(home), touched(home))
        if KEPT.get("for") != made_for or time.monotonic() - KEPT["at"] > KEPT_SECONDS:
            KEPT.clear()
            jobs = [{key: value for key, value in job.items() if key != "reasons"} for job in vetting.jobs_with_gaps(home, now, brief=True)]
            KEPT.update({"for": made_for, "at": time.monotonic(), "jobs": sorted(jobs, key=place_in("passed")), "piles": {}})
        if without not in KEPT["piles"]:
            every = {"passed": [], "found": [], "out": []}
            for job in KEPT["jobs"]:
                if job["id"] not in without and not job["company_never"]:
                    every[pile_of(job)].append(job)
            every["out"].sort(key=place_in("out"))
            if len(KEPT["piles"]) > 1:
                KEPT["piles"].clear()
            KEPT["piles"][without] = {"passed": every["passed"], "found": once_each(every["found"]), "out": once_each(every["out"])}
        return KEPT["piles"][without]


def touched(home):
    """What the stamp tells late: the newest job, and how many are past "new" (the bot put them away or applied)."""
    with open_db(home) as conn:
        return tuple(conn.execute("SELECT (SELECT MAX(id) FROM jobs), (SELECT COUNT(*) FROM jobs WHERE status < 'new' OR status > 'new')").fetchone())


def look_again():
    """A job changed in a way the stamp doesn't tell at once: the piles are made anew."""
    KEPT.clear()


def fits(job, wanted, search, now):
    """Whether a job is left by the app's filters (jobs.js, `matches`, does the same with the rows it has). A job that doesn't state
    its pay, years or rating stays, unless only those that do were asked for."""
    unstated = not wanted.get("statedOnly")
    enough = lambda least, value: not least or (unstated if value is None else value >= least)  # noqa: E731
    years = asked_years(job)[1] if wanted.get("years") else None
    return bool(enough(wanted.get("pay"), score.pay_in_floor_currency(job, search)) and enough(wanted.get("rating"), job["company_rating"])
                and (not wanted.get("years") or (unstated if years is None else years <= wanted["years"]))
                and (not wanted.get("remote") or is_remote(job)) and (not wanted.get("place") or wanted["place"] in towns_of(job))
                and (not wanted.get("company") or job["company"] == wanted["company"]) and (not wanted.get("source") or wanted["source"] in sources_of(job))
                and (not wanted.get("posted") or (job["posted_at"] or "") >= iso(now - timedelta(days=wanted["posted"]))))


RESCORE_SECONDS, RESCORING = 2, threading.Lock()


def rescore(home, now):
    if RESCORING.acquire(blocking=False):
        try:
            if vetting.rescore_if_changed(home, now):
                look_again()
        finally:
            RESCORING.release()


def filtered(home, wanted, skip):
    """What the filters leave of the jobs the list doesn't carry (`jobs`), after the first `skip` of each pile: the next rows, and
    how many are left after these."""
    now, search = utc_now(), prefs.scoring(prefs.load(home))
    with open_db(home) as conn:
        kept, people, rows, left = own_jobs(conn), People(conn, search), [], {}
        for pile, every in piles(home, now, kept).items():
            beyond = [job for job in every[0 if pile == "out" else MOST_ROWS:] if fits(job, wanted, search, now)][int(skip.get(pile) or 0):]
            rows += [pile_row(conn, people, job, pile) for job in beyond[:MOST_HITS]]
            left[pile] = max(0, len(beyond) - MOST_HITS)
    return {"jobs": rows, "left": left}


def own_jobs(conn):
    """The jobs the person did something with: they are listed whatever pile they are in."""
    return {row["id"] for row in conn.execute("SELECT id FROM jobs WHERE status IN ('shortlisted', 'applying') OR label IS NOT NULL")}


def pile_row(conn, people, job, pile):
    return {**job_row(conn, people, job, pile == "passed"), **({} if pile == "passed" else {"foundAt": job["first_seen"], "also": job["also"], "out": pile == "out"})}


def jobs(home, wanted):
    """What the app lists, a short row each (`more` has the rest): the best that passed every check, the best of what is still being
    checked, and the ones it needs by id (behind a request, saved, turned down). `unlisted`: how many each pile has beyond these;
    `rest` brings them."""
    now = utc_now()
    rescoring = threading.Thread(target=rescore, args=(home, now), daemon=True)
    rescoring.start()
    rescoring.join(RESCORE_SECONDS)  # after a change of settings every job is scored anew: many jobs take a minute, and the app needn't wait
    with open_db(home) as conn:
        ids = ", ".join(str(int(job_id)) for job_id in sorted({*wanted, *own_jobs(conn)}))
        others = [with_gaps(job, now) for job in vetting.jobs_with_company(conn, f"j.id IN ({ids})", brief=True)]
        others = [job for job in others if not job["company_never"] or job["id"] in wanted]
        every, people = piles(home, now, {job["id"] for job in others}), People(conn, prefs.scoring(prefs.load(home)))
        choices = {name: tops(every, of) for name, of in (("place", towns_of), ("company", lambda job: [job["company"]]), ("source", sources_of))}
        rows = [row for pile in ("passed", "found") for row in (pile_row(conn, people, job, pile) for job in every[pile][:MOST_ROWS])]
        rows += [{**job_row(conn, people, job, is_live(job) and not job["missing"]), **still_found(job)} for job in others]
    return {"jobs": rows, "choices": choices, "unlisted": {"passed": max(0, len(every["passed"]) - MOST_ROWS), "found": max(0, len(every["found"]) - MOST_ROWS), "out": len(every["out"])}}


def tops(every, of):
    """What the filters offer to choose from, the most frequent first."""
    seen = Counter(value for rows in every.values() for job in rows for value in of(job) if value)
    return [value for value, _ in seen.most_common(80)]


def rest(home, pile, after=None):
    """The next rows of a pile, after the job the app has last in it."""
    if pile not in ("passed", "found", "out"):
        raise NotFound("no such pile")
    with open_db(home) as conn:
        rows, place = piles(home, utc_now(), own_jobs(conn))[pile], place_in(pile)
        people = People(conn, prefs.scoring(prefs.load(home)))
        if after:
            last = place(jobs_store.get_row(conn, "jobs", int(after), "job"))
            rows = [job for job in rows if place(job) > last]
        return {"jobs": [pile_row(conn, people, job, pile) for job in rows[:MOST_ROWS]], "left": max(0, len(rows) - MOST_ROWS)}


def is_live(job):
    return job["status"] in vetting.LIVE_STATUSES and job["freshness"] != "closed"


def with_gaps(job, now):
    return {**job, "missing": vetting.missing(job, now)}


def more(home, job_id):
    """Everything the list leaves out about one job, and its row, for a job that is not in the list."""
    now = utc_now()
    with open_db(home) as conn:
        if not exists(conn, job_id):
            raise NotFound("no such job")
        job, people = with_gaps(vetting.job_with_company(conn, job_id), now), People(conn, prefs.scoring(prefs.load(home)))
        return {**job_row(conn, people, job, is_live(job) and not job["missing"]), **still_found(job), **job_rest(conn, people, job)}


def still_found(job):
    """What marks a job as found and not checked to the end, or ruled out: it is still open, and something is missing."""
    return {"foundAt": job["first_seen"], "also": [], "out": pile_of(job) == "out"} if is_live(job) and job["missing"] else {}


def find(home, words, wanted=None):
    """Search everything found, not only what the list carries: jobs with all of these words in the title, company, place or
    posting, best first, and people by name, title or company."""
    words = [word.replace("%", "").replace("_", "") for word in str(words).split()[:6]]
    if not any(words):
        return {"jobs": [], "people": []}
    likes = [f"%{word}%" for word in words]
    every = lambda text: " AND ".join(f"{text} LIKE ?" for _ in words)  # noqa: E731
    with open_db(home) as conn:
        hits = {row["id"] for row in conn.execute("SELECT j.id FROM jobs j LEFT JOIN companies c ON c.id = j.company_id WHERE "
                                                  + every("(j.title || ' ' || COALESCE(c.name, '') || ' ' || COALESCE(j.location, '') || ' ' || COALESCE(j.description, ''))"), likes)}
        # the same rows the list shows: a job open in several cities stays one, whichever of them has the words
        found = [job for rows in piles(home, utc_now()).values() for job in rows if hits & {job["id"], *job.get("same", ())}] if hits else []
        search = prefs.scoring(prefs.load(home))
        found = [job for job in found if fits(job, wanted or {}, search, utc_now())]
        people = People(conn, search)
        rows = [pile_row(conn, people, job, pile_of(job)) for job in sorted(found, key=lambda job: -(job["fit"] or 0))[:MOST_HITS]]
        known = conn.execute(f"{cmd_people.CONTACT_SELECT} WHERE " + every("(c.name || ' ' || COALESCE(c.title, '') || ' ' || COALESCE(co.name, ''))") + " ORDER BY c.connected = 'yes' DESC, c.name LIMIT 12", likes).fetchall()
        return {"jobs": rows, "people": [person_row(row) for row in known]}


def once_each(rows):
    """The same title at the same company in several cities is one row: the best one, with the other places in `also` and the other
    ids in `same`."""
    kept = {}
    for job in rows:
        first = kept.setdefault((job["company_id"] or job["id"], " ".join(job["title"].lower().split())), {**job, "also": [], "same": []})
        if first["id"] != job["id"]:
            first["same"].append(job["id"])
        if first["id"] != job["id"] and job["location"] and job["location"] not in (first["location"], *first["also"]):
            first["also"].append(job["location"])
    return [*kept.values()]


class People:
    """Who the person could ask at each company, its whole group included, from two reads of the database for all jobs. `search`:
    their search settings, for the currency they think in."""

    def __init__(self, conn, search):
        self.search = search
        self.applications = {row["job_id"]: row for row in conn.execute("SELECT job_id, stage, updated_at FROM applications")}
        parents = {row["id"]: row["parent_id"] for row in conn.execute("SELECT id, parent_id FROM companies")}
        self.root = lambda company: jobs_store.root_of(parents, company)
        self.groups = {}
        for row in conn.execute(f"{cmd_people.CONTACT_SELECT} WHERE c.company_id IS NOT NULL AND c.do_not_contact = 0"):
            self.groups.setdefault(self.root(row["company_id"]), []).append(row)

    def at(self, company_id):
        rows = self.groups.get(self.root(company_id), []) if company_id is not None else []
        return [person_row(row) for row in sorted(rows, key=lambda row: (row["connected"] != "yes", *referral.usefulness(row, company_id)))[:MOST_PEOPLE]]


def person_row(row):
    return {"id": row["id"], "name": row["name"], "title": row["title"] or "", "kind": row["kind"] or "", "company": row["company"], "companyId": row["company_id"],
            "connected": row["connected"], "asOf": row["connected_as_of"], "url": row["profile_url"], "never": bool(row["do_not_contact"])}


def person(home, contact_id):
    """One person: who they are, what jh knows happened with them, the jobs at their company, the notes about them."""
    with open_db(home) as conn:
        row = cmd_people.get_contact(conn, contact_id)
        events = conn.execute("SELECT * FROM events WHERE target = ? AND state = 'logged' AND direction = 'in' ORDER BY id DESC LIMIT 60", (f"contact:{contact_id}",)).fetchall()
        jobs = jobs_at(conn, row["company_id"]) if row["company_id"] else []
    notes = notes_about(home, row)
    return {**person_row(row), "email": row["email"], "never": bool(row["do_not_contact"]), "lastContact": row["last_contact"], "titleAsOf": row["as_of"], "canRefer": row["can_refer"], "reference": bool(row["reference"]),
            "nextStep": row["next_step"], "nextAt": row["next_at"], "history": [applications.told(event) for event in events], "jobs": jobs, "notes": notes, "rev": version(notes)}


def jobs_at(conn, company_id):
    """The jobs at this company, its group included, where they could put in a word: those applied to, then the best open ones."""
    ids = [row["id"] for row in jobs_store.group_of(conn, company_id)[1]]
    rows = conn.execute(f"""SELECT j.id, j.title, j.location AS "where", j.fit, a.stage FROM jobs j LEFT JOIN applications a ON a.job_id = j.id WHERE j.company_id IN ({', '.join('?' for _ in ids)}) AND j.label IS NOT -1
                            AND (a.stage NOT IN ('accepted', 'rejected', 'withdrawn', 'ghosted') OR (a.id IS NULL AND j.fit > 0 AND j.freshness NOT IN ('closed', 'likely_closed') AND j.status IN ('new', 'shortlisted', 'applying')))
                            ORDER BY a.id IS NULL, j.fit DESC LIMIT 6""", ids).fetchall()
    return [dict(row) for row in rows]


def notes_path(home, row):
    """The file with the notes about a person, inside the workspace; one is named for them when there is none."""
    path = (home / (row["notes_path"] or f"people/{re.sub(r'[^a-z0-9]+', '-', row['name'].lower()).strip('-') or 'person'}-{row['id']}.md")).resolve()
    if not path.is_relative_to(home.resolve()) or path.suffix != ".md":
        raise UsageError("these notes aren't where notes belong")
    return path


def notes_about(home, row):
    try:
        path = notes_path(home, row)
        return path.read_text(encoding="utf-8") if path.is_file() else ""
    except UsageError:
        return ""


def change_contact(home, contact_id, asked):
    """What the person corrects about somebody: their notes, how they know them, the next step, and never to contact them."""
    with open_db(home) as conn:
        row = cmd_people.get_contact(conn, contact_id)
        changes = {}
        if "notes" in asked:
            path = notes_path(home, row)
            if asked.get("rev") != version(notes_about(home, row)):
                raise Stale
            path.parent.mkdir(exist_ok=True)
            path.write_text(str(asked["notes"])[:20_000], encoding="utf-8")
            changes["notes_path"] = str(path.relative_to(home.resolve()))
        given = {key: str(asked[key] or "").strip()[:300] for key in ("next_step", "next_at", "kind") if key in asked}
        changes |= {key: cmd_people.contact_value(conn, key, text) for key, text in given.items()}
        if "never" in asked:
            changes["do_not_contact"] = int(bool(asked["never"]))
        cmd_people.update_row(conn, "contacts", contact_id, {**changes, "updated_at": iso(utc_now())})
        return {"name": row["name"], "url": row["profile_url"], "email": row["email"], **({"rev": version(asked["notes"][:20_000])} if "notes" in asked else {})}


def network(home):
    """The People page: who to write to next and why (jh network), and what people posted: the post, its writer, the opening in it."""
    since = iso(utc_now() - timedelta(days=cmd_network.POST_DAYS))
    with open_db(home) as conn:
        found = conn.execute("""SELECT j.id, j.title, j.fit, j.location, j.description, j.canonical_url, j.first_seen, c.name AS company FROM jobs j LEFT JOIN companies c ON c.id = j.company_id
                                WHERE j.sources LIKE '%linkedin-post%' AND j.first_seen > ? AND j.label IS NOT -1 AND c.never IS NOT 1 ORDER BY j.first_seen DESC LIMIT 80""", (since,)).fetchall()
        posts = []
        for job in found:
            text, _, writer = (job["description"] or "").partition("\n\nPosted by ")
            name, _, about = writer.split(". Asks for")[0].rstrip(".").partition(", ")
            if name in ("Somebody", "(unknown)") or PASSED_ON.search(about):  # who liked or shared a post did not write it: nobody to write to
                name = ""
            contact = conn.execute("SELECT id, title, connected, profile_url, do_not_contact FROM contacts WHERE name = ? ORDER BY created_at DESC", (name,)).fetchone() if name else None
            posts.append({"job": job["id"], "title": job["title"], "company": job["company"], "where": job["location"], "fit": job["fit"], "text": text[:1200], "at": job["first_seen"], "url": job["canonical_url"],
                          "by": name, "about": about[:160], "contact": contact and contact["id"], "connected": contact and contact["connected"], "profile": contact and contact["profile_url"], "never": bool(contact and contact["do_not_contact"])})
    return {**cmd_network.who_next(home, many=30, find=20), "posts": posts}


def coverage(home):
    """Where the bot looks, how each place did last, and what every stage did this week (jh sweep, jh doctor)."""
    with open_db(home) as conn:
        lanes = conn.execute("""SELECT CASE WHEN lane LIKE 'company-%' THEN 'Company career sites' ELSE lane END AS source, COUNT(*) AS searches, MAX(last_at) AS at, SUM(found) AS found, SUM(new) AS new,
                                  SUM(fails > 0) AS failing, MAX(error) AS error FROM searches GROUP BY 1 ORDER BY SUM(fits) DESC""").fetchall()
        doctor = conn.execute("SELECT value FROM meta WHERE key = 'doctor'").fetchone()
        total = conn.execute("SELECT COUNT(*), SUM(vetted_at IS NOT NULL), SUM(judged_at IS NOT NULL), SUM(vetted_at IS NULL AND vet_tries = 0 AND status = 'new') FROM jobs").fetchone()
        companies = conn.execute("SELECT COUNT(*) FROM companies WHERE tier = 'target'").fetchone()[0]
    report = json.loads(doctor["value"]) if doctor else {}
    return {"sweeps": [{**dict(row), "source": SOURCE_NAMES.get(row["source"], cap(row["source"])), "error": row["error"] if row["failing"] > row["searches"] / 2 else None} for row in lanes],
            "counts": {"jobs found": total[0], "read in full": total[1] or 0, "judged": total[2] or 0, "waiting to be read": total[3] or 0, "career sites watched": companies},
            "week": report.get("stages", {}), "repairs": [{key: item[key] for key in ("what", "since", "days")} for item in report.get("findings", [])]}


def cap(word):
    return word[:1].upper() + word[1:]


def jobs_stamp(home):
    """Changes at once with what the person or the bot did to a job, and every ten minutes with what the rounds found: the app
    fetches everything again when it changes."""
    with open_db(home) as conn:
        return "/".join(str(value) for value in conn.execute("SELECT (SELECT SUBSTR(MAX(judged_at), 1, 15) FROM jobs), (SELECT MAX(updated_at) || COUNT(*) FROM applications), "
                                                                "(SELECT COUNT(*) FROM jobs WHERE label = -1), (SELECT COUNT(*) FROM jobs WHERE status = 'shortlisted'), (SELECT SUBSTR(MAX(updated_at), 1, 15) FROM contacts), (SELECT SUBSTR(value, 1, 8) FROM meta WHERE key = 'scored_with')").fetchone())


def exists(conn, job_id):
    return conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job_id,)).fetchone() is not None


LEFT = (("the full posting", "read"), ("an open check", "open"), ("the company's rating", "rating"), ("the company judged", "employer"), ("the job judged", "judged"))


def still_left(missing):
    """What a job lacks before it passes, in the app's own short words; a reason it is ruled out stays as it is."""
    return [next((word for start, word in LEFT if gap.startswith(start)), gap.removeprefix("excluded: ")) for gap in missing]


def sources_of(job):
    return [SOURCE_NAMES.get(name, cap(name)) for name in (job["sources"] or "").split(",") if name]


def job_row(conn, people, job, ready):
    """A job as the list shows it. The rest (`job_rest`) comes when it is opened."""
    text, years = asked_years(job)
    application = people.applications.get(job["id"])
    return {
        "id": job["id"], "title": job["title"], "company": job["company"] or "Unknown company", "companyId": job["company_id"], "where": job["location"] or "Place not stated", "pay": job["comp_text"], "fit": job["fit"] or 0,
        "asks": text, "asksN": years, "url": job["employer_url"] or job["canonical_url"], "checked": job["verified_at"] if job["freshness"] == "verified_open" else None, "closed": job["verified_at"] if job["freshness"] == "closed" else None, "sources": sources_of(job),
        "postedAt": job["posted_at"], "remote": is_remote(job), "towns": towns_of(job), "payTop": score.pay_in_floor_currency(job, people.search), "needs": score.move_floor(job, people.search), "rating": job["company_rating"], "ready": ready, "left": still_left(job["missing"]), "seenAt": job["first_seen"], "passedAt": job["judged_at"] if ready else None,
        "saved": job["status"] == "shortlisted", "no": job["label"] == -1, "stage": application and application["stage"], "stageAt": application and application["updated_at"],
        "known": [person["name"] for person in people.at(job["company_id"]) if person["connected"] == "yes"],
    }


def job_rest(conn, people, job):
    reasons = json.loads(job["reasons"] or "{}").get("fit", [])
    parts = [{"name": match[1], "got": int(match[2]), "of": int(match[3]), "why": match[4]} for match in map(PART.match, reasons) if match]
    ratings = conn.execute("SELECT source, rating, reviews FROM company_ratings WHERE company_id = ? AND rating IS NOT NULL AND NOT wrong", (job["company_id"],)).fetchall()
    stated = any(part["name"] == "experience" and part["why"] == "not stated" for part in parts)
    return {"note": job["judge_note"], "parts": parts, "expMissed": bool(asked_years(job)[1] and stated), "text": (job["description"] or "").strip()[:MOST_TEXT], "problem": job["vet_problem"], "culture": job["company_culture"],
            "outlook": job["company_outlook"], "intel": job["company_intel"], "ratings": [dict(row) for row in ratings], "people": people.at(job["company_id"])}


def applied(home):
    with open_db(home) as conn:
        return applications.overview(conn)


def insiders(home, job_id):
    """Who they know at a job's company, whom they asked, and whether to wait for the answer (jh/referral.py)."""
    with open_db(home) as conn:
        return {**referral.standing(conn, job_id, referral.requests_of(conn), utc_now()), "job": job_id}


def application(home, app_id):
    """One application with everything that happened to it, and who the person could write to there."""
    with open_db(home) as conn:
        app = jobs_store.get_row(conn, "applications", app_id, "application")
        job = jobs_store.get_row(conn, "jobs", app["job_id"], "job")
        return {"id": app_id, "job": job["id"], "history": applications.history(conn, app_id), "people": People(conn, prefs.load(home)["search"]).at(job["company_id"])}


def change_application(home, asked):
    """What the person says about an application: a stage, a note, that something was wrong, or one they made themselves."""
    act, app_id = asked["act"], int(asked.get("id") or 0)
    note = str(asked.get("note") or "").strip()[:500] or None
    when, at = (cmd_app.moment(str(asked[key])) if asked.get(key) else None for key in ("when", "at"))
    with open_db(home) as conn:
        if act == "stage":
            changed = applications.record(conn, app_id, asked["stage"], "person", at=at, when=when, note=note)
        elif act == "note" and note:
            changed = applications.note(conn, app_id, note)
        elif act == "undo":
            changed = rounds.take_back(home, applications.undo(conn, int(asked["event"])))
        elif act == "went":
            changed = rounds.debrief(conn, home, app_id, asked["went"], asked["next"], when=when, said=str(asked.get("said") or "")[:8000])
        elif act == "sent":
            changed = applications.sent(conn, int(asked["job"]), "person")
        elif act == "unsent":
            changed = applications.unsent(conn, int(asked["job"]))
        elif act == "add":
            url = str(asked.get("url") or "").strip()
            if url and not re.fullmatch(r"https?://[^\s/]+\S*", url):
                raise UsageError("That link doesn't look right. It starts with https://")
            title, company = (str(asked.get(key) or "").strip()[:200] for key in ("title", "company"))
            if not url and not (title and company):
                raise UsageError("Give me the link, or the company and the role.")
            changed = applications.add(conn, company or None, title or f"Job on {re.sub(r'^https?://(www[.])?|[/?#].*', '', url)}", "person", url=url or None, at=at, note=note)
            changed["unnamed"] = changed["created"] and not (title and company)
        else:
            raise UsageError("nothing to change")
        return {**changed, "applied": applications.overview(conn)}


def mark_job(home, job_id, act, why=""):
    """save, unsave, no (with a reason), undo-no: what the person thinks of a job, where the bot's ranking reads it."""
    changes = {"save": {"status": "shortlisted", "label": 1}, "unsave": {"status": "new", "label": None},
               "no": {"label": -1, "status": "archived"}, "yes": {"label": None, "status": "new"}}[act]
    with open_db(home) as conn:
        job = jobs_store.get_row(conn, "jobs", job_id, "job")
        company = conn.execute("SELECT name FROM companies WHERE id = ?", (job["company_id"],)).fetchone()
        if job["status"] == "applied":
            changes.pop("status")
        jobs_store.update_row(conn, "jobs", job_id, changes)
        from jh import act as ledger
        ledger.log_event(conn, "job_label", target=f"job:{job_id}", summary=f"in the app: {act}{f' ({why})' if why else ''}")
    lessons = home / "profile" / "lessons.md"
    if act == "no" and why:
        with lessons.open("a", encoding="utf-8") as file:
            file.write(f"- {iso(utc_now())[:10]}: turned down job {job_id}, {job['title']} at {company['name'] if company else 'an unnamed company'}: {why}\n")
    if act in ("yes", "save") and lessons.exists():  # taken back: it teaches nothing any more
        lines = lessons.read_text(encoding="utf-8").splitlines(keepends=True)
        left = [line for line in lines if f": turned down job {job_id}, " not in line]
        if left != lines:
            lessons.write_text("".join(left), encoding="utf-8")
    return {}


# ---------------------------------------------------------------- documents

def doc_file(home, doc):
    """(path, template or None, {name, kind, look}) of a document id: cv-NAME, app-EVENT (its resume), letter-EVENT."""
    match = DOC.fullmatch(doc)
    if not match:
        raise NotFound("no such document")
    kind, name = match[1] or match[3], match[2] or match[4]
    if kind == "cv":
        path = home / "profile" / "resume" / f"{name}.json"
        about = library(home).get(name, {})
        return path, known_look(home, about.get("template")) or guess_template(home, name), about.get("name") or pretty(name)
    if kind == "made":
        path = inside(home, f"out/{name}/resume.json")
        return path, known_look(home, library(home).get(doc, {}).get("template"), written_form(path.parent).get("template")) or guess_template(home, name), f"Resume for {made_for(home, path.parent)['company']}"
    event = remote.call("get", id=int(name))
    form, job = json.loads(event["body"] or "{}"), event["card"].get("job") or {}
    wanted = form.get("resume" if kind == "app" else "letter")
    if not wanted:
        raise NotFound("this application has no such document")
    path = inside(home, wanted)
    label = f"{'Resume' if kind == 'app' else 'Cover letter'} for {job.get('company') or 'this job'}"
    return path, look_of(home, name, form) if kind == "app" else None, label


def written_form(folder):
    try:
        return json.loads((folder / "answers.json").read_text())
    except (OSError, ValueError):
        return {}


def made_for(home, folder):
    """Which job a resume in out/ was written for: its number stands in the notes beside it (tailor skill)."""
    notes = next((folder / name for name in ("keywords.md", "posting.md", "changes.md") if (folder / name).exists()), None)
    number = re.search(r"\bjob (\d+)", notes.read_text(encoding="utf-8")[:600]) if notes else None
    if number:
        with open_db(home) as conn:
            row = conn.execute("""SELECT j.id AS job, j.title, c.name AS company, a.stage, a.applied_at FROM jobs j LEFT JOIN companies c ON c.id = j.company_id
                                  LEFT JOIN applications a ON a.job_id = j.id WHERE j.id = ?""", (int(number[1]),)).fetchone()
        if row:
            return {**dict(row), "company": row["company"] or row["title"]}
    return {"job": None, "title": "", "company": pretty(re.sub(r"-20\d\d-\d\d$", "", folder.name)), "stage": None, "applied_at": None}


def resumes(home):
    """Every resume there is: their own, and each one made for a job, newest first, asked about or not."""
    folder = home / "profile" / "resume"
    mine = [{"id": f"cv-{path.stem}", "name": doc_file(home, f"cv-{path.stem}")[2], "at": path.stat().st_mtime * 1000} for path in own_resumes(folder)]
    made = [{"id": f"made-{path.parent.name}", "path": str(path.relative_to(home)), "at": path.stat().st_mtime * 1000, "picture": bool(picture_of(path.parent)), **made_for(home, path.parent)}
            for path in (home / "out").glob("*/resume.json") if FOLDER.fullmatch(path.parent.name)]
    return {"mine": mine, "made": sorted(made, key=lambda doc: -doc["at"])}


def picture_of(folder):
    return next((folder / name for name in ("resume-a4.png", "resume.png") if (folder / name).is_file()), None)


def resume_picture(home, name):
    path = picture_of(home / "out" / name) if FOLDER.fullmatch(name) else None
    if not path:
        raise NotFound("no picture")
    return path.read_bytes()


def proof(home, event):
    """The picture the bot took when a request had gone out (`jh act done --shot`)."""
    path = home / "out" / "sent" / f"{int(event)}.png"
    if not path.is_file():
        raise NotFound("no picture")
    return path.read_bytes()


def coming_interviews(home, hours):
    """Interviews that begin within so many hours: [{"id": application, "at", "title", "company"}]."""
    with open_db(home) as conn:
        rows = conn.execute("""SELECT a.id, a.interview_at AS at, j.title, c.name AS company FROM applications a JOIN jobs j ON j.id = a.job_id LEFT JOIN companies c ON c.id = j.company_id
                               WHERE a.interview_at > ? AND a.interview_at < ?""", (iso(utc_now()), iso(utc_now() + timedelta(hours=hours)))).fetchall()
    return [dict(row) for row in rows]


def look_of(home, event_id, form):
    """The design of an application's resume: the person's choice, else the bot's."""
    return known_look(home, library(home).get(f"app-{event_id}", {}).get("template"), form.get("template")) or guess_template(home, "")


def known_look(home, *wanted):
    """The first of these designs that exists: the bot may name one that doesn't, and the person must still see the resume."""
    there = [folder.name for _, folder in resume.template_folders(home)]
    return next((name for name in wanted if name in there), None)


def inside(home, path):
    """A path the bot wrote in a form, but only when it is a file of this workspace."""
    full = (home / path).resolve()
    if not full.is_relative_to(home.resolve()) or not full.is_file():
        raise NotFound(f"{path} is not in the workspace")
    return full


def library(home):
    """profile/resume/library.json: the name and the design of each resume."""
    path = home / "profile" / "resume" / "library.json"
    return json.loads(path.read_text()) if path.exists() else {}


def describe_doc(home, stem, **about):
    path = home / "profile" / "resume" / "library.json"
    path.parent.mkdir(exist_ok=True)
    known = library(home)
    known[stem] = {**known.get(stem, {}), **about}
    path.write_text(json.dumps(known, indent=1, ensure_ascii=False))


def pretty(name):
    return re.sub(r"[-_]+", " ", name).strip().capitalize()


def guess_template(home, name):
    """The design whose id is part of the resume's file name, else the usual one, else the person's first, else a gallery one."""
    mine = [folder.name for where, folder in resume.template_folders(home) if where == "mine"]
    usual = prefs.load(home)["resume"]["template"]
    return next((template for template in mine if template in name), None) or usual or (mine[0] if mine else "modern")


def own_resumes(folder):
    """The person's resumes. A hidden file is a copy kept from before an upload."""
    return [path for path in sorted(folder.glob("*.json")) if path.stem != "library" and not path.name.startswith(".")] if folder.is_dir() else []


def docs(home, events):
    """The list of documents: the person's resumes, then the ones made for an application that waits."""
    folder = home / "profile" / "resume"
    found = [{"id": f"cv-{path.stem}", "kind": "resume"} for path in own_resumes(folder)]
    for event in events:
        form = json.loads(event["body"] or "{}")
        found += [{"id": f"{kind}-{event['id']}", "kind": "letter" if kind == "letter" else "resume", "event": event["id"]}
                  for kind, key in (("app", "resume"), ("letter", "letter")) if form.get(key)]
    listed = []
    for doc in found:
        try:
            listed.append({**doc, **read_doc(home, doc["id"])})
        except (NotFound, UsageError, ValueError, remote.GateError) as error:
            print(f"document {doc['id']}: {error}", flush=True)
    return listed


def read_content(path):
    if path.suffix == ".json":
        return resume.load_content(path)
    return {"p": [part.strip() for part in re.split(r"\n\s*\n", path.read_text(encoding="utf-8")) if part.strip()]}


def write_content(path, data):
    text = json.dumps(data, indent=2, ensure_ascii=False) if path.suffix == ".json" else "\n\n".join(data["p"]) + "\n"
    draft = path.with_name(f".{path.name}.new")
    draft.write_text(text, encoding="utf-8")
    draft.replace(path)


def version(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()[:16]


def past_file(path):
    return path.parent / ".history" / f"{path.name}.json"


def read_past(path):
    file = past_file(path)
    return json.loads(file.read_text()) if file.exists() else {"now": None, "past": []}


def read_doc(home, doc):
    path, template, name = doc_file(home, doc)
    data, known = read_content(path), read_past(path)
    if known["now"] is not None and version(known["now"]) != version(data):  # the bot wrote it since
        known["past"] = [*known["past"], {"at": time.time() * 1000, "why": "I changed it", "data": known["now"]}][-KEEP_VERSIONS:]
        save_past(path, data, known["past"])
    elif known["now"] is None:  # from now on its changes are kept
        save_past(path, data, [])
    return {"name": name, "look": template, "data": data, "rev": version(data), "past": known["past"], **({"fresh": fresh_lines(home, data)} if doc.startswith("app-") and path.suffix == ".json" else {})}


def fresh_lines(home, data):
    """The lines of an application's resume that stand in none of their own, each beside what it was made from."""
    master = home / "profile" / "master_cv.md"
    return ground.new_lines(data, ground.approved_resumes(home), master.read_text(encoding="utf-8") if master.exists() else "")


def save_past(path, now, past):
    file = past_file(path)
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps({"now": now, "past": past}, ensure_ascii=False))


def save_doc(home, doc, data, why, rev):
    """Keep the person's edit, and the version before it."""
    path, _, _ = doc_file(home, doc)
    before = read_doc(home, doc)
    if before["rev"] != rev:
        raise Stale
    if not isinstance(data, dict) or (path.suffix == ".json" and not (data.get("basics") or {}).get("name")) or (path.suffix != ".json" and not isinstance(data.get("p"), list)):
        raise UsageError("that is not a document")
    past = before["past"]
    if not (past and past[-1]["why"] == why and time.time() * 1000 - past[-1]["at"] < SAME_EDIT * 1000):
        past = [*past, {"at": time.time() * 1000, "why": why[:120], "data": before["data"]}][-KEEP_VERSIONS:]
    write_content(path, data)
    save_past(path, data, past)
    return {"rev": version(data), "past": past, **({"fresh": fresh_lines(home, data)} if "fresh" in before else {})}


def undo_doc(home, doc):
    path, _, _ = doc_file(home, doc)
    before = read_doc(home, doc)
    if not before["past"]:
        return before
    last = before["past"][-1]
    write_content(path, last["data"])
    save_past(path, last["data"], before["past"][:-1])
    return {**read_doc(home, doc), "undone": last["why"]}


def copy_doc(home, doc, name):
    path, template, _ = doc_file(home, doc)
    stem = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:50] or "copy"
    target = home / "profile" / "resume" / f"{stem}.json"
    if target.exists():
        raise UsageError("you already have a resume with that name")
    target.parent.mkdir(exist_ok=True)
    shutil.copyfile(path, target)
    describe_doc(home, stem, name=name[:80], template=template)
    return {"id": f"cv-{stem}"}


def looks(home):
    """Every design the person can pick, with a picture where there is one."""
    return [{"id": about["id"], "name": about["name"], "about": about["description"], "mine": about["where"] == "mine", "picture": bool(about["preview"])}
            for about in (resume.describe(where, folder) for where, folder in resume.template_folders(home))
            if about["engine"] == "chrome" or shutil.which(about["engine"])]  # only what this computer can print


def set_look(home, doc, template):
    resume.find_template(home, template)
    if doc.startswith("letter-"):
        raise UsageError("a letter has no design to pick")
    describe_doc(home, doc.removeprefix("cv-"), template=template)  # an application's resume keeps its choice under app-EVENT
    return {}


def heir_look(home, was, event):
    """A new version of a request keeps the design they picked for the one before."""
    picked = library(home).get(f"app-{was}", {}).get("template")
    if picked:
        describe_doc(home, f"app-{event}", template=picked)
    return {}


def swap_doc(home, doc, other):
    """Another resume of theirs instead of the one made for an application: its words and its design. Undo brings the words back."""
    if not (doc.startswith("app-") and other.startswith("cv-")):
        raise UsageError("only an application's resume can be swapped, for one of your own")
    path, template, name = doc_file(home, other)
    if not path.is_file():
        raise NotFound("no such resume")
    saved = save_doc(home, doc, read_content(path), f"You put in: {name}", read_doc(home, doc)["rev"])
    describe_doc(home, doc, template=template)
    return saved


# ---------------------------------------------------------------- PDF and Word

def made_folder():
    folder = Path.home() / ".cache" / "kabootar"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.iterdir():
        if time.time() - old.stat().st_mtime > 6 * 3600:
            old.unlink()
    return folder


def print_doc(home, doc, data, pdf):
    path, template, _ = doc_file(home, doc)
    if path.suffix == ".json":
        page = prefs.load(home)["resume"]["page"]
        resume.render(data, resume.find_template(home, template), pdf, page=page if page in resume.PAGES else None)
        return
    pdf.write_bytes(cdp.print_pdf(letter_html(home, data)))


def letter_html(home, data):
    import html
    me = basics(home)
    bold = lambda text: re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", html.escape(text))  # noqa: E731
    contact = " &nbsp;•&nbsp; ".join(html.escape(me[key]) for key in ("email", "phone") if me.get(key))
    return LETTER.format(page="A4", name=html.escape(me.get("name", "")), contact=contact, body="".join(f"<p>{bold(part)}</p>" for part in data["p"]))


def basics(home):
    folder = home / "profile" / "resume"
    files = sorted(own_resumes(folder), key=lambda path: -path.stat().st_mtime)
    return resume.load_content(files[0])["basics"] if files else {}


def show_doc(home, doc):
    """The document as its real PDF: a picture of each page, and where each line of text sits on it (percent)."""
    import html
    path, template, _ = doc_file(home, doc)
    data = read_content(path)
    tag = hashlib.sha256(json.dumps([doc, template, prefs.load(home)["resume"]["page"], data], sort_keys=True).encode()).hexdigest()[:20]
    folder = made_folder()
    pdf = folder / f"{tag}.pdf"
    if not pdf.exists():
        print_doc(home, doc, data, pdf)
        subprocess.run(["pdftoppm", "-r", "160", "-jpeg", "-jpegopt", "quality=92", str(pdf), str(folder / tag)], check=True, timeout=60)  # a PNG takes ten times as long
    pages = sorted(folder.glob(f"{tag}-*.jpg"))
    boxes = resume.run_tool("pdftotext", "-bbox-layout", str(pdf), "-")
    lines, ratio = [], 1.294
    for number, page in enumerate(re.findall(r"<page (.*?)</page>", boxes, re.DOTALL)):
        width, height = (float(value) for value in re.search(r'width="([\d.]+)" height="([\d.]+)"', page).groups())
        ratio = height / width
        for x0, y0, x1, y1, words in re.findall(r'<line xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</line>', page, re.DOTALL):
            text = html.unescape(" ".join(re.findall(r"<word[^>]*>(.*?)</word>", words)))
            left, top, right, bottom = float(x0), float(y0), float(x1), float(y1)
            lines.append({"p": number, "x": left / width * 100, "y": top / height * 100, "w": (right - left) / width * 100, "h": (bottom - top) / height * 100, "t": text})
    return {"pdf": pdf.name, "pages": [page.name for page in pages], "ratio": ratio, "lines": lines, "rev": version(data)}


def made(name):
    if not re.fullmatch(r"[0-9a-f]{20}(-\d+\.jpg|\.pdf|\.docx)", name):
        raise NotFound("no such file")
    path = made_folder() / name
    if not path.is_file():
        raise NotFound("no such file")
    return path.read_bytes()


def sent_file(home, name):
    """The PDF of an application exactly as approved: EVENT-resume or EVENT-letter."""
    match = re.fullmatch(r"(\d{1,9})-(resume|letter)", name)
    if not match:
        raise NotFound("no such file")
    form = json.loads(remote.call("get", id=int(match[1]))["body"] or "{}")
    return inside(home, form.get(f"{match[2]}_pdf") or "nothing").read_bytes()


def finish_application(home, event_id, seen=None):
    """Right before the yes: the PDFs that will be uploaded, made from the text as it is now. Returns the form with their
    paths and fingerprints, so what is sent can be held against what was approved. `seen`: the version of each document
    that was on the person's screen; a yes to one that changed since is refused."""
    form = json.loads(remote.call("get", id=event_id)["body"] or "{}")
    for kind, key in (("app", "resume"), ("letter", "letter")):
        if form.get(key):
            path = inside(home, form[key])
            if kind == "app":
                form["template"] = look_of(home, event_id, form)
            pdf, data = path.with_name(file_name(home, key, event_id)), read_content(path)
            if seen and seen.get(key) and seen[key] != version(data):
                raise UsageError(f"I changed the {key} while you were reading. Have a look at the new one first")
            print_doc(home, f"{kind}-{event_id}", data, pdf)
            form[f"{key}_pdf"] = str(pdf.relative_to(home.resolve()))
            form[f"{key}_sha256"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
    return form


def file_name(home, key, event_id):
    """Each version has a name of its own: on most sites the name is all that shows which file is attached."""
    who = "-".join(re.findall(r"\w+", basics(home).get("name") or ""))
    return "-".join(part for part in (who, "Resume" if key == "resume" else "Cover-Letter", str(event_id)) if part) + ".pdf"


def word_doc(home, doc):
    """The text as a plain Word file, for a site or a person that wants one."""
    path, _, name = doc_file(home, doc)
    data = read_content(path)
    out = made_folder() / f"{hashlib.sha256(json.dumps([doc, data], sort_keys=True).encode()).hexdigest()[:20]}.docx"
    write_docx(out, doc_lines(data))
    return {"file": out.name, "name": f"{basics(home).get('name', '')}, {name}.docx".removeprefix(", ")}


def doc_lines(data):
    """(style, text) for each paragraph."""
    if "p" in data:
        return [("Normal", part) for part in data["p"]]
    me = data["basics"]
    lines = [("Title", me["name"]), ("Normal", me.get("label", "")), ("Normal", " | ".join(part for part in (me.get("email"), me.get("phone"), (me.get("location") or {}).get("city"), me.get("url")) if part))]
    if me.get("summary"):
        lines += [("Heading1", "Summary"), ("Normal", me["summary"])]
    dates = lambda item: " to ".join(templating.month_year(part) if part != "now" else part for part in (item.get("startDate"), item.get("endDate") or ("now" if item.get("startDate") else "")) if part)  # noqa: E731
    for heading, key, title in (("Experience", "work", ("position", "name")), ("Projects", "projects", ("name",)), ("Education", "education", ("studyType", "area", "institution"))):
        if data.get(key):
            lines.append(("Heading1", heading))
        for item in data.get(key) or []:
            lines.append(("Heading2", ", ".join(item[part] for part in title if item.get(part)) + (f"  ({dates(item)})" if dates(item) else "")))
            lines += [("Normal", item[part]) for part in ("description", "summary") if item.get(part)]
            lines += [("ListBullet", bullet) for bullet in item.get("highlights") or []]
    if data.get("skills"):
        lines += [("Heading1", "Skills"), *(("Normal", f"**{group['name']}:** {', '.join(group.get('keywords') or [])}") for group in data["skills"])]
    if data.get("certificates"):
        lines += [("Heading1", "Certificates"), *(("ListBullet", ", ".join(part for part in (item.get("name"), item.get("issuer")) if part)) for item in data["certificates"])]
    return [(style, text) for style, text in lines if text]


def write_docx(out, lines):
    names = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    sizes = {"Title": 36, "Heading1": 26, "Heading2": 22}

    def paragraph(style, text):
        runs = "".join(f'<w:r><w:rPr>{"<w:b/>" if bold or style in sizes else ""}<w:sz w:val="{sizes.get(style, 21)}"/></w:rPr><w:t xml:space="preserve">{escape(part)}</w:t></w:r>'
                       for part, bold in ((piece, index % 2 == 1) for index, piece in enumerate(text.split("**"))) if part)
        bullet = '<w:ind w:left="360" w:hanging="200"/>' if style == "ListBullet" else ""
        dot = '<w:r><w:t xml:space="preserve">•  </w:t></w:r>' if style == "ListBullet" else ""
        return f'<w:p><w:pPr><w:spacing w:before="{160 if style.startswith("Heading") else 0}" w:after="80"/>{bullet}</w:pPr>{dot}{runs}</w:p>'

    body = "".join(paragraph(style, text) for style, text in lines)
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as file:
        file.writestr("[Content_Types].xml", head + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        file.writestr("_rels/.rels", head + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="r1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        file.writestr("word/document.xml", f'{head}<w:document {names}><w:body>{body}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1000" w:right="1100" w:bottom="1000" w:left="1100"/></w:sectPr></w:body></w:document>')


# ---------------------------------------------------------------- settings

SETTINGS = {  # what the app calls it: (file, table, key)
    "roles": ("preferences.toml", "search", "roles"), "places": ("preferences.toml", "search", "locations"), "remote": ("preferences.toml", "search", "remote_ok"),
    "pay": ("preferences.toml", "search", "comp_floor"), "pay_remote": ("preferences.toml", "search", "comp_floor_remote"), "currency": ("preferences.toml", "search", "comp_currency"), "skills": ("preferences.toml", "search", "skills"),
    "countries": ("preferences.toml", "search", "countries"), "home_country": ("preferences.toml", "search", "home_country"), "avoid": ("preferences.toml", "search", "dealbreakers"),
    "want": ("preferences.toml", "search", "wish"), "min_years": ("preferences.toml", "search", "min_years"), "max_years": ("preferences.toml", "search", "max_years"), "timezone": ("preferences.toml", None, "timezone"),
    "page": ("preferences.toml", "resume", "page"), "design": ("preferences.toml", "resume", "template"),
    "living_city": ("preferences.toml", "living", "city"), "living_owns": ("preferences.toml", "living", "owns"), "living_people": ("preferences.toml", "living", "people"), "living_rent": ("preferences.toml", "living", "rent"), "living_spend": ("preferences.toml", "living", "spend"),
    "notice": ("answers.toml", None, "notice_period"), "current_pay": ("answers.toml", None, "current_pay_script"), "expected_pay": ("answers.toml", None, "expected_pay_script"),
    "authorised": ("answers.toml", None, "work_authorisation"), "sponsorship": ("answers.toml", None, "sponsorship_needed"), "relocation": ("answers.toml", None, "relocation"),
    "address": ("answers.toml", None, "address_line_1"), "address2": ("answers.toml", None, "address_line_2"), "town": ("answers.toml", None, "address_city"),
    "state": ("answers.toml", None, "address_state"), "postcode": ("answers.toml", None, "postal_code"),
}


def get_settings(home):
    read = {}
    for name in ("preferences.toml", "answers.toml"):
        path = home / "profile" / name
        read[name] = tomllib.loads(path.read_text()) if path.exists() else {}
    found = {name: ((read[file].get(table) or {}) if table else read[file]).get(key) for name, (file, table, key) in SETTINGS.items()}
    voice = home / "profile" / "voice.md"
    found["questions"] = read["answers.toml"].get("questions") or {}
    return {**found, "voice": voice.read_text() if voice.exists() else "", "elsewhere": elsewhere(home)}


def elsewhere(home):
    """What a job in another city must pay to leave them the same savings and the same life (jh/worth.py), and what they said brought to today."""
    use = prefs.load(home)
    search, living, cities = use["search"], use["living"], use["cities"]
    known = living["city"] in cities
    rent, other = worth.spending(living, cities) if known else (0, 0)
    best = worth.left_over(search, living, cities)[:1] if known and search["comp_currency"] == "INR" else []
    return {"rows": worth.everywhere(search, living, use["fx"], cities), "city": living["city"], "people": living["people"], "rent": round(rent, -2), "spend": round(other, -2),
            "from": best and {"left": round(best[0][0], -4), "pay": best[0][1], "city": best[0][2]}, "pay": search["comp_floor"], "pay_remote": search["comp_floor_remote"], "said_on": search["comp_floor_on"],
            "cities": [name for name, city in cities.items() if city["country"] == "IN"], "source": worth.COSTS["source"], "checked": worth.kept(home, worth.COSTS_PATH).get("at") or worth.COSTS["checked"]}


def put_settings(home, changes):
    for name, value in changes.items():
        if name == "voice":
            (home / "profile" / "voice.md").write_text(str(value)[:8000])
            continue
        if name.startswith("answer:") and 3 < len(name) < 300:  # a question some form asked, in the form's own words
            file, table, key = "answers.toml", "questions", prefs.toml_value(name.removeprefix("answer:"))
        elif name in SETTINGS:
            file, table, key = SETTINGS[name]
        else:
            raise UsageError(f"no setting {name!r}")
        path = home / "profile" / file
        text = path.read_text() if path.exists() else "# Standing answers for application forms. A question not listed here is asked, never guessed.\n"
        path.write_text(prefs.put(text, table, key, value) if file == "preferences.toml" else prefs.set_toml(text, table, key, value))
    return {"elsewhere": elsewhere(home)}


# ---------------------------------------------------------------- the conversation

# ---------------------------------------------------------------- the chats

"""Each chat of the app is a place of its own in the bot's terminal channel: dm-ACCOUNT--ID. "home" is the one conversation that is always
there: the Telegram chat, together with what the bot writes on its own. The bot is one and the same in all of them: it remembers."""
CHAT = re.compile(r"[a-z0-9]{6,14}")
IN_CHAT = "kind IN ('message', 'edit') AND text IS NOT NULL AND channel IN ('terminal', 'telegram') AND COALESCE(person, '') != 'terminal:@kabootar'"


def chat_of(channel, place):
    return "home" if channel == "telegram" else place.partition("--")[2] or "home"


def where_chat(chat):
    """(SQL, values) that finds one chat."""
    if chat == "home":
        return "(channel = 'telegram' OR place NOT LIKE '%--%')", ()
    if not CHAT.fullmatch(str(chat)):
        raise NotFound("no such chat")
    return "channel = 'terminal' AND place LIKE ?", (f"%--{chat}",)


def ask_log(bot_dir, sql, *values):
    path = bot_dir / "bot.sqlite"
    if not path.exists():
        return []
    log = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    log.row_factory = sqlite3.Row
    try:
        return log.execute(sql, values).fetchall()
    finally:
        log.close()


def files_in(channel, raw):
    """[{name, type, and where it is: "kept" (beside the terminal channel) or "telegram" (Telegram's id for it)}] of one line."""
    raw = json.loads(raw or "{}")
    if channel == "terminal":
        return [{"name": str(file.get("name")), "type": str(file.get("type") or ""), "kept": str(file.get("url") or "")} for file in raw.get("files") or []]
    found = [raw[kind] for kind in ("document", "voice", "audio", "video") if isinstance(raw.get(kind), dict)]
    if raw.get("photo"):
        found.append({**raw["photo"][-1], "file_name": "photo.jpg", "mime_type": "image/jpeg"})  # the largest of its sizes
    return [{"name": file.get("file_name") or "voice message", "type": file.get("mime_type") or "", "telegram": file["file_id"]} for file in found]


def chat_file(bot_dir, line, number):
    rows = ask_log(bot_dir, "SELECT channel, raw FROM gw_events WHERE id = ?", int(line))
    files = files_in(rows[0]["channel"], rows[0]["raw"]) if rows else []
    if not 0 <= int(number) < len(files):
        raise NotFound("that file is gone")
    return files[int(number)]


def kept(bot_dir, url):
    """A file that was sent in the app: uploads/ID/NAME beside the terminal channel."""
    path = bot_dir / "terminal" / url
    if not re.fullmatch(r"uploads/[0-9a-f-]{36}/[^/]+", url) or not path.is_file():
        raise NotFound("that file is gone")
    return path.read_bytes()


def talk(bot_dir, after=0, chat=None, before=None, limit=80):
    """What was said after line `after`, in every chat or in one, oldest first: with `after` the next lines, without it the newest."""
    where, values = where_chat(chat) if chat else ("1", ())
    rows = ask_log(bot_dir, f"""SELECT id, kind, at, message, from_me, text, channel, place, raw FROM gw_events WHERE {IN_CHAT} AND {where} AND id > ? AND id < ?
                                ORDER BY id {'ASC' if after else 'DESC'} LIMIT ?""", *values, after, before or 1 << 60, limit)
    said = {}
    for row in sorted(rows, key=lambda row: row["id"]):
        if row["kind"] == "edit" and row["message"] in said:
            said[row["message"]] |= {"n": row["id"], "t": row["text"]}
        else:
            line = {"n": row["id"], "c": chat_of(row["channel"], row["place"]), "me": not row["from_me"], "t": row["text"], "at": row["at"], "key": row["message"]}
            files = [{"name": file["name"], "type": file["type"]} for file in files_in(row["channel"], row["raw"])]
            said[row["message"]] = {**line, "files": files} if files else line
    return [*said.values()]


def chats(bot_dir):
    """Every chat: how it began, its last line."""
    found = {}
    for row in ask_log(bot_dir, f"SELECT channel, place, MIN(CASE WHEN from_me THEN NULL ELSE id END) AS first, MAX(id) AS last FROM gw_events WHERE {IN_CHAT} GROUP BY channel, place"):
        lines = {line["id"]: line for line in ask_log(bot_dir, "SELECT id, at, text, from_me FROM gw_events WHERE id IN (?, ?)", row["first"], row["last"])}
        last, chat = lines[row["last"]], chat_of(row["channel"], row["place"])
        if chat not in found or found[chat]["n"] < last["id"]:
            found[chat] = {"id": chat, "n": last["id"], "at": last["at"], "last": last["text"][:160], "me": not last["from_me"], "first": lines[row["first"]]["text"][:160] if row["first"] else ""}
    return sorted(found.values(), key=lambda chat: -chat["at"])


def find_said(bot_dir, words):
    """The newest lines with all of these words."""
    words = [word.replace("%", "").replace("_", "") for word in str(words).split()[:6]]
    if not any(words):
        return []
    rows = ask_log(bot_dir, f"SELECT id, at, text, channel, place FROM gw_events WHERE {IN_CHAT} AND {' AND '.join('text LIKE ?' for _ in words)} ORDER BY id DESC LIMIT 40",
                   *(f"%{word}%" for word in words))
    return [{"n": row["id"], "c": chat_of(row["channel"], row["place"]), "at": row["at"], "t": row["text"][:400]} for row in rows]


DOING = [(re.compile(pattern), words) for pattern, words in (
    (r"jh act propose", "Getting it ready for your yes"), (r"jh act (start|done)", "Sending what you approved"), (r"jh resume|pdftoppm", "Making the PDF"),
    (r"jh claims", "Checking every claim against your CV"), (r"jh contact|social_people|people_search", "Looking at who you know"), (r"jh (vet|judge|score)", "Checking a job"),
    (r"jh (list|show|scan)", "Going through the jobs"), (r"ws (jobs|call jobs)|jobs_search", "Searching the job boards"), (r"ws browse|call browser", "Using the browser"),
    (r"ws (fetch|read)|fetch_page", "Reading a web page"), (r"\bws\b", "Looking things up"), (r"gws gmail", "Looking through your email"), (r"gws calendar", "Looking at your calendar"),
    (r"\bjh\b", "Checking my notes"))]
TOOLS = {"read": "Reading", "grep": "Reading", "find": "Reading", "write": "Writing", "edit": "Writing", "task": "Giving a helper a job", "send": "Answering", "screen": "Looking at the screen"}


def step_of(name, args):
    """One thing the bot does, for the person: {"t": in a few words, "d": the site, file or search it is about}."""
    text = args if isinstance(args, str) else json.dumps(args, ensure_ascii=False)
    words = next((words for pattern, words in DOING if pattern.search(text)), "") if name in ("bash", "codemode", "screen") else TOOLS.get(name, "")
    about = re.search(r"https?://(?:www\.)?([\w.-]+)", text) or re.search(r'"path": ?"(?:[^"]*/)?([^"/]+)"', text)
    if name == "task":
        about = re.search(r'"title": ?"([^"]{3,80})', text)
    return {"t": words or "Working on it", "d": about[1][:80] if about else ""}


def working_in(bot_dir):
    """The chats the bot is working for now."""
    return sorted({chat_of(row["place"].partition(":")[0], row["place"].partition(":")[2].lstrip("#@")) for row in ask_log(bot_dir, "SELECT DISTINCT place FROM bot_working")})


def main_is_busy(bot_dir):
    return bool(ask_log(bot_dir, "SELECT 1 FROM pi_tasks WHERE conversation_id = 1 AND status != 'terminal' AND kind IN ('pi.tool', 'pi.generation') LIMIT 1"))


def newest_line(bot_dir):
    rows = ask_log(bot_dir, "SELECT MAX(id) AS id FROM gw_events")
    return (rows[0]["id"] or 0,) if rows else (0,)


def doing(bot_dir):
    """{"chats": where the bot is working now, "doing": its step in a few words}, from the engine's own tables. The words are a
    courtesy: when a new version of Pots keeps them differently, there are none."""
    try:
        places = working_in(bot_dir)
        busy = ask_log(bot_dir, "SELECT conversation_id FROM pi_tasks WHERE status != 'terminal' AND kind IN ('pi.tool', 'pi.generation') ORDER BY id DESC LIMIT 1")
        step = ""
        if busy:
            entries = ask_log(bot_dir, "SELECT record FROM pi_entries WHERE conversation_id = ? ORDER BY id DESC LIMIT 6", busy[0]["conversation_id"])
            calls = (part for entry in entries for message in json.loads(entry["record"]).get("model") or [] if message.get("role") == "assistant" and isinstance(message.get("content"), list)
                     for part in message["content"] if part.get("type") == "toolCall")
            call = next(calls, None)
            step = step_of(call["name"], call.get("arguments"))["t"] if call else "Thinking"
        return {"chats": places, "doing": step}
    except (sqlite3.Error, ValueError, KeyError, TypeError, AttributeError):
        return {"chats": [], "doing": ""}


def written_by_bot(home):
    """Changes when the bot has changed a document since the app last read it: its file is newer than its history."""
    files = [*(home / "profile" / "resume").glob("[!.]*.json"), *(home / "out").glob("*/[!.]*.json"), *(home / "out").glob("*/[!.]*.md")]
    newer = []
    for path in files:
        kept = past_file(path)
        if kept.exists() and path.stat().st_mtime_ns > kept.stat().st_mtime_ns:
            newer.append(f"{path.name}{path.stat().st_mtime_ns}")
    return hashlib.sha256("".join(sorted(newer)).encode()).hexdigest()[:12] if newer else ""
