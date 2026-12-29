"""Vetting: read a job's whole posting (and the company's own posting), check it is open, look up the employer's
rating, and keep every score current. A job may be suggested only when `missing` is empty (score.missing).

Each `ws` call runs before the database write it feeds, so a slow page never holds the write lock."""

import hashlib
import json
import re
import time
from datetime import timedelta
from urllib.parse import urlsplit

from jh import jobs_store as store
from jh import prefs as preferences
from jh import ratings, score, sources, synonyms, tally, wsparse
from jh.shared import open_db
from jh.timeutil import iso, parse

READ_SECONDS, FOLLOW_SECONDS = 100, 200  # the most one page, and the search for a company's own posting, may take
NEAR_BAR = 8              # fit points under the bar at which a job still gets the full check: the rating may lift it
STRONG = 8                # points over the bar from which the company's own posting is looked for
POST_DAYS = 14            # a LinkedIn post counts as open this long
RATING_DAYS = 90          # look a company's rating up again after this many days
# A company named like this is a recruiting agency or hides the employer; the agent can correct it (jh company set).
AGENCY_NAME = re.compile(r"staffing|recruit|talent solutions|placements?\b|manpower|hiring for|careers\b|\bhr\b",
                         re.IGNORECASE)
JOB_FILLS = ("location", "exp_text", "posted_at", "comp_text", "comp_min", "comp_max", "comp_currency")


def job_with_company(conn, job_id):
    return next(iter(jobs_with_company(conn, "j.id = ?", (job_id,))))


# what a list of jobs needs of each: never its description, only how long it is (`words`; 0 for a posting that was not read)
BRIEF = ", ".join(f"j.{column}" for column in ("id", "company_id", "canonical_url", "title", "location", "remote", "comp_text", "comp_max", "comp_currency", "exp_text", "posted_at", "first_seen", "sources", "freshness",
                                               "verified_at", "verified_where", "fit", "ghost", "reasons", "status", "label", "employer_url", "vetted_at", "work_fit", "goal_fit", "judged_at")) + ", IIF(j.vetted_at IS NULL, 0, COALESCE(LENGTH(j.description), 0)) AS words"


def jobs_with_company(conn, where, params=(), brief=False):
    """Jobs as dicts, each with its company's columns as company_* and every review source's rating. `brief`: without the ratings,
    and with no more than a list shows (BRIEF)."""
    rows = conn.execute(
        f"""SELECT {BRIEF if brief else "j.*"}, c.name AS company, c.tier AS company_tier, c.never AS company_never, c.employer_type, c.rating AS company_rating,
                  c.rating_reviews AS company_reviews, c.culture AS company_culture, c.outlook AS company_outlook,
                  c.rated_at AS company_rated_at, c.intel_at AS company_intel_at, c.intel_note AS company_intel
           FROM jobs j LEFT JOIN companies c ON c.id = j.company_id WHERE {where}""",
        params,
    ).fetchall()
    if brief:
        return [dict(row) for row in rows]
    ratings_of = {}
    few = f"WHERE company_id IN ({', '.join(str(int(row['company_id'] or 0)) for row in rows)})" if len(rows) < 50 else ""
    for found in conn.execute(f"SELECT * FROM company_ratings {few} ORDER BY source"):
        ratings_of.setdefault(found["company_id"], []).append(dict(found))
    return [{**dict(row), "company_ratings": ratings_of.get(row["company_id"], [])} for row in rows]


def score_job(conn, job_id, search, now, groups):
    """Store fit, ghost and their reasons for one job. Returns the job with those values."""
    job = job_with_company(conn, job_id)
    if job["comp_max"] is None:
        job.update(wsparse.parse_pay(job["comp_text"]))
    fit_score, fit_reasons = score.fit(job, search, now, groups)
    ghost_score, ghost_reasons = score.ghost(job, now)
    reasons = json.dumps({"fit": fit_reasons, "ghost": ghost_reasons})
    store.update_row(conn, "jobs", job_id, {"fit": fit_score, "ghost": ghost_score, "reasons": reasons})
    return {**job, "fit": fit_score, "ghost": ghost_score, "reasons": reasons}


def scoring_inputs(home):
    """(search, groups) the scorer uses, from preferences.toml and synonyms.toml."""
    return preferences.scoring(preferences.load(home)), synonyms.load_groups(home)


