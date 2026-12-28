"""`jh due`: what needs you now or soon. With --wake, one summary wake when anything is due."""

import os
import shlex
import subprocess
from datetime import timedelta

from jh import applications, remote, rounds
from jh import jobs_store as store
from jh.applications import CLOSED, until
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

BRIEF_HOURS = 36  # looked at every evening: the talks of the next day, and a day more for one early the morning after
DEFAULT_WAKE_COMMAND = "pots wake --from jh-due --note"
SUMMARY_WORDS = {
    "follow_ups": ("follow-up", "follow-ups"),
    "assessments": ("assessment", "assessments"),
    "interviews": ("interview", "interviews"),
    "offers": ("offer expiring", "offers expiring"),
    "proposals": ("proposal expiring", "proposals expiring"),
    "people": ("person to get back to", "people to get back to"),
    "overdue_invoices": ("overdue invoice", "overdue invoices"),
}


def application_rows(conn, column, cutoff):
    """Open applications whose `column` date is at or before `cutoff`; overdue ones count too."""
    rows = conn.execute(
        f"""SELECT a.id AS application_id, a.job_id, a.stage, a.{column} AS due_at, j.title, co.name AS company
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            LEFT JOIN companies co ON co.id = j.company_id
            WHERE a.{column} <= ?
            ORDER BY a.{column}""",
        (cutoff,),
    ).fetchall()
    return [dict(row) for row in rows if row["stage"] not in CLOSED]


def proposal_rows(conn, cutoff):
    rows = conn.execute(
        """SELECT id AS event_id, kind, target, summary, expires_at
           FROM events WHERE state = 'proposed' AND expires_at <= ? ORDER BY expires_at""",
        (cutoff,),
    ).fetchall()
    return [dict(row) for row in rows]


def people_rows(conn, cutoff):
    rows = conn.execute("SELECT id AS contact_id, name, next_step, next_at AS due_at FROM contacts WHERE next_at <= ? AND do_not_contact = 0 ORDER BY next_at", (cutoff,)).fetchall()
    return [dict(row) for row in rows]


def invoice_rows(conn, cutoff):
    rows = conn.execute(
        """SELECT id AS gig_id, client, url, invoice_no, amount, currency, due
           FROM gigs WHERE status = 'invoiced' AND due <= ? ORDER BY due""",
        (cutoff,),
    ).fetchall()
    return [dict(row) for row in rows]


def summarize(result):
    parts = []
    for key, (singular, plural) in SUMMARY_WORDS.items():
        count = len(result[key])
        if count:
            parts.append(f"{count} {singular if count == 1 else plural}")
    total = result["count"]
    return f"{total} {'item' if total == 1 else 'items'} due: {', '.join(parts)}"


def run_wake(summary):
    command = shlex.split(os.environ.get("JH_WAKE_CMD", DEFAULT_WAKE_COMMAND)) + [summary]
    try:
        completed = subprocess.run(command, capture_output=True, text=True)
    except FileNotFoundError:
        raise UsageError(f"wake command not found: {command[0]}") from None
    if completed.returncode != 0:
        raise UsageError(f"wake command exited {completed.returncode}: {completed.stderr.strip()}")


def briefs(home, now):
    """Talks in the next hours that have no page to read before them yet (interview-offer skill, section A)."""
    with open_db(home) as conn:
        soon = [row for row in application_rows(conn, "interview_at", iso(now + timedelta(hours=BRIEF_HOURS))) if until(row["due_at"]) >= iso(now)]
        rows = [{**row, "round": rounds.current(home, store.get_row(conn, "applications", row["application_id"], "application"), applications.history(conn, row["application_id"]), now)} for row in soon]
    return [row for row in rows if not row["round"]["brief"]]


def cmd_due(args):
    home = require_workspace(args)
    now = utc_now()
    if args.briefs:
        rows = briefs(home, now)
        if args.wake and rows:
            which = "; ".join(f"application {row['application_id']}, {row['title']} at {row['company']}, {row['due_at']}" for row in rows)
            run_wake(f"No brief yet for {which}. Load the interview-offer skill and do its section A for each now")
        return {"briefs": rows, "count": len(rows)}
    with open_db(home) as conn:
        result = {
            "follow_ups": application_rows(conn, "next_action_at", iso(now)),
            "assessments": application_rows(conn, "assessment_due", iso(now + timedelta(hours=48))),
            "interviews": [row for row in application_rows(conn, "interview_at", iso(now + timedelta(hours=48))) if until(row["due_at"]) >= iso(now)],
            "offers": application_rows(conn, "offer_expires", iso(now + timedelta(hours=72))),
            "proposals": proposal_rows(conn, iso(now + timedelta(hours=6))),
            "people": people_rows(conn, iso(now)),
            "overdue_invoices": invoice_rows(conn, iso(now)),
        }
    if remote.on():
        soon = iso(now + timedelta(hours=6))
        result["proposals"] = [{"event_id": row["id"], **{key: row[key] for key in ("kind", "target", "summary", "expires_at")}}
                               for row in remote.call("list", state="proposed")["events"] if iso(now) < row["expires_at"] <= soon]
    result["count"] = sum(len(items) for items in result.values())
    if args.wake and result["count"]:
        run_wake(summarize(result))
    return result


def register(commands, common):
    due = commands.add_parser("due", parents=[common], help="follow-ups, assessments, interviews, offers, proposals, people, invoices")
    due.add_argument("--wake", action="store_true", help="wake the bot once if anything is due")
    due.add_argument("--briefs", action="store_true", help="only the interviews of the next day that have no brief yet")
    due.set_defaults(handler=cmd_due)
