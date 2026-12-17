"""`jh alerts`: the job-alert mails of the last few days, as `ws jobs` text for a script source (or --json).

Read only: it never marks, moves or deletes mail. Skipped mails are listed on stderr (text) or in "skipped" (--json)."""

import sys

from jh import mailalerts
from jh.shared import UsageError


def cmd_alerts(args):
    if args.days < 1:
        raise UsageError("--days must be at least 1")
    messages = mailalerts.fetch_messages(args.days)
    jobs, skipped = [], []
    for message in messages:
        found, reason = mailalerts.read_message(message)
        jobs.extend({**item, "message_id": message["id"]} for item in found)
        if reason is not None:
            skipped.append({"message_id": message["id"], "from": message["from"],
                            "subject": message["subject"], "reason": reason})
    if args.json:
        return {"messages": len(messages), "jobs": jobs, "skipped": skipped}
    for item in skipped:
        print(f"jh alerts: skipped {item['message_id']}: {item['reason']}", file=sys.stderr)
    print(mailalerts.ws_text(jobs))
    sys.exit(0)


def register(commands, common):
    alerts = commands.add_parser("alerts", parents=[common], help="job-alert emails from Gmail, as ws-format job text")
    alerts.add_argument("--days", type=int, default=3, help="mail from the last N days (default 3)")
    alerts.set_defaults(handler=cmd_alerts)
