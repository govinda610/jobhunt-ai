"""`jh contact ...`: people, their companies, referral paths, and the LinkedIn import.

Also holds the input helpers the other data commands share (KEY=VALUE parsing, range checks, row writes).
"""

import csv
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from jh import act, profiles
from jh import jobs_store as store
from jh.shared import UsageError, open_db, require_workspace
from jh.timeutil import iso, utc_now

# Best referral first; a stranger is the last resort. Also the list of allowed kinds.
REFERRAL_ORDER = [
    "ex-colleague",
    "alumni",
    "first-degree",
    "second-degree",
    "recruiter-inhouse",
    "hiring-manager",
    "leader",
    "recruiter-agency",
    "stranger",
]
CONTACT_COLUMNS = {
    "company": "company_id",
    "title": "title",
    "kind": "kind",
    "strength": "strength",
    "profile_url": "profile_url",
    "email": "email",
    "can_refer": "can_refer",
    "reference": "reference",
    "do_not_contact": "do_not_contact",
    "notes_path": "notes_path",
    "connected": "connected",
    "next_step": "next_step",
    "next_at": "next_at",
}
IMPORT_DEFAULTS = {"kind": "first-degree", "strength": 3}
LINKEDIN_HEADER = "First Name"
LIST_LIMIT = 20
PATH_LIMIT = 10
CONTACT_SELECT = "SELECT c.*, co.name AS company FROM contacts c LEFT JOIN companies co ON co.id = c.company_id"


def present(values):
    """The entries whose value was given (None means not given)."""
    return {key: value for key, value in values.items() if value is not None}


def parse_range(text, low, high, key):
    try:
        number = int(text)
    except ValueError:
        raise UsageError(f"{key} must be a whole number from {low} to {high}") from None
    if not low <= number <= high:
        raise UsageError(f"{key} must be from {low} to {high}")
    return number


def parse_float(text, key):
    try:
        return float(text)
    except ValueError:
        raise UsageError(f"{key} must be a number") from None


def choice(text, allowed, key):
    if text not in allowed:
        raise UsageError(f"{key} must be one of: {', '.join(allowed)}")
    return text


def parse_assignments(pairs, allowed):
    """KEY=VALUE pairs whose keys are in `allowed`. Returns {key: text}."""
    fields = {}
    for pair in pairs:
        key, separator, text = pair.partition("=")
        if not separator:
            raise UsageError(f"expected KEY=VALUE, got {pair!r}")
        if key not in allowed:
            raise UsageError(f"unknown key {key!r}; allowed: {', '.join(allowed)}")
        fields[key] = text
    return fields


def insert_row(conn, table, row):
    names = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    return conn.execute(f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(row.values())).lastrowid


def update_row(conn, table, row_id, fields):
    assignments = ", ".join(f"{column} = ?" for column in fields)
    conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*fields.values(), row_id))


def today(now):
    return now.date().isoformat()


def contact_value(conn, key, text):
    if key == "company":
        return store.upsert_company(conn, text) if text else None
    if key == "strength":
        return parse_range(text, 0, 10, key)
    if key == "kind":
        return choice(text, REFERRAL_ORDER, key)
    if key == "connected":
        return choice(text, profiles.CONNECTED, key)
    if key == "profile_url":
        return profiles.canonical(text)
    if key == "next_at":
        return store.parse_stamp(text) if text else None
    if key in ("reference", "do_not_contact"):
        return parse_range(text, 0, 1, key)
    return text or None


def contact_columns(conn, given, now):
    """Turn {field: text} from the command line into column values, each one checked."""
    values = {}
    for key, text in given.items():
        values[CONTACT_COLUMNS[key]] = contact_value(conn, key, text)
    if "company_id" in values or "title" in values:
        values["as_of"] = today(now)  # company and title are only true as of the date they were recorded
    if "connected" in values:
        values["connected_as_of"] = today(now)
    return values


def find_contact_id(conn, values):
    if values.get("profile_url"):
        row = conn.execute("SELECT id FROM contacts WHERE profile_url = ?", (values["profile_url"],)).fetchone()
    else:
        row = conn.execute(
            "SELECT id FROM contacts WHERE name = ? COLLATE NOCASE AND company_id IS ?",
            (values["name"], values.get("company_id")),
        ).fetchone()
    return row["id"] if row is not None else None


def save_contact(conn, values, defaults, now):
    """Upsert by profile_url if given, else by name and company. Returns (id, created).

    `defaults` fill a new row only, so re-importing never overwrites what the user changed later.
    """
    stamp = iso(now)
    contact_id = find_contact_id(conn, values)
    if contact_id is None:
        row = {**defaults, **present(values), "created_at": stamp, "updated_at": stamp}
        return insert_row(conn, "contacts", row), True
    update_row(conn, "contacts", contact_id, {**present(values), "updated_at": stamp})
    return contact_id, False


def get_contact(conn, contact_id):
    row = conn.execute(f"{CONTACT_SELECT} WHERE c.id = ?", (contact_id,)).fetchone()
    if row is None:
        raise LookupError(f"no contact with id {contact_id}")
    return row


