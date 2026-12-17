"""Companies, jobs and their de-duplication. The `jh company`, `jh add` and `jh app` commands build on these."""

import hashlib
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from jh.shared import UsageError
from jh.timeutil import ISO_FORMAT, iso, utc_now

TIERS = ("target", "watching", "discovered", "avoid")
JOB_STATUSES = ("new", "shortlisted", "skipped", "applying", "applied", "archived")
FRESHNESS = ("verified_open", "unverified", "likely_closed", "closed")
STAGES = ("preparing", "applied", "screening", "assessment", "interview", "offer", "accepted", "rejected",
          "withdrawn", "ghosted")

TRACKING_PARAMS = {"ref", "refid", "trk", "trackingid", "gh_src", "source", "src", "lipi", "ebp"}
# Columns the code manages itself; a caller of upsert_job may not set them.
PROTECTED_JOB_COLUMNS = {"id", "canonical_url", "company_id", "content_hash", "first_seen", "last_seen", "sources"}


def normalize_url(url):
    parts = urlsplit(url)
    path = parts.path if parts.path == "/" else parts.path.rstrip("/")
    params = [(name, value) for name, value in parse_qsl(parts.query, keep_blank_values=True)
              if not is_tracking(name)]
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(sorted(params)), ""))


def is_tracking(name):
    lowered = name.lower()
    return lowered.startswith("utm_") or lowered in TRACKING_PARAMS


def content_hash(title, company, location):
    """Same job from two sources: same title, company and location, ignoring case and spacing."""
    parts = [" ".join((text or "").split()).lower() for text in (title, company, location)]
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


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
    """Companies are matched by name, case-insensitively (the column collation does that)."""
    return conn.execute("SELECT * FROM companies WHERE name = ?", (name.strip(),)).fetchone()


def get_company(conn, name):
    company = find_company(conn, name)
    if company is None:
        raise LookupError(f"no company named {name}")
    return company


def upsert_company(conn, name):
    company = find_company(conn, name)
    if company is not None:
        return company["id"]
    now = iso(utc_now())
    cursor = conn.execute("INSERT INTO companies (name, created_at, updated_at) VALUES (?, ?, ?)",
                          (name.strip(), now, now))
    return cursor.lastrowid


def upsert_job(conn, url, title=None, company=None, source=None, **fields):
    """Insert a job, or merge it into the job it duplicates (same canonical URL, or same content hash from
    another source). Returns (job_id, created). Empty columns are filled from `fields`; others are kept."""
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
        existing = conn.execute("SELECT * FROM jobs WHERE content_hash = ?", (digest,)).fetchone()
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
