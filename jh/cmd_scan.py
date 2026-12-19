"""`jh scan`, `jh verify` and `jh score`: fetch the sources, store and score new jobs, check that jobs are still open.

Each `ws` call runs outside any database write transaction: a scan or verify opens short transactions per job, so the
bot's own `jh` commands are not blocked while a slow page check is running."""

import fcntl
import json
import os
import shlex
import sys
from collections import Counter
from datetime import timedelta

from jh import act, jobs_store as store, prefs as preferences, score, sources, synonyms, wsparse
from jh.shared import UsageError, emit, open_db, require_workspace
from jh.timeutil import iso, utc_now

SCAN_LOCK = "scan.lock"
DEFAULT_WAKE_COMMAND = "pots wake --from jh-scan --note"
OPEN_RATE_FLOOR = 0.9
DUE_HOURS = 24
FINAL_STAGES = ("accepted", "rejected", "withdrawn", "ghosted")
BAD_FRESHNESS = ("likely_closed", "closed")
STALE_HOURS = 72
STALE_LIMIT = 40
PRUNE_DAYS = 30
PRUNABLE_STATUSES = ("new", "skipped", "archived")
DEAD_FRESHNESS = ("closed", "likely_closed")


def cmd_scan(args):
    home = require_workspace(args)
    lock = acquire_scan_lock(home)
    if lock is None:
        return {"skipped": "already running"}
    with lock:
        return run_scan(home, args.source, args.no_verify, args.dry_run, args.wake_if)


