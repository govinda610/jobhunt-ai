"""`jh vet`, `jh judge` and `jh set`: read and check jobs, record the agent's judgments, correct a job's facts.

A job may be suggested to the person only when nothing is missing (`jh list --ready`): the whole posting read, open
in the last 72 hours (at the employer when it has a posting of its own), the company rated, and both judged."""

from datetime import timedelta

from jh import jobs_store as store
from jh import prefs as preferences
from jh import score
from jh.cmd_scan import send_wake
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now
from jh.vetting import (
    jobs_with_gaps,
    only_judgment_missing,
    rescore_if_changed,
    score_job,
    scoring_inputs,
    vet_job,
)

JUDGMENT = range(6)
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
    results = [vet_job(home, job_id, now) for job_id in due_for_vetting(home, args.due, now)]
    report = {"vetted": len(results), "results": results}
    if args.wake_if:
        fit_bar = preferences.load(home)["search"]["fit_bar"]
        waiting = [job for job in jobs_with_gaps(home, now) if only_judgment_missing(job) and job["fit"] >= fit_bar]
        report["awaiting_judgment"] = len(waiting)
        if len(waiting) >= args.wake_if:
            send_wake(f"{len(waiting)} jobs read, checked open and rated, waiting for your judgment: jh list --todo")
    return report


def due_for_vetting(home, limit, now):
    """Live jobs never vetted, best fit first; then vetted ones whose open check is older than 72 hours. Jobs already
    excluded (fit 0) are left alone."""
    cutoff = iso(now - timedelta(hours=score.READY_HOURS))
    with open_db(home) as conn:
        rows = conn.execute(
            """SELECT id FROM jobs
               WHERE status IN ('new', 'shortlisted', 'applying') AND freshness IS NOT 'closed'
                 AND (fit IS NULL OR fit > 0)
                 AND (vetted_at IS NULL OR verified_at IS NULL OR verified_at < ?)
               ORDER BY vetted_at IS NOT NULL, fit DESC, id LIMIT ?""",
            (cutoff, limit),
        ).fetchall()
    return [row["id"] for row in rows]


def cmd_judge(args):
    home = require_workspace(args)
    now = utc_now()
    search, groups = scoring_inputs(home)
    with open_db(home) as conn:
        job = store.get_row(conn, "jobs", args.id, "job")
        store.update_row(conn, "jobs", job["id"], {"work_fit": args.work, "goal_fit": args.goals,
                                                   "judge_note": args.note, "judged_at": iso(now)})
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