def rescore_if_changed(home, now):
    """Rescore every job when the preferences or synonyms changed since the last scoring, so no stored score is
    older than the rules it was made with. Returns how many jobs were rescored. Stored a few at a time: it can take a minute, and
    others write meanwhile."""
    search, groups = scoring_inputs(home)
    key = hashlib.sha256(json.dumps([search, groups], sort_keys=True, default=str).encode()).hexdigest()
    with open_db(home) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'scored_with'").fetchone()
        if row is not None and row["value"] == key:
            return 0
        job_ids = [row["id"] for row in conn.execute("SELECT id FROM jobs ORDER BY id")]
        for n, job_id in enumerate(job_ids, start=1):
            score_job(conn, job_id, search, now, groups)
            if n % 25 == 0:
                conn.commit()
                time.sleep(0.1)  # let a concurrent sweep/vet win the write lock between chunks (busy_timeout is finite)
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('scored_with', ?)", (key,))
    return len(job_ids)


def missing(job, now):
    """What the job lacks before it may be suggested: its exclusion first, then score.missing."""
    fit_reasons = json.loads(job["reasons"] or "{}").get("fit", [])
    excluded = [reason for reason in fit_reasons[:1] if reason.startswith("excluded:")]
    return excluded + score.missing(job, now)


def is_post(job):
    """A job that is a person's LinkedIn post: there is no job page to open, the post itself is the posting."""
    parts = urlsplit(job["canonical_url"] or "")
    return (parts.hostname or "").endswith("linkedin.com") and not parts.path.startswith("/jobs/")


def vet_job(home, job_id, now):
    """Everything about one job now: its posting read, the company's own posting looked for, the employees' ratings."""
    result = read_job(home, job_id, now)
    return result if result["freshness"] == "closed" or "tries" in result else {**result, **enrich_job(home, job_id, now, follow=True)}


def read_job(home, job_id, now):
    """Read a job's posting and check it is open, on the page it was found on: seconds. A page that can't be read is noted on the
    job, which then waits its turn again (cmd_vet.due_for_vetting)."""
    with open_db(home) as conn:
        job = job_with_company(conn, job_id)
    if is_post(job):
        return vet_post(home, job, now)
    judged, detail, problem = read_page(job["canonical_url"], now)
    if problem:
        return note_unreadable(home, job, problem, now)
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        store_posting(conn, job, judged, detail, {}, now)
        tally.add(conn, now, read=1)
        scored = score_job(conn, job_id, search, now, groups)
    return {"id": job_id, "freshness": judged["freshness"], "where": judged["where"], "reason": judged["reason"], "employer_url": None, "rating": None, "fit": scored["fit"]}


def read_page(url, now):
    """(whether it is open, what the page says or None, why it could not be read or "")."""
    code, output, problem = sources.run_command(sources.ws_command("jobs", "--url", url), READ_SECONDS)
    judged = wsparse.judge_posting(output or problem, code, url)
    detail = wsparse.parse_detail(output, now) if code == 0 else None
    if judged["freshness"] == "closed" or (detail and detail["description"]):
        return judged, detail, ""
    return judged, None, problem.strip() or (output.strip()[-300:] if code else "") or judged["reason"]


def enrich_job(home, job_id, now, follow=None):
    """What takes minutes and only a job near the fit bar is worth: the ratings of its employer, and for a strong one (or `follow`)
    the company's own posting."""
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        job = job_with_company(conn, job_id)
    found = {}
    rating = rate_company(home, job, now) if job["company_id"] else None
    if follow or (follow is None and wants_following(job, search)):
        judged = wsparse.verdict(job["freshness"], "", job["verified_where"])
        judged, own = find_own_posting(home, job_id, judged, now)
        found = {"freshness": judged["freshness"], "where": judged["where"], "employer_url": own.get("url"), **({"reason": judged["reason"]} if judged["reason"] else {})}
    with open_db(home) as conn:
        scored = score_job(conn, job_id, search, now, groups)
    return {"id": job_id, **found, "rating": rating, "fit": scored["fit"]}


def wants_following(job, search):
    return job["followed_at"] is None and job["verified_where"] == "board" and (job["fit"] or 0) >= search["fit_bar"] + STRONG


