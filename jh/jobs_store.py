"""Companies, jobs and their de-duplication. The `jh company`, `jh add` and `jh app` commands build on these."""

import hashlib
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from jh.shared import UsageError
from jh.timeutil import ISO_FORMAT, iso, utc_now

TIERS = ("target", "watching", "discovered", "avoid")
JOB_STATUSES = ("new", "shortlisted", "skipped", "applying", "applied", "archived")
FRESHNESS = ("verified_open", "unverified", "likely_closed", "closed")
STAGES = ("preparing", "applied", "seen", "screening", "assessment", "interview", "offer", "accepted", "rejected",
          "withdrawn", "ghosted")

# Words that name a legal form, not a company: dropped from name keys wherever they appear.
LEGAL_WORDS = {"pvt", "private", "ltd", "limited", "inc", "incorporated", "llc", "llp", "plc", "corp",
               "corporation", "co", "company", "gmbh", "ag", "sa", "bv", "nv", "pte", "pty"}
COUNTRY_WORDS = ("india", "in")  # dropped when they end a name
MAX_GROUP_STEPS = 5

TRACKING_PARAMS = {"ref", "refid", "trk", "trackingid", "gh_src", "source", "src", "lipi", "ebp"}
# Columns the code manages itself; a caller of upsert_job may not set them.
PROTECTED_JOB_COLUMNS = {"id", "canonical_url", "company_id", "content_hash", "first_seen", "last_seen", "sources"}


def normalize_url(url):
    parts = urlsplit(url)
    path = parts.path if parts.path == "/" else parts.path.rstrip("/")
    page = parts.fragment if parts.fragment.startswith(("/", "!")) else ""  # careers sites that keep the job after the #
    params = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
              if not is_tracking(name)]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(sorted(params)), page))


def is_tracking(name):
    lowered = name.lower()
    return lowered.startswith("utm_") or lowered in TRACKING_PARAMS


def content_hash(title, company, location):
    """Same job from two sources: same title, company and location, ignoring case and spacing."""
    parts = [" ".join((text or "").split()).lower() for text in (title, company, location)]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def name_key(name):
    """Comparison key for a company name: lowercase, legal words and a trailing country dropped, punctuation gone."""
    text = name.lower().replace("&", " and ")
    words = [word for word in re.sub(r"[^\w\s]", " ", text).split() if word not in LEGAL_WORDS]
    if words and words[-1] in COUNTRY_WORDS:
        words.pop()
    return " ".join(words) or " ".join(name.lower().split())  # all legal or country words: the name itself


def parse_stamp(text):
    """A UTC timestamp (2026-01-05T09:30:00Z) or a date (2026-01-05, midnight UTC), stored as a Z timestamp."""
    for fmt in (ISO_FORMAT, "%Y-%m-%d"):
        try:
            return iso(datetime.strptime(text, fmt).replace(tzinfo=timezone.utc))
        except ValueError:
            continue
    raise UsageError(f"expected YYYY-MM-DD or ISO-8601 UTC like 2026-01-05T09:30:00Z, got {text!r}")


def where_clause(filters):
    """SQL and parameters for the filters that were given, e.g. {"j.status = ?": "new", "j.fit >= ?": None}."""
    given = [(sql, value) for sql, value in filters.items() if value is not None]
    sql = " AND ".join(clause for clause, _ in given) or "1 = 1"
    return sql, [value for _, value in given]


def update_row(conn, table, row_id, changes):
    """Set columns on one row. Column names come from code and allow-lists; values are bound as parameters."""
    if not changes:
        return
    assignments = ", ".join(f"{column} = ?" for column in changes)
    conn.execute(f"UPDATE {table} SET {assignments} WHERE id = ?", (*changes.values(), row_id))


def get_row(conn, table, row_id, what):
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if row is None:
        raise LookupError(f"no {what} with id {row_id}")
    return row

def find_company(conn, name):
    """The company with this exact name (case-insensitive), else the one with the same name key."""
    exact = conn.execute("SELECT * FROM companies WHERE name = ?", (name.strip(),)).fetchone()
    if exact is not None:
        return exact
    return conn.execute("SELECT * FROM companies WHERE name_key = ? ORDER BY id", (name_key(name),)).fetchone()


def get_company(conn, name):
    company = find_company(conn, name)
    if company is None:
        raise LookupError(f"no company named {name}")
    return company


def root_of(parents, company_id):
    """Follow parent links up to MAX_GROUP_STEPS; stop early at a company without a parent or on a cycle."""
    current = company_id
    seen = {current}
    for _ in range(MAX_GROUP_STEPS):
        parent = parents.get(current)
        if parent is None or parent in seen:
            break
        seen.add(parent)
        current = parent
    return current


def group_of(conn, company_id):
    """(root row, member rows) of the group that holds this company."""
    rows = conn.execute("SELECT id, name, parent_id FROM companies ORDER BY name").fetchall()
    parents = {row["id"]: row["parent_id"] for row in rows}
    root_id = root_of(parents, company_id)
    members = [row for row in rows if root_of(parents, row["id"]) == root_id]
    return get_row(conn, "companies", root_id, "company"), members


