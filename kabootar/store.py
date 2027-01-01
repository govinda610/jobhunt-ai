"""kabootar.db: people, how they sign in, what they typed but did not decide yet, Telegram, push. Each person's approvals
are in a ledger of their own (kabootar/ledger.py)."""

import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

HOME = Path(os.environ.get("KABOOTAR_HOME", "/var/lib/kabootar"))
SLUG = re.compile(r"[a-z][a-z0-9-]{1,20}")

SCHEMA = """
CREATE TABLE IF NOT EXISTS people (
    id TEXT PRIMARY KEY,              -- short name, also the name of the ledger file
    name TEXT NOT NULL,
    unix_user TEXT NOT NULL UNIQUE,   -- whose bot this is: the approval socket reads the caller's account from the kernel
    owner INTEGER NOT NULL DEFAULT 0, -- may invite people
    state TEXT NOT NULL DEFAULT 'new',-- new: their account is being made; setup: they answer the first questions; ready
    problem TEXT,                     -- why making the account failed
    policy TEXT NOT NULL DEFAULT '{}',-- modes, caps, never_auto, approval_ttl_hours: what this person allows
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS logins (   -- one person can have several
    kind TEXT NOT NULL CHECK(kind IN ('password','google','telegram')),
    subject TEXT NOT NULL,            -- email, Google's id for the account, Telegram's id for the account
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    secret TEXT,                      -- password: scrypt salt and hash
    label TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY (kind, subject)
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,      -- the cookie itself is never stored
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    csrf TEXT NOT NULL,
    device TEXT,
    created_at REAL NOT NULL,
    seen_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_keys ( -- the person's other agents (kabootar/agents.py)
    key_hash TEXT PRIMARY KEY,        -- the key itself is shown once and never stored
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    created_at REAL NOT NULL,
    used_at REAL
);
CREATE TABLE IF NOT EXISTS codes (    -- everything that works once and for a while: invites, sign-in links, OAuth states
    code_hash TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    data TEXT NOT NULL DEFAULT '{}',
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS state (    -- what the app remembers between devices: wording being edited, saved jobs, answers
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY (person, key)
);
CREATE TABLE IF NOT EXISTS push (
    endpoint TEXT PRIMARY KEY,
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    told INTEGER NOT NULL DEFAULT 0   -- the newest notice this device has shown
);
CREATE TABLE IF NOT EXISTS notices (  -- what the devices show when they ring (kabootar/notices.py)
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    at REAL NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL, page TEXT NOT NULL, tag TEXT NOT NULL, event INTEGER, act TEXT
);
CREATE TABLE IF NOT EXISTS tries (who TEXT NOT NULL, at REAL NOT NULL);  -- failed sign-ins, for the limits
CREATE TABLE IF NOT EXISTS releases ( -- a yes the bot hears about once the person can no longer call it back
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    event INTEGER NOT NULL,
    at REAL NOT NULL,
    PRIMARY KEY (person, event)
);
CREATE TABLE IF NOT EXISTS telegram_links (  -- which Telegram account a person is, and the token their bot connects with
    person TEXT PRIMARY KEY REFERENCES people(id) ON DELETE CASCADE,
    token TEXT NOT NULL UNIQUE,       -- made up here: it works only on this service, so the bot never holds the real one
    chat INTEGER UNIQUE               -- the person's Telegram id once connected
);
CREATE TABLE IF NOT EXISTS telegram_updates (person TEXT NOT NULL, id INTEGER NOT NULL, body TEXT NOT NULL, PRIMARY KEY (person, id));
CREATE TABLE IF NOT EXISTS telegram_asks (  -- the message that shows a request; event 0 is the "more are waiting" one
    person TEXT NOT NULL, event INTEGER NOT NULL, message INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (person, event)
);
CREATE TABLE IF NOT EXISTS door (     -- what a request of this make does (kabootar/door.py), so it is judged once
    make TEXT PRIMARY KEY, verdict TEXT NOT NULL, what TEXT NOT NULL, why TEXT NOT NULL, at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS door_asks (-- a request nobody here could read: the person says whether it may leave
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    at REAL NOT NULL, make TEXT NOT NULL, shown TEXT NOT NULL, state TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS door_log (-- what the bot's browser wanted to send, and what was decided
    person TEXT NOT NULL REFERENCES people(id) ON DELETE CASCADE,
    at REAL NOT NULL, site TEXT, did TEXT, where_to TEXT, verdict TEXT, what TEXT, let_out INTEGER NOT NULL, event INTEGER, why TEXT
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""


def prepare():
    HOME.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open_db() as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        if "told" not in {column["name"] for column in conn.execute("PRAGMA table_info(push)")}:  # a database from before notices
            conn.execute("ALTER TABLE push ADD COLUMN told INTEGER NOT NULL DEFAULT 0")
    os.chmod(HOME / "kabootar.db", 0o600)


@contextmanager
def open_db():
    conn = sqlite3.connect(HOME / "kabootar.db", timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def one(sql, *params):
    with open_db() as conn:
        return conn.execute(sql, params).fetchone()


def every(sql, *params):
    with open_db() as conn:
        return conn.execute(sql, params).fetchall()


def run(sql, *params):
    with open_db() as conn:
        return conn.execute(sql, params).rowcount


def person(person_id):
    return one("SELECT * FROM people WHERE id = ?", person_id)


def people():
    return every("SELECT * FROM people ORDER BY created_at")


def add_person(person_id, name, unix_user, owner=False, state="new"):
    if not SLUG.fullmatch(person_id):
        raise ValueError(f"bad short name {person_id!r}")
    run("INSERT INTO people (id, name, unix_user, owner, state, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        person_id, name, unix_user, int(owner), state, time.time())


def set_person(person_id, **fields):
    run(f"UPDATE people SET {', '.join(f'{key} = ?' for key in fields)} WHERE id = ?", *fields.values(), person_id)


def get_state(person_id):
    return {row["key"]: json.loads(row["value"]) for row in every("SELECT key, value FROM state WHERE person = ?", person_id)}


def put_state(person_id, key, value):
    run("INSERT OR REPLACE INTO state VALUES (?, ?, ?)", person_id, key, json.dumps(value, ensure_ascii=False))


def get_meta(key):
    row = one("SELECT value FROM meta WHERE key = ?", key)
    return row and row["value"]


def put_meta(key, value):
    run("INSERT OR REPLACE INTO meta VALUES (?, ?)", key, value)
