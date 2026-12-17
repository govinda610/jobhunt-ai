"""`jh gig ...`: freelance gigs from first lead to payment."""

from datetime import datetime

from jh.cmd_people import choice, insert_row, parse_assignments, parse_float, parse_range, present, update_row
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, parse, utc_now

STATUSES = ("found", "proposed", "won", "active", "invoiced", "paid", "closed")
GIG_KEYS = (
    "platform",
    "client",
    "budget",
    "rate",
    "client_quality",
    "fit",
    "status",
    "proposal_path",
    "hours",
    "amount",
    "currency",
    "due",
)

def normalize_due(text):
    """A due date stored as ISO-8601 UTC: YYYY-MM-DD becomes midnight UTC."""
    try:
        return datetime.strptime(text, "%Y-%m-%d").strftime("%Y-%m-%dT00:00:00Z")
    except ValueError:
        pass
    try:
        parse(text)
    except ValueError:
        raise UsageError(f"due must be YYYY-MM-DD or ISO-8601 with Z, got {text!r}") from None
    return text


def gig_value(key, text):
    if key == "client_quality":
        return parse_range(text, 0, 10, key)
    if key == "fit":
        return parse_range(text, 0, 100, key)
    if key in ("rate", "hours", "amount"):
        return parse_float(text, key)
    if key == "status":
        return choice(text, STATUSES, key)
    if key == "due":
        return normalize_due(text)
    return text or None


def get_gig(conn, gig_id):
    row = conn.execute("SELECT * FROM gigs WHERE id = ?", (gig_id,)).fetchone()
    if row is None:
        raise LookupError(f"no gig with id {gig_id}")
    return row


def cmd_gig_add(args):
    home = require_workspace(args)
    given = present(
        {
            "platform": args.platform,
            "client": args.client,
            "budget": args.budget,
            "rate": args.rate,
            "client_quality": args.client_quality,
            "fit": args.fit,
        }
    )
    values = {key: gig_value(key, text) for key, text in given.items()}
    stamp = iso(utc_now())
    with open_db(home) as conn:
        existing = conn.execute("SELECT id FROM gigs WHERE url = ?", (args.url,)).fetchone()
        if existing is None:
            row = {**values, "url": args.url, "status": "found", "created_at": stamp, "updated_at": stamp}
            return {"id": insert_row(conn, "gigs", row), "created": True}
        update_row(conn, "gigs", existing["id"], {**values, "updated_at": stamp})
        return {"id": existing["id"], "created": False}


def cmd_gig_list(args):
    home = require_workspace(args)
    with open_db(home) as conn:
        if args.status:
            status = choice(args.status, STATUSES, "status")
            rows = conn.execute("SELECT * FROM gigs WHERE status = ? ORDER BY id DESC", (status,)).fetchall()
        else:
            rows = conn.execute("SELECT * FROM gigs ORDER BY id DESC").fetchall()
    return {"gigs": [dict(row) for row in rows]}


def cmd_gig_set(args):
    home = require_workspace(args)
    given = parse_assignments(args.assignments, GIG_KEYS)
    fields = {key: gig_value(key, text) for key, text in given.items()}
    with open_db(home) as conn:
        get_gig(conn, args.id)
        update_row(conn, "gigs", args.id, {**fields, "updated_at": iso(utc_now())})
    return {"id": args.id, "updated": sorted(fields)}


def cmd_gig_invoice(args):
    home = require_workspace(args)
    fields = {
        "invoice_no": args.no,
        "amount": parse_float(args.amount, "amount"),
        "currency": args.currency,
        "due": normalize_due(args.due),
        "status": "invoiced",
    }
    with open_db(home) as conn:
        get_gig(conn, args.id)
        update_row(conn, "gigs", args.id, {**fields, "updated_at": iso(utc_now())})
    return {"id": args.id, "status": "invoiced"}


def cmd_gig_paid(args):
    home = require_workspace(args)
    stamp = iso(utc_now())
    with open_db(home) as conn:
        get_gig(conn, args.id)
        update_row(conn, "gigs", args.id, {"paid_at": stamp, "status": "paid", "updated_at": stamp})
    return {"id": args.id, "status": "paid", "paid_at": stamp}


def register(commands, common):
    group = commands.add_parser("gig", help="freelance pipeline: lead to invoice to payment")
    actions = group.add_subparsers(dest="action", required=True)

    add = actions.add_parser("add", parents=[common], help="add or update a gig by URL")
    add.add_argument("url")
    add.add_argument("--platform")
    add.add_argument("--client")
    add.add_argument("--budget")
    add.add_argument("--rate")
    add.add_argument("--client-quality", help="0-10")
    add.add_argument("--fit", help="0-100")
    add.set_defaults(handler=cmd_gig_add)

    listing = actions.add_parser("list", parents=[common])
    listing.add_argument("--status", choices=STATUSES)
    listing.set_defaults(handler=cmd_gig_list)

    update = actions.add_parser("set", parents=[common], help="KEY=VALUE pairs")
    update.add_argument("id", type=int)
    update.add_argument("assignments", nargs="+", metavar="KEY=VALUE")
    update.set_defaults(handler=cmd_gig_set)

    invoice = actions.add_parser("invoice", parents=[common], help="record the invoice; status becomes invoiced")
    invoice.add_argument("id", type=int)
    invoice.add_argument("--no", required=True)
    invoice.add_argument("--amount", required=True)
    invoice.add_argument("--currency", required=True)
    invoice.add_argument("--due", required=True, metavar="DATE")
    invoice.set_defaults(handler=cmd_gig_invoice)

    paid = actions.add_parser("paid", parents=[common], help="mark paid now")
    paid.add_argument("id", type=int)
    paid.set_defaults(handler=cmd_gig_paid)
