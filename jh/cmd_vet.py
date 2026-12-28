"""`jh vet`, `jh judge` and `jh set`: read and check jobs, record the agent's judgments, correct a job's facts.

A job may be suggested to the person only when nothing is missing (`jh list --ready`): the whole posting read, open
in the last 72 hours (at the employer when it has a posting of its own), the company rated, and both judged."""

import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

from jh import jobs_store as store
from jh import prefs as preferences
from jh import score, tally
from jh.cmd_scan import acquire_scan_lock, send_wake
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, parse, utc_now
from jh.vetting import (
    NEAR_BAR,
    enrich_job,
    jobs_with_company,
    read_job,
    wants_following,
    jobs_with_gaps,
    only_judgment_missing,
    rescore_if_changed,
    score_job,
    scoring_inputs,
    vet_job,
)

JUDGMENT = range(6)
RETRY_DAYS = (1, 3, 7, 14)  # a page that could not be read is tried again after these many days, then given up
RECHECK_AHEAD = 24          # hours before an open check runs out at which it is renewed
ONE_BY_ONE = "naukri.com"      # read in the one signed-in browser, about ten seconds each: several at once only time out in the queue
JOB_SETTABLE = ("title", "location", "country", "remote", "remote_scope", "comp_text", "comp_min", "comp_max",
                "comp_currency", "exp_text", "posted_at", "employer_url")