def makes_cycle(conn, child_id, parent_id):
    """True when the child already sits above the parent, so linking them would loop."""
    parents = {row["id"]: row["parent_id"] for row in conn.execute("SELECT id, parent_id FROM companies")}
    current, seen = parent_id, set()
    while current is not None and current not in seen:
        if current == child_id:
            return True
        seen.add(current)
        current = parents.get(current)
    return False


def suggested_groups(conn):
    """(child, parent) name pairs. A company with no parent whose name key starts with another company's key
    and a space gets the longest such key as its parent. Suggestions only: the agent decides and links."""
    rows = conn.execute("SELECT id, name, name_key, parent_id FROM companies ORDER BY name").fetchall()
    pairs = []
    for child in rows:
        if child["parent_id"] is not None:
            continue
        prefixes = [row for row in rows if row["id"] != child["id"] and row["name_key"]
                    and child["name_key"].startswith(row["name_key"] + " ")]
        if prefixes:
            parent = max(prefixes, key=lambda row: len(row["name_key"]))
            pairs.append({"child": child["name"], "parent": parent["name"]})
    return pairs


def application_history(conn, job_id):
    """Applications at any company in the job's group, other than this job's own, newest first."""
    job = conn.execute("SELECT company_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if job is None or job["company_id"] is None:
        return []
    _, members = group_of(conn, job["company_id"])
    marks = ", ".join("?" for _ in members)
    rows = conn.execute(
        f"""SELECT a.id AS application_id, j.title, co.name AS company, a.stage, a.updated_at
            FROM applications a
            JOIN jobs j ON j.id = a.job_id
            JOIN companies co ON co.id = j.company_id
            WHERE j.company_id IN ({marks}) AND j.id != ?
            ORDER BY a.updated_at DESC, a.id DESC""",
        (*[row["id"] for row in members], job_id),
    ).fetchall()
    return [dict(row) for row in rows]


def upsert_company(conn, name):
    company = find_company(conn, name)
    if company is not None:
        return company["id"]
    now = iso(utc_now())
    cursor = conn.execute("INSERT INTO companies (name, name_key, created_at, updated_at) VALUES (?, ?, ?, ?)",
                          (name.strip(), name_key(name), now, now))
    return cursor.lastrowid


def upsert_job(conn, url, title=None, company=None, source=None, **fields):
    """Insert a job, or merge it into the job it duplicates (same canonical URL, or same content hash from
    another source, unless that one has closed: then it was opened again). Returns (job_id, created). Empty columns are filled from `fields`; others are kept."""
    fields = {name: value for name, value in fields.items() if value is not None}
    check_job_fields(conn, fields)
    now = iso(utc_now())
    canonical = normalize_url(url)
    existing = conn.execute("SELECT * FROM jobs WHERE canonical_url = ?", (canonical,)).fetchone()
    digest = None
    if existing is None:
        if not title:
            raise UsageError("a new job needs a title (--title)")
        digest = content_hash(title, company, fields.get("location"))
        existing = conn.execute("SELECT * FROM jobs WHERE content_hash = ? AND COALESCE(freshness, '') != 'closed'", (digest,)).fetchone()
    if existing is not None:
        merge_job(conn, existing, source, fields, now)
        return existing["id"], False
    return insert_job(conn, canonical, title, company, source, digest, fields, now), True


def check_job_fields(conn, fields):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
    unknown = set(fields) - (columns - PROTECTED_JOB_COLUMNS)
    if unknown:
        raise UsageError(f"not a settable job field: {', '.join(sorted(unknown))}")


def merge_job(conn, job, source, fields, now):
    changes = {"last_seen": now, "sources": add_source(job["sources"], source)}
    for column, value in fields.items():
        if job[column] in (None, ""):
            changes[column] = value
    update_row(conn, "jobs", job["id"], changes)


def add_source(sources, source):
    names = sources.split(",") if sources else []
    if source and source not in names:
        names.append(source)
    return ",".join(names) or None


def insert_job(conn, canonical, title, company, source, digest, fields, now):
    row = {
        "company_id": upsert_company(conn, company) if company else None,
        "canonical_url": canonical,
        "title": title,
        "sources": source,
        "content_hash": digest,
        "first_seen": now,
        "last_seen": now,
        **fields,
    }
    columns = ", ".join(row)
    placeholders = ", ".join("?" for _ in row)
    cursor = conn.execute(f"INSERT INTO jobs ({columns}) VALUES ({placeholders})", tuple(row.values()))
    return cursor.lastrowid


def same_company(first, second):
    """Whether two names are one company: equal name keys, or one key is the other plus more words
    ("NoBroker" and "NoBroker.com", "Travash" and "Travash Software Solutions")."""
    a, b = sorted((name_key(first), name_key(second)), key=len)
    return a == b or b.startswith(a + " ")
