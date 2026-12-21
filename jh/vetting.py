"""Vetting: read a job's whole posting (and the company's own posting), check it is open, look up the employer's
rating, and keep every score current. A job may be suggested only when `missing` is empty (score.missing).

Each `ws` call runs before the database write it feeds, so a slow page never holds the write lock."""

import hashlib
import json
import re
from datetime import timedelta

from jh import jobs_store as store
from jh import prefs as preferences
from jh import ratings, score, sources, synonyms, wsparse
from jh.shared import open_db
from jh.timeutil import iso, parse

RATING_DAYS = 90          # look a company's rating up again after this many days
# A company named like this is a recruiting agency or hides the employer; the agent can correct it (jh company set).
AGENCY_NAME = re.compile(r"staffing|recruit|talent solutions|placements?\b|manpower|hiring for|careers\b|\bhr\b",
                         re.IGNORECASE)
JOB_FILLS = ("location", "exp_text", "posted_at", "comp_text", "comp_min", "comp_max", "comp_currency")


def job_with_company(conn, job_id):
    row = conn.execute(
        """SELECT j.*, c.name AS company, c.tier AS company_tier, c.employer_type, c.rating AS company_rating,
                  c.rating_reviews AS company_reviews, c.culture AS company_culture, c.outlook AS company_outlook,
                  c.rated_at AS company_rated_at
           FROM jobs j LEFT JOIN companies c ON c.id = j.company_id WHERE j.id = ?""",
        (job_id,),
    ).fetchone()
    job = dict(row)
    job["company_ratings"] = [dict(found) for found in conn.execute(
        "SELECT * FROM company_ratings WHERE company_id = ? ORDER BY source", (job["company_id"],))]
    return job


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
    older than the rules it was made with. Returns how many jobs were rescored."""
    search, groups = scoring_inputs(home)
    key = hashlib.sha256(json.dumps([search, groups], sort_keys=True, default=str).encode()).hexdigest()
    with open_db(home) as conn:
        row = conn.execute("SELECT value FROM meta WHERE key = 'scored_with'").fetchone()
        if row is not None and row["value"] == key:
            return 0
        job_ids = [row["id"] for row in conn.execute("SELECT id FROM jobs ORDER BY id")]
        for job_id in job_ids:
            score_job(conn, job_id, search, now, groups)
        conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('scored_with', ?)", (key,))
    return len(job_ids)


def missing(job, now):
    """What the job lacks before it may be suggested: its exclusion first, then score.missing."""
    fit_reasons = json.loads(job["reasons"] or "{}").get("fit", [])
    excluded = [reason for reason in fit_reasons[:1] if reason.startswith("excluded:")]
    return excluded + score.missing(job, now)


def vet_job(home, job_id, now):
    """Read the whole posting and the company's own posting, check it is open, and rate the company. A failed read
    stores nothing about the posting. Returns what was found."""
    with open_db(home) as conn:
        job = job_with_company(conn, job_id)
    url = job["canonical_url"]
    code, output, _ = sources.run_command(sources.ws_command("jobs", "--url", url, "--follow"))
    judged = wsparse.judge_posting(output, code, url)
    detail = wsparse.parse_detail(output, now) if code == 0 else None
    own = (detail or {}).get("own") or {}
    if own.get("status") == "unread":  # found on a site with no API: read the page itself
        judged, own = read_own_page(own, judged)
    with open_db(home) as conn:
        if detail is not None:
            store_posting(conn, job, judged, detail, own, now)
    rating = rate_company(home, job, now) if job["company_id"] else None
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        scored = score_job(conn, job_id, search, now, groups)
    return {"id": job_id, "freshness": judged["freshness"], "where": judged["where"], "reason": judged["reason"],
            "employer_url": own.get("url"), "rating": rating, "fit": scored["fit"]}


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
    best = own if own.get("status") == "found" else detail
    changes = {"vetted_at": iso(now), "freshness": judged["freshness"], "verified_at": iso(now),
               "verified_where": judged["where"]}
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


def jobs_with_gaps(home, now, job_id=None):
    """Live jobs (or one job) as dicts with `missing`: what each lacks before it may be suggested."""
    where = "j.id = ?" if job_id is not None else \
        f"j.status IN ({', '.join('?' for _ in LIVE_STATUSES)}) AND j.freshness IS NOT 'closed'"
    params = (job_id,) if job_id is not None else LIVE_STATUSES
    with open_db(home) as conn:
        ids = [row["id"] for row in conn.execute(f"SELECT j.id FROM jobs j WHERE {where}", params)]
        jobs = [job_with_company(conn, found) for found in ids]
    return [{**job, "missing": missing(job, now)} for job in jobs]


def only_judgment_missing(job):
    return bool(job["missing"]) and all(gap.startswith(JUDGMENT_GAPS) for gap in job["missing"])


def summary(job):
    """The line a skill shows the person: what, where, how good, and on what evidence."""
    keys = ("id", "title", "company", "location", "fit", "ghost", "status", "freshness", "missing")
    return {**{key: job.get(key) for key in keys}, "where": job["verified_where"], "rating": job["company_rating"],
            "reviews": job["company_reviews"], "url": job["canonical_url"], "employer_url": job["employer_url"]}