def cmd_vet(args):
    if (args.job_id is None) == (args.due is None):
        raise UsageError("give exactly one of JOB_ID or --due N")
    home = require_workspace(args)
    now = utc_now()
    rescore_if_changed(home, now)
    if args.job_id is not None:
        with open_db(home) as conn:
            store.get_row(conn, "jobs", args.job_id, "job")
        return vet_job(home, args.job_id, now)
    lock = acquire_scan_lock(home, "vet.lock")
    if lock is None:
        return {"skipped": "another run is reading already"}
    until = time.monotonic() + args.minutes * 60

    failed = []

    def one(work, job_id):
        if time.monotonic() >= until:
            return None
        try:
            return work(home, job_id, now)
        except Exception as error:  # one job must never end the run for the others
            failed.append(f"job {job_id}: {type(error).__name__}: {error}"[:200])
            return None

    def line(work, job_ids, workers):
        with ThreadPoolExecutor(workers) as pool:
            return [result for result in pool.map(lambda job_id: one(work, job_id), job_ids) if result]

    # lines side by side: the quick one reads postings, another those that need the browser, the slow one looks up employers
    slow = max(1, args.workers // 3)
    quick, in_browser = by_reader(home, due_for_vetting(home, args.due, now))
    with ThreadPoolExecutor(2) as beside:
        enriching = beside.submit(line, enrich_job, due_for_enriching(home, args.due), slow)
        browsing = beside.submit(line, read_job, in_browser, 1)
        results = line(read_job, quick, args.workers - slow or 1)
        results += browsing.result()
        enriched = enriching.result()
    enriched += line(enrich_job, due_for_enriching(home, args.due), args.workers)  # what was read just now
    if len(failed) > len(results) + len(enriched):  # not one odd page: something is broken, and the routine must show it
        raise RuntimeError(f"{len(failed)} jobs failed, first {failed[0]}")
    report = {"vetted": len(results), "unreadable": sum("tries" in result for result in results), "enriched": len(enriched), "failed": failed[:20], "results": results}
    if args.wake_if:
        fit_bar = preferences.load(home)["search"]["fit_bar"]
        waiting = [job for job in jobs_with_gaps(home, now) if only_judgment_missing(job) and job["fit"] >= fit_bar]
        report["awaiting_judgment"] = len(waiting)
        if len(waiting) >= args.wake_if:
            send_wake(f"{len(waiting)} jobs read, checked open and rated, waiting for your judgment: jh list --todo")
    return report


def due_for_vetting(home, limit, now):
    """Live jobs never read, best fit first, and read ones whose open check runs out soon; when there are plenty of both, a
    third of the places is for the second kind. A job whose page failed waits longer after each failure, and is given up
    after the last, so that a few broken pages never hold up the rest. Jobs already excluded (fit 0) are left alone."""
    fit_bar = preferences.load(home)["search"]["fit_bar"]
    live = "status IN ('new', 'shortlisted', 'applying') AND freshness IS NOT 'closed' AND (fit IS NULL OR fit > 0)"
    with open_db(home) as conn:
        rows = conn.execute(f"SELECT id, fit, vetted_at, verified_at, vet_tries, vet_tried_at FROM jobs WHERE {live} ORDER BY fit DESC, id").fetchall()
    rows = [row for row in rows if not row["vet_tries"] or (row["vet_tries"] <= len(RETRY_DAYS) and now - parse(row["vet_tried_at"]) >= timedelta(days=RETRY_DAYS[row["vet_tries"] - 1]))]
    soon = now - timedelta(hours=score.READY_HOURS - RECHECK_AHEAD)
    unread = [row["id"] for row in rows if row["vetted_at"] is None]
    stale = [row["id"] for row in rows if row["vetted_at"] and (row["fit"] or 0) >= fit_bar - NEAR_BAR and (row["verified_at"] is None or parse(row["verified_at"]) < soon)]
    again = min(len(stale), max(limit // 3, limit - len(unread)))
    return [*unread[:limit - again], *stale[:again]]


def by_reader(home, job_ids):
    """(quick, in_browser): the same jobs in the same order, those of ONE_BY_ONE apart."""
    with open_db(home) as conn:
        browser = {row["id"] for row in conn.execute("SELECT id FROM jobs WHERE canonical_url LIKE ?", (f"%{ONE_BY_ONE}/%",))}
    return [id for id in job_ids if id not in browser], [id for id in job_ids if id in browser]


def due_for_enriching(home, limit):
    """Read, open jobs near the fit bar whose employer was never looked up, or strong ones whose own posting was not looked for."""
    search, _ = scoring_inputs(home)
    with open_db(home) as conn:
        jobs = jobs_with_company(conn, "j.status IN ('new', 'shortlisted', 'applying') AND j.vetted_at IS NOT NULL AND j.freshness = 'verified_open' AND j.fit >= ? AND j.company_id IS NOT NULL", (search["fit_bar"] - NEAR_BAR,))
    waiting = [job for job in jobs if job["company_rated_at"] is None or wants_following(job, search)]
    return [job["id"] for job in sorted(waiting, key=lambda job: -job["fit"])[:limit]]


def cmd_judge(args):
    home = require_workspace(args)
    now = utc_now()
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        job = store.get_row(conn, "jobs", args.id, "job")
        store.update_row(conn, "jobs", job["id"], {"work_fit": args.work, "goal_fit": args.goals,
                                                   "judge_note": args.note, "judged_at": iso(now)})
        tally.add(conn, now, judged=1)
        scored = score_job(conn, job["id"], search, now, groups)
    return {"id": job["id"], "work_fit": args.work, "goal_fit": args.goals, "fit": scored["fit"]}


def cmd_set(args):
    changes = parse_job_pairs(args.pairs)
    home = require_workspace(args)
    now = utc_now()
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        job = store.get_row(conn, "jobs", args.id, "job")
        store.update_row(conn, "jobs", job["id"], changes)
        scored = score_job(conn, job["id"], search, now, groups)
    return {"id": job["id"], "updated": sorted(changes), "fit": scored["fit"]}


def parse_job_pairs(pairs):
    changes = {}
    for pair in pairs:
        key, separator, value = pair.partition("=")
        if not separator or key not in JOB_SETTABLE:
            raise UsageError(f"expected KEY=VALUE with KEY one of {', '.join(JOB_SETTABLE)}; got {pair!r}")
        changes[key] = typed_job_value(key, value)
    return changes


def typed_job_value(key, value):
    if value == "":
        return None
    if key == "remote":
        if value not in ("0", "1"):
            raise UsageError("remote is 0 or 1")
        return int(value)
    if key in ("comp_min", "comp_max"):
        try:
            return float(value)
        except ValueError as error:
            raise UsageError(f"{key} must be a number, got {value!r}") from error
    if key == "posted_at":
        return store.parse_stamp(value)
    if key == "country":
        return value.upper()
    return value


def register(commands, common):
    vet = commands.add_parser("vet", parents=[common], help="read whole postings, check they are open, rate companies")
    vet.add_argument("job_id", nargs="?", type=int)
    vet.add_argument("--due", type=int, metavar="N", help="the N live jobs most in need of vetting")
    vet.add_argument("--workers", type=int, default=4, metavar="N", help="with --due: pages read at a time (default 4)")
    vet.add_argument("--minutes", type=float, default=100, help="with --due: stop starting new ones after this long")
    vet.add_argument("--wake-if", type=int, metavar="N", help="with --due: wake the bot if N or more jobs await judgment")
    vet.set_defaults(handler=cmd_vet)

    judge = commands.add_parser("judge", parents=[common], help="record the agent's judgment of a job (0-5 each)")
    judge.add_argument("id", type=int)
    judge.add_argument("--work", type=int, choices=JUDGMENT, required=True, help="the work against what the person wants")
    judge.add_argument("--goals", type=int, choices=JUDGMENT, required=True, help="how far it moves them toward their goals")
    judge.add_argument("--note", help="one line: why")
    judge.set_defaults(handler=cmd_judge)

    setter = commands.add_parser("set", parents=[common], help="correct a job's facts; the job is rescored")
    setter.add_argument("id", type=int)
    setter.add_argument("pairs", nargs="+", metavar="KEY=VALUE")
    setter.set_defaults(handler=cmd_set)