def find_own_posting(home, job_id, judged, now):
    """(judged, own): the company's own posting of a job found on a board, stored when there is one."""
    with open_db(home) as conn:
        job = job_with_company(conn, job_id)
    url = job["canonical_url"]
    if wsparse.on_ats_host(url) or is_post(job):
        return judged, {}
    with open_db(home) as conn:
        store.update_row(conn, "jobs", job_id, {"followed_at": iso(now)})
    code, output, _ = sources.run_command(sources.ws_command("jobs", "--url", url, "--follow"), FOLLOW_SECONDS)
    if code != 0:
        return judged, {}
    detail = wsparse.parse_detail(output, now)
    found, own = wsparse.judge_posting(output, code, url), detail["own"] or {}
    if own.get("status") == "unread":  # found on a site with no API: read the page itself
        found, own = read_own_page(own, found)
    if found["freshness"] == "unverified":  # the board's page was open a moment ago: that still stands
        found = {**judged, "where": judged["where"] or found["where"]}
    with open_db(home) as conn:
        store_posting(conn, job, found, detail, own, now)
    return found, own


def vet_post(home, job, now):
    """A post counts as open for a while after it was found, and as gone after that."""
    fresh = now - parse(job["posted_at"] or job["first_seen"]) <= timedelta(days=POST_DAYS)
    judged = wsparse.verdict("verified_open" if fresh else "likely_closed", "a LinkedIn post" + ("" if fresh else f", more than {POST_DAYS} days old"), "post")
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        store.update_row(conn, "jobs", job["id"], {"vetted_at": iso(now), "freshness": judged["freshness"], "verified_at": iso(now), "verified_where": "post"})
        tally.add(conn, now, read=1)
        scored = score_job(conn, job["id"], search, now, groups)
    return {"id": job["id"], "freshness": judged["freshness"], "where": "post", "reason": judged["reason"], "employer_url": None, "rating": None, "fit": scored["fit"]}


def note_unreadable(home, job, problem, now):
    with open_db(home) as conn:
        store.update_row(conn, "jobs", job["id"], {"vet_tries": job["vet_tries"] + 1, "vet_tried_at": iso(now), "vet_problem": problem[:300]})
        tally.add(conn, now, unreadable=1)
    return {"id": job["id"], "freshness": "unverified", "where": None, "reason": problem[:300], "employer_url": None, "rating": None, "fit": job["fit"], "tries": job["vet_tries"] + 1}


def read_own_page(own, judged):
    """Read a company posting that is not on an applicant system with an API; it counts when its page has content."""
    code, text, _ = sources.run_command(sources.ws_command("fetch", own["url"]))
    page = wsparse.judge_posting(text, code, own["url"])
    if code == 0 and page["freshness"] == "closed":
        return page, own
    if code == 0 and len(text) >= wsparse.BOARD_MIN_CHARS:
        found = {**own, "status": "found", "description": text.strip()}
        return wsparse.verdict("verified_open", f"the company's own page has the posting: {own['url']}", "employer"), found
    return judged, own


def store_posting(conn, job, judged, detail, own, now):
    """Keep what the read found: open or not and where, the longest description, the company's own link, and any
    fact the job did not have yet."""
    changes = {"vetted_at": iso(now), "freshness": judged["freshness"], "verified_at": iso(now),
               "verified_where": judged["where"], "vet_tries": 0, "vet_problem": None}
    if detail is None:  # the site only said that the job is gone
        store.update_row(conn, "jobs", job["id"], changes)
        return
    best = own if own.get("status") == "found" else detail
    description = best.get("description") or detail["description"]
    if len(description) > len(job["description"] or ""):
        changes["description"] = description
    if own.get("url"):
        changes["employer_url"] = own["url"]
    elif judged["where"] == "employer":
        changes["employer_url"] = job["canonical_url"]
    for column in JOB_FILLS:
        value = best.get(column) or detail.get(column)
        if job[column] in (None, "") and value not in (None, ""):
            changes[column] = value
    if not (job["exp_text"] or changes.get("exp_text")):
        changes["exp_text"] = wsparse.years_asked(changes.get("description") or job["description"] or "")
    if job["remote"] is None and (best.get("remote") or detail.get("remote")):
        changes["remote"] = 1
    store.update_row(conn, "jobs", job["id"], changes)
    if job["company_id"] and not job["employer_type"] and AGENCY_NAME.search(job["company"] or ""):
        store.update_row(conn, "companies", job["company_id"], {"employer_type": "staffing"})