def referral_key(row, job_company_id):
    rank = REFERRAL_ORDER.index(row["kind"]) if row["kind"] in REFERRAL_ORDER else len(REFERRAL_ORDER)
    if row["connected"] == "yes":
        rank = min(rank, REFERRAL_ORDER.index("first-degree"))  # someone you can write to today, whatever their role
    # Within a tier: the job's own company first, then stronger ties; never-contacted (empty last_contact) first.
    other_company = row["company_id"] != job_company_id
    return (rank, other_company, -(row["strength"] or 0), row["last_contact"] or "")


def path_reason(row):
    strength = row["strength"] if row["strength"] is not None else "unrated"
    last = row["last_contact"][:10] if row["last_contact"] else "never"
    link = {"yes": "connected on LinkedIn: message, don't connect", "pending": "connection request waiting", "no": "not connected"}
    return (f"{row['kind'] or 'unknown'} contact, {link.get(row['connected'], 'connection unknown: read the profile')}, "
            f"strength {strength}, last contact: {last}.")


def cell(row, column):
    return (row.get(column) or "").strip() or None


def linkedin_rows(path):
    try:
        lines = path.read_text(encoding="utf-8-sig").splitlines()
    except OSError as error:
        raise UsageError(f"cannot read {path}: {error.strerror}") from None
    header_lines = [index for index, line in enumerate(lines) if line.startswith(LINKEDIN_HEADER)]
    if not header_lines:
        raise UsageError(f"no '{LINKEDIN_HEADER}' header row in {path}")
    return list(csv.DictReader(lines[header_lines[0]:]))


def parse_day(text):
    try:
        return datetime.strptime(text, "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise UsageError(f"not a YYYY-MM-DD date: {text}") from None


def file_day(path):
    return datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).date().isoformat()


def cmd_contact_add(args):
    home = require_workspace(args)
    given = present(
        {
            "company": args.company,
            "title": args.title,
            "kind": args.kind,
            "strength": args.strength,
            "profile_url": args.profile_url,
            "email": args.email,
            "can_refer": args.can_refer,
            "notes_path": args.notes_path,
            "connected": args.connected,
        }
    )
    now = utc_now()
    with open_db(home) as conn:
        values = {"name": args.name, **contact_columns(conn, given, now)}
        contact_id, created = save_contact(conn, values, {}, now)
        contact = get_contact(conn, contact_id)
        same_name = conn.execute(f"{CONTACT_SELECT} WHERE c.name = ? COLLATE NOCASE AND c.id != ?", (args.name, contact_id)).fetchall()
    return {"id": contact_id, "created": created, "connected": contact["connected"],
            "same_name": [{key: row[key] for key in ("id", "company", "title", "connected", "profile_url")} for row in same_name]}


def cmd_contact_list(args):
    home = require_workspace(args)
    clauses = []
    params = []
    if args.company:
        clauses.append("co.name = ?")
        params.append(args.company)
    if args.kind:
        clauses.append("c.kind = ?")
        params.append(choice(args.kind, REFERRAL_ORDER, "kind"))
    if args.name:
        clauses.append("c.name LIKE ?")
        params.append(f"%{args.name}%")
    if args.connected:
        clauses.append("c.connected = ?")
        params.append(args.connected)
    params.append(args.limit)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with open_db(home) as conn:
        rows = conn.execute(f"{CONTACT_SELECT} {where} ORDER BY c.name LIMIT ?", params).fetchall()
    return {"contacts": [dict(row) for row in rows]}


def cmd_contact_show(args):
    with open_db(require_workspace(args)) as conn:
        return {"contact": dict(get_contact(conn, args.id))}


def cmd_contact_set(args):
    home = require_workspace(args)
    given = parse_assignments(args.assignments, CONTACT_COLUMNS)
    now = utc_now()
    with open_db(home) as conn:
        get_contact(conn, args.id)
        fields = contact_columns(conn, given, now)
        try:
            update_row(conn, "contacts", args.id, {**fields, "updated_at": iso(now)})
        except sqlite3.IntegrityError:  # only profile_url is unique here
            raise UsageError("profile_url already belongs to another contact") from None
    return {"id": args.id, "updated": sorted(given)}


def cmd_contact_touch(args):
    home = require_workspace(args)
    stamp = iso(utc_now())
    with open_db(home) as conn:
        contact = get_contact(conn, args.id)
        update_row(conn, "contacts", args.id, {"last_contact": stamp, "updated_at": stamp})
        act.log_event(conn, "contact_touch", target=f"contact:{args.id}", summary=contact["name"])
    return {"id": args.id, "last_contact": stamp}


def path_entry(row, job_company_id):
    return {
        "id": row["id"],
        "name": row["name"],
        "title": row["title"],
        "tier": row["kind"],
        "connected": row["connected"],
        "reason": path_reason(row),
        "company": row["company"],
        "same_company": row["company_id"] == job_company_id,
    }


