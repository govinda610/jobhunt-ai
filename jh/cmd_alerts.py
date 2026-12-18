"""`jh alerts`: the job-alert mails of the last few days, as `ws jobs` text for a script source (or --json).

Mail is read only: it is never marked, moved or deleted. What each mail gave is cached in profile/alerts.state.json, so a
mail is read from Gmail once and later runs print its jobs from the cache (a scan that died still gets them).
--again reads everything from Gmail and leaves the cache alone. Skipped mails are listed on
stderr (text) or in "skipped" (--json)."""

import sys

from jh import mailalerts, timeutil
from jh.shared import UsageError, require_workspace


def cmd_alerts(args):
    if args.days < 1:
        raise UsageError("--days must be at least 1")
    home = require_workspace(args)
    state = mailalerts.load_state(home)
    cache = {} if args.again else state["messages"]
    ids = mailalerts.window_ids(args.days)
    fresh = {message["id"]: summarize(message) for message in mailalerts.fetch_messages([i for i in ids if i not in cache])}
    jobs, recruiters, skipped = [], [], []
    for message_id in ids:
        entry = fresh.get(message_id) or cache[message_id]
        jobs.extend({**item, "message_id": message_id} for item in entry["jobs"])
        if entry["recruiter"] is not None:
            recruiters.append({"message_id": message_id, "recruiter": entry["recruiter"]})
        if entry["skipped"] is not None:
            skipped.append({"message_id": message_id, **entry["skipped"]})
    if not args.again:
        mailalerts.record_run(home, state, fresh, timeutil.utc_now())
    if args.json:
        return {"messages": len(ids), "read": len(fresh), "jobs": jobs, "recruiters": recruiters, "skipped": skipped}
    for item in skipped:
        print(f"jh alerts: skipped {item['message_id']}: {item['reason']}", file=sys.stderr)
    print(mailalerts.ws_text(jobs))
    sys.exit(0)


def summarize(message):
    """What a mail gave, as kept in the cache: its jobs, its recruiter, and why it was skipped (None when it wasn't)."""
    found, recruiter, reason = mailalerts.read_message(message)
    skipped = None if reason is None else {"from": message["from"], "subject": message["subject"], "reason": reason}
    return {"jobs": found, "recruiter": recruiter, "skipped": skipped}


def register(commands, common):
    alerts = commands.add_parser("alerts", parents=[common], help="new job-alert emails from Gmail, as ws-format job text")
    alerts.add_argument("--days", type=int, default=3, help="mail from the last N days (default 3)")
    alerts.add_argument("--again", action="store_true", help="read every alert mail again; leaves the state alone")
    alerts.set_defaults(handler=cmd_alerts)
