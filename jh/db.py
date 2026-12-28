"""SQLite connection and schema migrations for jh.db."""

import sqlite3

from jh.profiles import canonical

DB_FILENAME = "jh.db"

def merge_company(conn, kept_id, merged_id):
    """Move the merged row's jobs and contacts to the kept row, fill its empty columns, delete the merged row."""
    kept = conn.execute("SELECT * FROM companies WHERE id = ?", (kept_id,)).fetchone()
    merged = conn.execute("SELECT * FROM companies WHERE id = ?", (merged_id,)).fetchone()
    fills = {column: merged[column] for column in kept.keys()
             if column not in ("id", "name", "name_key", "parent_id")
             and kept[column] in (None, "") and merged[column] not in (None, "")}
    if fills:
        assignments = ", ".join(f"{column} = ?" for column in fills)
        conn.execute(f"UPDATE companies SET {assignments} WHERE id = ?", (*fills.values(), kept_id))
    conn.execute("UPDATE jobs SET company_id = ? WHERE company_id = ?", (kept_id, merged_id))
    conn.execute("UPDATE contacts SET company_id = ? WHERE company_id = ?", (kept_id, merged_id))
    conn.execute("DELETE FROM companies WHERE id = ?", (merged_id,))


def add_company_keys_and_groups(conn):
    """Companies get a normalized name_key and an optional parent; companies with equal keys become one row."""
    # Imported here: jobs_store -> shared -> db would be a circular import at module load.
    from jh.jobs_store import name_key

    conn.execute("ALTER TABLE companies ADD COLUMN name_key TEXT")
    conn.execute("ALTER TABLE companies ADD COLUMN parent_id INTEGER REFERENCES companies(id)")
    conn.execute("CREATE INDEX companies_name_key ON companies(name_key)")
    for row in conn.execute("SELECT id, name FROM companies").fetchall():
        conn.execute("UPDATE companies SET name_key = ? WHERE id = ?", (name_key(row["name"]), row["id"]))
    duplicate_keys = [row["name_key"] for row in conn.execute(
        "SELECT name_key FROM companies GROUP BY name_key HAVING COUNT(*) > 1").fetchall()]
    for key in duplicate_keys:
        kept_id, *merged_ids = [row["id"] for row in conn.execute(
            "SELECT id FROM companies WHERE name_key = ? ORDER BY id", (key,)).fetchall()]
        for merged_id in merged_ids:
            merge_company(conn, kept_id, merged_id)


def merge_contact(conn, kept, extra):
    """The same person saved twice: what was learned last wins, nothing known is lost, proposals move to the kept row."""
    newer, older = sorted((kept, extra), key=lambda row: row["as_of"] or "", reverse=True)
    merged = {column: newer[column] if newer[column] not in (None, "") else older[column]
              for column in ("company_id", "title", "as_of", "kind", "email", "can_refer", "notes_path")}
    for column in ("strength", "last_contact", "reference", "do_not_contact"):
        merged[column] = max((row[column] for row in (kept, extra) if row[column] is not None), default=None)
    assignments = ", ".join(f"{column} = ?" for column in merged)
    conn.execute(f"UPDATE contacts SET {assignments} WHERE id = ?", (*merged.values(), kept["id"]))
    conn.execute("UPDATE events SET target = ? WHERE target = ?", (f"contact:{kept['id']}", f"contact:{extra['id']}"))
    conn.execute("DELETE FROM contacts WHERE id = ?", (extra["id"],))


def one_row_per_person(conn):
    """Profile URLs get one spelling, so a connection seen again with a trailing slash is not a new stranger. Being
    connected gets its own column: the kind (hiring-manager, ...) used to overwrite it. Proposals keep their words."""
    conn.execute("ALTER TABLE contacts ADD COLUMN connected TEXT CHECK(connected IN ('yes','no','pending'))")
    conn.execute("ALTER TABLE contacts ADD COLUMN connected_as_of TEXT")
    conn.execute("ALTER TABLE events ADD COLUMN body TEXT")
    conn.execute("ALTER TABLE events ADD COLUMN reason TEXT")
    conn.execute("UPDATE contacts SET connected = 'yes', connected_as_of = as_of WHERE kind = 'first-degree'")
    kept = {}
    for row in conn.execute("SELECT * FROM contacts WHERE profile_url IS NOT NULL ORDER BY connected IS NULL, id").fetchall():
        url = canonical(row["profile_url"])
        if url in kept:
            merge_contact(conn, conn.execute("SELECT * FROM contacts WHERE id = ?", (kept[url],)).fetchone(), row)
        else:
            kept[url] = row["id"]
    for url, contact_id in kept.items():
        conn.execute("UPDATE contacts SET profile_url = ? WHERE id = ?", (url, contact_id))