def acquire_scan_lock(home):
    """An exclusive, non-blocking lock on the workspace. None when another scan holds it."""
    handle = open(home / SCAN_LOCK, "a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def run_scan(home, only, no_verify, dry_run, wake_if):
    now = utc_now()
    search = preferences.load(home)["search"]
    state = sources.read_state(home)
    report = {"sources": {}, "failed": [], "above_bar": [], "dry_run": dry_run}
    new_by_source = {}
    for source in scan_sources(home, only):
        name = source["name"]
        run = sources.run_source(source, now)
        error = sources.failure(run, sources.last_found(state, name))
        if error is not None:
            report["failed"].append({"name": name, "error": error})
        elif dry_run:
            report["sources"][name] = {"found": len(run["jobs"])}
        else:
            new_by_source[name] = store_jobs(home, source, run["jobs"])
            report["sources"][name] = {"found": len(run["jobs"]), "new": len(new_by_source[name])}
        if not dry_run:
            sources.record(state, name, run, error, now)
            sources.write_state(home, state)
    if dry_run:
        return report
    cleared = assess_unscored(home, search, verify=not no_verify, now=now)
    cleared_ids = {job["id"] for job in cleared}
    for name, new_ids in new_by_source.items():
        state[name]["kept"] = len(cleared_ids.intersection(new_ids))
    sources.write_state(home, state)
    report["above_bar"] = [report_entry(job) for job in cleared]
    if wake_if and not dry_run and len(report["above_bar"]) >= wake_if:
        wake(report["above_bar"])
    return report


def report_entry(job):
    return {
        "id": job["id"],
        "title": job["title"],
        "company": job["company"],
        "fit": job["fit"],
        "ghost": job["ghost"],
        "url": job["canonical_url"],
    }


def scan_sources(home, only):
    registry = sources.read_sources(home)
    if only is None:
        return [entry for entry in registry if entry["active"]]
    return [sources.find_source(registry, only)]


def store_jobs(home, source, jobs):
    """Upsert the parsed jobs in one short transaction. Returns the ids of the jobs that were new."""
    new_ids = []
    with open_db(home) as conn:
        for job in jobs:
            job_id, created = store.upsert_job(
                conn, job["url"], title=job["title"], company=job["company"] or None,
                source=job["source"] or source["name"], **job_columns(job))
            if created:
                new_ids.append(job_id)
    return new_ids


def job_columns(job):
    """The jobs columns a parsed ws job fills. The skills become the description, which scoring reads."""
    skills = job.get("skills")
    return {
        "location": job.get("location"),
        "remote": job.get("remote"),
        "exp_text": job.get("exp_text"),
        "posted_at": job.get("posted_at"),
        "comp_text": job.get("comp_text"),
        "comp_min": job.get("comp_min"),
        "comp_max": job.get("comp_max"),
        "comp_currency": job.get("comp_currency"),
        "description": ("Skills: " + ", ".join(skills)) if skills else None,
    }


def assess_unscored(home, search, verify, now):
    """Score every unscored job: this scan's new ones, and any a stopped scan stored but never scored. Then check
    the page of each job that clears the bar (a check is slow, so only those) and score it again with the answer.
    Returns the jobs that still clear the bar. Each job is written in its own short transaction."""
    with open_db(home) as conn:
        job_ids = [row["id"] for row in conn.execute("SELECT id FROM jobs WHERE fit IS NULL ORDER BY id")]
    groups = synonyms.load_groups(home)
    candidates = []
    for job_id in job_ids:
        with open_db(home) as conn:
            job = score_job(conn, job_id, search, now, groups)
        if clears_bar(job, search):
            candidates.append(job)
    if not verify:
        return candidates
    cleared = []
    for job in candidates:
        with open_db(home) as conn:
            verify_job(conn, store.get_row(conn, "jobs", job["id"], "job"), now)
            job = score_job(conn, job["id"], search, now, groups)
        if clears_bar(job, search):
            cleared.append(job)
    return cleared


def clears_bar(job, search):
    return (job["fit"] >= search["fit_bar"] and job["ghost"] <= search["ghost_ceiling"]
            and job["freshness"] not in BAD_FRESHNESS)


def wake(above_bar):
    titles = ", ".join(job["title"] for job in above_bar[:3])
    summary = f"{len(above_bar)} new jobs above the bar: {titles}"
    argv = shlex.split(os.environ.get("JH_WAKE_CMD", DEFAULT_WAKE_COMMAND)) + [summary]
    code, _, stderr = sources.run_command(argv)
    if code != 0:
        raise UsageError(f"wake command exited {code}: {stderr.strip()}")


def job_with_company(conn, job_id):
    row = conn.execute(
        """SELECT j.*, c.name AS company, c.tier AS company_tier, c.employer_type
           FROM jobs j LEFT JOIN companies c ON c.id = j.company_id WHERE j.id = ?""",
        (job_id,),
    ).fetchone()
    return dict(row)


def score_job(conn, job_id, search, now, groups):
    """Store fit, ghost and their reasons for one job. Returns the job with those values."""
    job = job_with_company(conn, job_id)
    if job["comp_max"] is None:
        job.update(wsparse.parse_pay(job["comp_text"]))
    fit_score, fit_reasons = score.fit(job, search, now, groups)
    ghost_score, ghost_reasons = score.ghost(job, now)
    reasons = json.dumps({"fit": fit_reasons, "ghost": ghost_reasons})
    store.update_row(conn, "jobs", job_id, {"fit": fit_score, "ghost": ghost_score, "reasons": reasons})
    return {**job, "fit": fit_score, "ghost": ghost_score}


def verify_job_id(home, job_id, now):
    with open_db(home) as conn:
        return verify_job(conn, store.get_row(conn, "jobs", job_id, "job"), now)


def verify_job(conn, job, now):
    """Ask ws whether a job page is still open and store the answer: the posting first, and only when that is unclear
    the slower check that also finds the company's own posting. A failed check stores nothing.
    The ws call comes before any write, so it does not hold the database write lock."""
    url = job["canonical_url"]
    code, output, _ = sources.run_command(sources.ws_command("jobs", "--url", url))  # the posting itself: quick
    freshness, reason = wsparse.judge_freshness(output, code, url)
    if freshness == "unverified":  # unclear: also look for the company's own posting, which takes longer
        code, output, _ = sources.run_command(sources.ws_command("jobs", "--url", url, "--follow"))
        freshness, reason = wsparse.judge_freshness(output, code, url)
    if code == 0:
        store.update_row(conn, "jobs", job["id"], {"freshness": freshness, "verified_at": iso(now)})
        if freshness == "closed" and job["freshness"] != "closed":
            log_closed_application(conn, job, reason)
    return {"id": job["id"], "freshness": freshness, "reason": reason}


def log_closed_application(conn, job, reason):
    application = conn.execute("SELECT stage FROM applications WHERE job_id = ?", (job["id"],)).fetchone()
    if application is not None and application["stage"] not in FINAL_STAGES:
        act.log_event(conn, "job_closed", target=f"job:{job['id']}", summary=f"{job['title']}: {reason}")


def cmd_verify(args):
    chosen = [args.job_id is not None, args.due, args.sample is not None, args.stale]
    if sum(chosen) != 1:
        raise UsageError("give exactly one of JOB_ID, --due, --sample N or --stale")
    home = require_workspace(args)
    now = utc_now()
    if args.job_id is not None:
        return verify_job_id(home, args.job_id, now)
    if args.due:
        return verify_many(home, due_job_ids(home, utc_now()), now)
    if args.stale:
        return verify_many(home, stale_job_ids(home, args.limit, now), now)
    result = verify_sample(home, args.sample, now)
    if result["open_rate"] is not None and result["open_rate"] < OPEN_RATE_FLOOR:
        emit(result, as_json=args.json)
        sys.exit(2)
    return result


def verify_many(home, job_ids, now):
    results = [verify_job_id(home, job_id, now) for job_id in job_ids]
    return {"checked": len(results), "results": results}


def due_job_ids(home, now):
    """Jobs being acted on whose last check is more than a day old, or missing."""
    cutoff = iso(now - timedelta(hours=DUE_HOURS))
    with open_db(home) as conn:
        rows = conn.execute(
            """SELECT id FROM jobs WHERE status IN ('shortlisted', 'applying', 'applied')
               AND (verified_at IS NULL OR verified_at < ?) ORDER BY id""",
            (cutoff,),
        ).fetchall()
    return [row["id"] for row in rows]


def stale_job_ids(home, limit, now):
    """Jobs a person may still see (new or shortlisted, at the fit bar, not closed) and not checked in 72 hours."""
    fit_bar = preferences.load(home)["search"]["fit_bar"]
    cutoff = iso(now - timedelta(hours=STALE_HOURS))
    with open_db(home) as conn:
        rows = conn.execute(
            """SELECT id FROM jobs WHERE status IN ('new', 'shortlisted') AND fit >= ? AND freshness IS NOT 'closed'
               AND (verified_at IS NULL OR verified_at < ?) ORDER BY fit DESC, id LIMIT ?""",
            (fit_bar, cutoff, limit),
        ).fetchall()
    return [row["id"] for row in rows]


def verify_sample(home, count, now):
    """Re-check a random sample of jobs marked open. The weekly health check reads the open rate."""
    with open_db(home) as conn:
        rows = conn.execute(
            "SELECT id FROM jobs WHERE freshness = 'verified_open' ORDER BY RANDOM() LIMIT ?", (count,)
        ).fetchall()
    results = [verify_job_id(home, row["id"], now) for row in rows]
    still_open = sum(1 for result in results if result["freshness"] == "verified_open")
    open_rate = still_open / len(results) if results else None
    return {"checked": len(results), "still_open": still_open, "open_rate": open_rate}


def keep_reason(job, cutoff):
    """Why prune keeps a job, or None when it may delete it."""
    if job["status"] not in PRUNABLE_STATUSES:
        return job["status"]
    if job["application_id"] is not None:
        return "application"
    if job["label"] is not None:
        return "labelled"
    if job["freshness"] in DEAD_FRESHNESS:
        return None
    if job["last_seen"] >= cutoff:
        return "recent"
    return None


def cmd_prune(args):
    home = require_workspace(args)
    cutoff = iso(utc_now() - timedelta(days=args.days))
    kept = Counter()
    doomed = []
    with open_db(home) as conn:
        jobs = conn.execute(
            """SELECT j.id, j.status, j.label, j.freshness, j.last_seen, a.id AS application_id
               FROM jobs j LEFT JOIN applications a ON a.job_id = j.id"""
        ).fetchall()
        for job in jobs:
            reason = keep_reason(job, cutoff)
            if reason is None:
                doomed.append((job["id"],))
            else:
                kept[reason] += 1
        if not args.dry_run:
            conn.executemany("DELETE FROM jobs WHERE id = ?", doomed)
    return {"deleted": len(doomed), "kept_reasons": dict(kept), "dry_run": args.dry_run}


def cmd_score(args):
    if sum([args.job_id is not None, args.unscored, args.all]) != 1:
        raise UsageError("give exactly one of JOB_ID, --unscored or --all")
    home = require_workspace(args)
    search = preferences.load(home)["search"]
    groups = synonyms.load_groups(home)
    now = utc_now()
    with open_db(home) as conn:
        if args.job_id is not None:
            job_ids = [store.get_row(conn, "jobs", args.job_id, "job")["id"]]
        else:
            where = "" if args.all else "WHERE fit IS NULL"
            job_ids = [row["id"] for row in conn.execute(f"SELECT id FROM jobs {where} ORDER BY id")]
        results = [score_job(conn, job_id, search, now, groups) for job_id in job_ids]
    scored = [{"id": job["id"], "fit": job["fit"], "ghost": job["ghost"]} for job in results]
    return {"scored": len(scored), "results": scored}


def register(commands, common):
    scan = commands.add_parser("scan", parents=[common], help="fetch the active sources; store and score new jobs")
    scan.add_argument("--source", metavar="NAME", help="only this source")
    scan.add_argument("--wake-if", type=int, metavar="N", help="wake the bot once if N or more new jobs clear the bar")
    scan.add_argument("--no-verify", action="store_true", help="do not check new jobs are still open")
    scan.add_argument("--dry-run", action="store_true", help="count what would be found; write nothing")
    scan.set_defaults(handler=cmd_scan)

    verify = commands.add_parser("verify", parents=[common], help="check that jobs are still open")
    verify.add_argument("job_id", nargs="?", type=int)
    verify.add_argument("--due", action="store_true", help="jobs being acted on and not checked in a day")
    verify.add_argument("--sample", type=int, metavar="N", help="re-check N jobs marked open; exit 2 below a 0.9 open rate")
    verify.add_argument("--stale", action="store_true", help="jobs still on the person's list, not checked in 72 hours")
    verify.add_argument("--limit", type=int, default=STALE_LIMIT, metavar="N", help="with --stale: at most N jobs (default 40)")
    verify.set_defaults(handler=cmd_verify)

    prune = commands.add_parser("prune", parents=[common], help="delete jobs nobody needs")
    prune.add_argument("--days", type=int, default=PRUNE_DAYS, help="also delete jobs unseen for this many days (default 30)")
    prune.add_argument("--dry-run", action="store_true", help="count what would be deleted; delete nothing")
    prune.set_defaults(handler=cmd_prune)

    score_parser = commands.add_parser("score", parents=[common], help="score one job, or all unscored jobs")
    score_parser.add_argument("job_id", nargs="?", type=int)
    score_parser.add_argument("--unscored", action="store_true")
    score_parser.add_argument("--all", action="store_true", help="rescore every job (after the preferences or synonyms change)")
    score_parser.set_defaults(handler=cmd_score)
