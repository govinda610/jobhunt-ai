"""SQLite connection and schema migrations for jh.db."""

import sqlite3

DB_FILENAME = "jh.db"

# Each migration runs once, in order; PRAGMA user_version records how many have run.
MIGRATIONS = [
    """
CREATE TABLE companies (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    tier TEXT CHECK(tier IN ('target','watching','discovered','avoid')) DEFAULT 'discovered',
    ats TEXT,
    slug TEXT,
    careers_url TEXT,
    employer_type TEXT,
    status TEXT DEFAULT 'cold',
    cooldown_until TEXT,
    card_path TEXT,
    notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE jobs (
    id INTEGER PRIMARY KEY,
    company_id INTEGER REFERENCES companies(id),
    canonical_url TEXT UNIQUE,
    ats TEXT,
    ats_job_id TEXT,
    title TEXT NOT NULL,
    location TEXT,
    country TEXT,
    remote INTEGER,
    visa_sponsorship INTEGER,
    comp_text TEXT,
    comp_min REAL,
    comp_max REAL,
    comp_currency TEXT,
    exp_text TEXT,
    notice_text TEXT,
    posted_at TEXT,
    first_seen TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    sources TEXT,
    description TEXT,
    content_hash TEXT,
    freshness TEXT CHECK(freshness IN ('verified_open','unverified','likely_closed','closed')) DEFAULT 'unverified',
    verified_at TEXT,
    fit INTEGER,
    ghost INTEGER,
    reasons TEXT,
    status TEXT DEFAULT 'new',
    label INTEGER
);
CREATE TABLE applications (
    id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id),
    channel TEXT,
    resume_variant TEXT,
    archive_path TEXT,
    stage TEXT DEFAULT 'preparing',
    assessment_due TEXT,
    offer_expires TEXT,
    next_action_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE contacts (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    company_id INTEGER REFERENCES companies(id),
    title TEXT,
    as_of TEXT,
    kind TEXT,
    strength INTEGER,
    profile_url TEXT UNIQUE,
    email TEXT,
    last_contact TEXT,
    can_refer TEXT,
    reference INTEGER DEFAULT 0,
    do_not_contact INTEGER DEFAULT 0,
    notes_path TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE gigs (
    id INTEGER PRIMARY KEY,
    platform TEXT,
    url TEXT UNIQUE,
    client TEXT,
    budget TEXT,
    rate REAL,
    client_quality INTEGER,
    fit INTEGER,
    status TEXT DEFAULT 'found',
    proposal_path TEXT,
    invoice_no TEXT,
    amount REAL,
    currency TEXT,
    due TEXT,
    paid_at TEXT,
    hours REAL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE events (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    direction TEXT NOT NULL CHECK(direction IN ('in','out')),
    kind TEXT NOT NULL,
    target TEXT,
    entity_type TEXT,
    entity_id INTEGER,
    state TEXT NOT NULL CHECK(state IN ('logged','proposed','approved','done','rejected','expired')),
    summary TEXT,
    payload_path TEXT,
    approved_by TEXT,
    approved_at TEXT,
    done_at TEXT,
    expires_at TEXT,
    idem_key TEXT UNIQUE
);
""",
]


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def migrate(conn):
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for version, sql in enumerate(MIGRATIONS, start=1):
        if version > current:
            conn.executescript(f"BEGIN;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;")