# Each migration runs once, in order, inside one transaction; PRAGMA user_version records how many have run.
# A migration is SQL text or a function (conn) -> None.
def years_as_labels(conn):
    """The years a posting asks for, kept beside it as the readers do now, so that no list has to read every description."""
    from jh.wsparse import years_asked  # it needs jobs_store, which needs this file
    for row in conn.execute("SELECT id, description FROM jobs WHERE exp_text IS NULL AND description IS NOT NULL").fetchall():
        years = years_asked(row["description"])
        if years:
            conn.execute("UPDATE jobs SET exp_text = ? WHERE id = ?", (years, row["id"]))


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
    add_company_keys_and_groups,
    """
ALTER TABLE jobs ADD COLUMN employer_url TEXT;     -- the company's own posting, when one was found
ALTER TABLE jobs ADD COLUMN verified_where TEXT;   -- employer | board: where the last open check saw the posting
ALTER TABLE jobs ADD COLUMN remote_scope TEXT;     -- where a remote job can be done from: a country code or anywhere
ALTER TABLE jobs ADD COLUMN vetted_at TEXT;        -- the last full read of the posting (description, place, pay)
ALTER TABLE jobs ADD COLUMN work_fit INTEGER;      -- 0-5, the agent's judgment: the work against what the person wants
ALTER TABLE jobs ADD COLUMN goal_fit INTEGER;      -- 0-5, the agent's judgment: how far it moves the person to their goals
ALTER TABLE jobs ADD COLUMN judge_note TEXT;
ALTER TABLE jobs ADD COLUMN judged_at TEXT;
ALTER TABLE companies ADD COLUMN rating REAL;          -- employee rating out of 5
ALTER TABLE companies ADD COLUMN rating_reviews INTEGER;
ALTER TABLE companies ADD COLUMN rating_source TEXT;
ALTER TABLE companies ADD COLUMN rated_at TEXT;        -- set when looked up, also when no site had the company
ALTER TABLE companies ADD COLUMN culture INTEGER;      -- 0-5, the agent's judgment from reviews, Reddit, news
ALTER TABLE companies ADD COLUMN outlook INTEGER;      -- 0-5, the agent's judgment: stability, growth, layoffs, funding
ALTER TABLE companies ADD COLUMN intel_note TEXT;
ALTER TABLE companies ADD COLUMN intel_at TEXT;
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);
""",
    """
CREATE TABLE company_ratings (                  -- one row per review source per company (jh/ratings.py combines them)
    id INTEGER PRIMARY KEY,
    company_id INTEGER NOT NULL REFERENCES companies(id) ON DELETE CASCADE,
    source TEXT NOT NULL,                       -- ambitionbox, glassdoor, indeed, ... or what the agent read itself
    rating REAL,                                -- out of 5
    reviews INTEGER,
    breakdown TEXT,                             -- JSON {"location": [[name, rating, count]], "role": [...], "recent": [rating, count]}
    about TEXT,                                 -- the source's company facts (industry, city, size, site): is it the same firm?
    url TEXT,
    wrong INTEGER NOT NULL DEFAULT 0,           -- 1: the agent found this source describes another company
    note TEXT,
    fetched_at TEXT NOT NULL,
    UNIQUE (company_id, source)
);
INSERT INTO company_ratings (company_id, source, rating, reviews, fetched_at)
    SELECT id, COALESCE(rating_source, 'unknown'), rating, rating_reviews, COALESCE(rated_at, updated_at)
    FROM companies WHERE rating IS NOT NULL;
""",
    one_row_per_person,
    "ALTER TABLE events ADD COLUMN started_at TEXT;  -- the bot began the approved action: set once, so it never acts twice",
    """
ALTER TABLE events ADD COLUMN card TEXT;        -- JSON: who, which job, subject, attachments; what a person needs to decide
ALTER TABLE events ADD COLUMN hold_until TEXT;  -- after a yes, the person can still call it back until then
""",
    """
ALTER TABLE jobs ADD COLUMN vet_tries INTEGER NOT NULL DEFAULT 0;  -- times its page could not be read, since it last could
ALTER TABLE jobs ADD COLUMN vet_tried_at TEXT;
ALTER TABLE jobs ADD COLUMN vet_problem TEXT;                      -- why, in the reader's words
CREATE TABLE searches (                         -- one row per search `jh sweep` makes, so each runs again when it is due
    name TEXT PRIMARY KEY,
    lane TEXT NOT NULL,                         -- the board, or company-N: one lane works one search at a time
    last_at TEXT,
    last_ok TEXT,
    found INTEGER NOT NULL DEFAULT 0,           -- jobs the board returned last time
    fits INTEGER NOT NULL DEFAULT 0,            -- of those, a title the person wants
    new INTEGER NOT NULL DEFAULT 0,             -- of those, never seen before
    best INTEGER NOT NULL DEFAULT 0,            -- the most it ever found: a board that dries up is broken, not empty
    fails INTEGER NOT NULL DEFAULT 0,           -- in a row
    error TEXT
);
CREATE TABLE tallies (                          -- what each stage did each day (UTC): the doctor and the app read it
    day TEXT NOT NULL,
    stage TEXT NOT NULL,                        -- "found:BOARD", "new:BOARD", "failed:BOARD", "read", "unreadable", "judged", ...
    count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (day, stage)
);
""",
    "ALTER TABLE jobs ADD COLUMN followed_at TEXT;  -- when the company's own posting was looked for",
    """
ALTER TABLE applications ADD COLUMN applied_at TEXT;    -- the day it was sent
ALTER TABLE applications ADD COLUMN sent_by TEXT CHECK(sent_by IN ('agent','person'));
ALTER TABLE applications ADD COLUMN seen_at TEXT;       -- the employer opened it
ALTER TABLE applications ADD COLUMN interview_at TEXT;  -- the next call or interview
CREATE INDEX events_target ON events(target);
UPDATE applications SET
    applied_at = COALESCE((SELECT MIN(created_at) FROM events WHERE target = 'app:' || applications.id AND kind = 'app_stage' AND summary LIKE '% -> applied%'), created_at),
    sent_by = CASE WHEN job_id IN (SELECT id FROM jobs WHERE sources LIKE '%linkedin-history%') THEN 'person' ELSE 'agent' END
    WHERE stage != 'preparing';
""",
    """
ALTER TABLE contacts ADD COLUMN next_step TEXT;  -- what to do next about this person
ALTER TABLE contacts ADD COLUMN next_at TEXT;    -- and when
""",
    years_as_labels,
    """
CREATE INDEX jobs_content_hash ON jobs(content_hash);                          -- the same job again, looked for with every one a board returns
CREATE INDEX jobs_employer_url ON jobs(employer_url);
CREATE INDEX jobs_first_seen ON jobs(first_seen);
CREATE INDEX jobs_label ON jobs(label);
CREATE INDEX jobs_counted ON jobs(status, vetted_at, judged_at, vet_tries);    -- the app's counts, without opening a row
CREATE INDEX jobs_judged ON jobs(judged_at);
CREATE INDEX contacts_updated ON contacts(updated_at);
""",
    """
ALTER TABLE searches ADD COLUMN days INTEGER;      -- the freshness window the last run used, so doctor compares runs over their own windows
ALTER TABLE searches ADD COLUMN best_days INTEGER; -- the window the best run was found in: a 4-day look against a 14-day best called healthy weekly boards dry
""",
    """
CREATE INDEX jobs_company ON jobs(company_id);
CREATE INDEX contacts_company ON contacts(company_id);
ALTER TABLE applications ADD COLUMN offer TEXT;  -- JSON: the terms of their offer (jh/offers.py)
ALTER TABLE companies ADD COLUMN never INTEGER NOT NULL DEFAULT 0;  -- the person never wants to see it (tier avoid only ranks its jobs lower)
""",
]


def connect(db_path):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=60000")  # the sweep, the reader, the judge and the bot write at the same time
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def migrate(conn):
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for version, step in enumerate(MIGRATIONS, start=1):
        if version > current:
            apply_migration(conn, version, step)


def apply_migration(conn, version, step):
    """One step, whole or not at all. Two programs can open an old database at the same moment: the second finds the step done."""
    try:
        if isinstance(step, str):
            conn.executescript(f"BEGIN IMMEDIATE;\n{step}\nPRAGMA user_version = {version};\nCOMMIT;")
            return
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("PRAGMA user_version").fetchone()[0] < version:
            step(conn)
            conn.execute(f"PRAGMA user_version = {version}")
        conn.execute("COMMIT")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        if conn.execute("PRAGMA user_version").fetchone()[0] < version:
            raise