def rate_company(home, job, now):
    """Every review source's rating of the employer, looked up when never looked up or older than RATING_DAYS. rated_at
    is stored even when no review site has the company, so it shows as unrated instead of being looked up on every
    job. A source the agent marked wrong stays marked when it is fetched again."""
    with open_db(home) as conn:
        company = store.get_row(conn, "companies", job["company_id"], "company")
    if company["rated_at"] and now - parse(company["rated_at"]) < timedelta(days=RATING_DAYS):
        return {"rating": company["rating"], "reviews": company["rating_reviews"], "cached": True}
    code, output, _ = sources.run_command(sources.ws_command("reviews", "employer", company["name"]))
    if code != 0:
        return {"rating": None, "error": f"ws exited {code}"}
    search = preferences.scoring(preferences.load(home))
    with open_db(home) as conn:
        for found in wsparse.parse_reviews(output, company["name"]):
            save_rating(conn, company["id"], {**found, "breakdown": json.dumps(found["breakdown"])}, now)
        combined = refresh_company_rating(conn, company["id"], search, now)
    return {**combined, "cached": False}


def save_rating(conn, company_id, found, now):
    """Insert or update one source's rating of a company; the agent's `wrong` mark and note are kept."""
    fields = {key: found.get(key) for key in ("rating", "reviews", "breakdown", "about", "url")}
    conn.execute(
        f"""INSERT INTO company_ratings (company_id, source, {', '.join(fields)}, fetched_at)
            VALUES (?, ?, {', '.join('?' for _ in fields)}, ?)
            ON CONFLICT (company_id, source) DO UPDATE SET
            {', '.join(f'{key} = excluded.{key}' for key in fields)}, fetched_at = excluded.fetched_at""",
        (company_id, found["source"], *fields.values(), iso(now)),
    )


def refresh_company_rating(conn, company_id, search, now):
    """Store the company's combined rating (not narrowed to any one job) for lists and the person; jobs are scored
    from the sources themselves (score.company_part)."""
    rows = [dict(row) for row in conn.execute("SELECT * FROM company_ratings WHERE company_id = ?", (company_id,))]
    combined = ratings.composite(rows, {}, search["rating_prior"], search["rating_strength"])
    usable = [row for row in rows if row["rating"] is not None and row["reviews"] and not row["wrong"]]
    values = {"rating": round(combined[0], 2) if combined else None,
              "rating_reviews": sum(row["reviews"] for row in usable) or None,
              "rating_source": ", ".join(row["source"] for row in usable) or "no review site has it",
              "rated_at": iso(now), "updated_at": iso(now)}
    store.update_row(conn, "companies", company_id, values)
    return {"rating": values["rating"], "reviews": values["rating_reviews"], "sources": values["rating_source"]}


JUDGMENT_GAPS = ("the company judged", "the job judged")
LIVE_STATUSES = ("new", "shortlisted", "applying")


def jobs_with_gaps(home, now, job_id=None, brief=False, least=None):
    """Live jobs (or one job) as dicts with `missing`: what each lacks before it may be suggested. `brief`: see BRIEF; `least`: the
    lowest fit wanted."""
    where = "j.id = ?" if job_id is not None else \
        f"j.status IN ({', '.join('?' for _ in LIVE_STATUSES)}) AND j.freshness IS NOT 'closed'"
    params = (job_id,) if job_id is not None else LIVE_STATUSES
    if least is not None:
        where, params = f"{where} AND j.fit >= ?", (*params, least)
    with open_db(home) as conn:
        jobs = jobs_with_company(conn, where, params, brief)
    return [{**job, "missing": missing(job, now)} for job in jobs]


def only_judgment_missing(job):
    return bool(job["missing"]) and all(gap.startswith(JUDGMENT_GAPS) for gap in job["missing"])


def summary(job):
    """The line a skill shows the person: what, where, how good, and on what evidence."""
    keys = ("id", "title", "company", "location", "fit", "ghost", "status", "freshness", "missing")
    return {**{key: job.get(key) for key in keys}, "where": job["verified_where"], "rating": job["company_rating"],
            "reviews": job["company_reviews"], "url": job["canonical_url"], "employer_url": job["employer_url"]}