def cmd_contact_path(args):
    from jh import referral  # it builds on this file
    home = require_workspace(args)
    with open_db(home) as conn:
        job = conn.execute("SELECT company_id FROM jobs WHERE id = ?", (args.job_id,)).fetchone()
        if job is None:
            raise LookupError(f"no job with id {args.job_id}")
        company_id = job["company_id"]
        rows = []
        group_name = None
        if company_id is not None:
            root, members = store.group_of(conn, company_id)
            marks = ", ".join("?" for _ in members)
            rows = conn.execute(
                f"{CONTACT_SELECT} WHERE c.company_id IN ({marks}) AND c.do_not_contact = 0",
                [row["id"] for row in members],
            ).fetchall()
            group_name = root["name"]
        standing = referral.standing(conn, args.job_id, referral.requests_of(conn), utc_now())
    ordered = sorted(rows, key=lambda row: (row["connected"] != "yes", *referral.usefulness(row, company_id)))
    contacts = [path_entry(row, company_id) for row in ordered[:PATH_LIMIT]]
    result = {"contacts": contacts, **{key: standing[key] for key in ("advice", "asked", "until", "aging")}}
    if not contacts:
        result["hint"] = f"no known contact at {group_name or 'this job'}"
    return result


def import_connections(conn, path, as_of):
    """Upsert the rows of a LinkedIn Connections.csv as contacts. Returns counts of new, updated and skipped rows."""
    counts = {"new": 0, "updated": 0, "skipped": 0}
    now = utc_now()
    for row in linkedin_rows(path):
        name = " ".join(part for part in (cell(row, "First Name"), cell(row, "Last Name")) if part)
        if not name:
            counts["skipped"] += 1
            continue
        company = cell(row, "Company")
        values = {
            "name": name,
            "company_id": store.upsert_company(conn, company) if company else None,
            "title": cell(row, "Position"),
            "email": cell(row, "Email Address"),
            "profile_url": profiles.canonical(cell(row, "URL")),
            "as_of": as_of,
        }
        known_id = find_contact_id(conn, values)
        if known_id is not None and (get_contact(conn, known_id)["as_of"] or "") > as_of:
            values = {key: value for key, value in values.items() if key not in ("company_id", "title", "as_of")}
        contact_id, created = save_contact(conn, values, IMPORT_DEFAULTS, now)
        conn.execute("UPDATE contacts SET connected = 'yes', connected_as_of = ? WHERE id = ? AND COALESCE(connected_as_of, '') <= ?",
                     (as_of, contact_id, as_of))
        counts["new" if created else "updated"] += 1
    return counts


def cmd_contact_import(args):
    home = require_workspace(args)
    as_of = parse_day(args.as_of) if args.as_of else file_day(args.csv_file)
    with open_db(home) as conn:
        return import_connections(conn, args.csv_file, as_of)


def register(commands, common):
    group = commands.add_parser("contact", help="people, referral paths and the LinkedIn import")
    actions = group.add_subparsers(dest="action", required=True)

    add = actions.add_parser("add", parents=[common], help="add or update a contact")
    add.add_argument("name")
    add.add_argument("--company")
    add.add_argument("--title")
    add.add_argument("--kind")
    add.add_argument("--strength", help="0-10")
    add.add_argument("--profile-url")
    add.add_argument("--email")
    add.add_argument("--can-refer")
    add.add_argument("--notes-path")
    add.add_argument("--connected", choices=profiles.CONNECTED, help="what LinkedIn shows now: 1st = yes, Pending = pending")
    add.set_defaults(handler=cmd_contact_add)

    listing = actions.add_parser("list", parents=[common])
    listing.add_argument("--company")
    listing.add_argument("--kind")
    listing.add_argument("--name", help="part of the name")
    listing.add_argument("--connected", choices=profiles.CONNECTED)
    listing.add_argument("--limit", type=int, default=LIST_LIMIT)
    listing.set_defaults(handler=cmd_contact_list)

    show = actions.add_parser("show", parents=[common])
    show.add_argument("id", type=int)
    show.set_defaults(handler=cmd_contact_show)

    update = actions.add_parser("set", parents=[common], help="KEY=VALUE pairs")
    update.add_argument("id", type=int)
    update.add_argument("assignments", nargs="+", metavar="KEY=VALUE")
    update.set_defaults(handler=cmd_contact_set)

    touch = actions.add_parser("touch", parents=[common], help="record that you contacted them now")
    touch.add_argument("id", type=int)
    touch.set_defaults(handler=cmd_contact_touch)

    path = actions.add_parser("path", parents=[common], help="best people to reach for a job's company")
    path.add_argument("job_id", type=int)
    path.set_defaults(handler=cmd_contact_path)

    linkedin = actions.add_parser("import-linkedin", parents=[common], help="LinkedIn Connections.csv")
    linkedin.add_argument("csv_file", type=Path, metavar="CSV")
    linkedin.add_argument("--as-of", metavar="DATE", help="YYYY-MM-DD; default: the file's modification date")
    linkedin.set_defaults(handler=cmd_contact_import)
