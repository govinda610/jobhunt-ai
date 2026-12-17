# P0 spec: `jh` skeleton

Source of truth for the P0 slice of `jh` (PLAN.md §5, §8). Build exactly this; nothing from later phases.

## Constraints
- Python >= 3.12, **stdlib only** (argparse, sqlite3, json, tomllib, datetime, pathlib, os, uuid, unittest). No
  third-party packages, no network calls, never calls a model.
- Package layout:
  ```
  pyproject.toml          [project] name="jh", requires-python=">=3.12", dependencies=[]
                          [project.scripts] jh = "jh.cli:main"; build backend: setuptools
  jh/__init__.py          __version__ = "0.1.0"
  jh/cli.py               argparse entry point, subcommands below
  jh/db.py                connect(), schema, migrations
  jh/prefs.py             load preferences.toml
  jh/act.py               the approvals ledger logic
  jh/timeutil.py          utc_now(), iso(), parse()
  tests/test_*.py         unittest; run with: python3 -m unittest discover -s tests
  scripts/backup.sh       see below
  ```
- Every command accepts `--json` and then prints exactly one JSON object to stdout. Errors: exit code 1 (usage)
  or 2 (refused by a rule), message on stderr; with `--json` also `{"ok": false, "error": "..."}` on stdout.
- Workspace location: `--home PATH` flag, else env `JH_HOME`. If neither is set, exit 1 with a clear message.

## Database (`jh.db` inside JH_HOME)
- On every connect: `PRAGMA journal_mode=WAL`, `PRAGMA busy_timeout=5000`, `PRAGMA foreign_keys=ON`.
- Schema versioned with `PRAGMA user_version` (P0 = 1). Migrations are a list of SQL strings applied in order.
- All timestamps TEXT ISO-8601 UTC with `Z` suffix. Created via `timeutil.utc_now()`.
- Tables (create all six now, even though only `events` gets logic in P0):
  - `companies(id INTEGER PK, name TEXT NOT NULL UNIQUE COLLATE NOCASE, tier TEXT CHECK(tier IN ('target','watching','discovered','avoid')) DEFAULT 'discovered', ats TEXT, slug TEXT, careers_url TEXT, employer_type TEXT, status TEXT DEFAULT 'cold', cooldown_until TEXT, card_path TEXT, notes TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`
  - `jobs(id INTEGER PK, company_id INTEGER REFERENCES companies(id), canonical_url TEXT UNIQUE, ats TEXT, ats_job_id TEXT, title TEXT NOT NULL, location TEXT, country TEXT, remote INTEGER, visa_sponsorship INTEGER, comp_text TEXT, comp_min REAL, comp_max REAL, comp_currency TEXT, exp_text TEXT, notice_text TEXT, posted_at TEXT, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, sources TEXT, description TEXT, content_hash TEXT, freshness TEXT CHECK(freshness IN ('verified_open','unverified','likely_closed','closed')) DEFAULT 'unverified', verified_at TEXT, fit INTEGER, ghost INTEGER, reasons TEXT, status TEXT DEFAULT 'new', label INTEGER)`
  - `applications(id INTEGER PK, job_id INTEGER NOT NULL UNIQUE REFERENCES jobs(id), channel TEXT, resume_variant TEXT, archive_path TEXT, stage TEXT DEFAULT 'preparing', assessment_due TEXT, offer_expires TEXT, next_action_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`
  - `contacts(id INTEGER PK, name TEXT NOT NULL, company_id INTEGER REFERENCES companies(id), title TEXT, as_of TEXT, kind TEXT, strength INTEGER, profile_url TEXT UNIQUE, email TEXT, last_contact TEXT, can_refer TEXT, reference INTEGER DEFAULT 0, do_not_contact INTEGER DEFAULT 0, notes_path TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`
  - `gigs(id INTEGER PK, platform TEXT, url TEXT UNIQUE, client TEXT, budget TEXT, rate REAL, client_quality INTEGER, fit INTEGER, status TEXT DEFAULT 'found', proposal_path TEXT, invoice_no TEXT, amount REAL, currency TEXT, due TEXT, paid_at TEXT, hours REAL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)`
  - `events(id INTEGER PK, created_at TEXT NOT NULL, direction TEXT NOT NULL CHECK(direction IN ('in','out')), kind TEXT NOT NULL, target TEXT, entity_type TEXT, entity_id INTEGER, state TEXT NOT NULL CHECK(state IN ('logged','proposed','approved','done','rejected','expired')), summary TEXT, payload_path TEXT, approved_by TEXT, approved_at TEXT, done_at TEXT, expires_at TEXT, idem_key TEXT UNIQUE)`
- Files: `jh.db` mode 0600.

## `jh init`
Creates the workspace layout under JH_HOME (idempotent; running twice changes nothing and still succeeds):
`profile/ people/ companies/ pay/ templates/ out/ vault/`, `jh.db` (schema applied), and
`profile/preferences.toml` from the template below **only if it does not exist**.
Permissions: `out/` and `vault/` 0700, `jh.db` 0600. JSON output: `{"ok": true, "home": ..., "created": [..]}`.

`preferences.toml` template:
```toml
timezone = "Asia/Kolkata"
approvers = []            # e.g. ["telegram:123456789"]; only these may approve
never_auto = ["referral_ask", "first_message_known", "public_post", "offer_decision", "negotiate", "paid_action"]
approval_ttl_hours = 48

[modes]                   # "ask" (default) or "auto"
apply = "ask"
email_send = "ask"
message = "ask"
connect = "ask"
proposal = "ask"
follow_up = "ask"
profile_edit = "ask"
negotiate = "ask"

[caps]                    # max approved-or-done per kind per UTC day
apply = 5
message = 15
connect = 15
email_send = 20
follow_up = 20
proposal = 5
```
Top-level keys must come before the first `[table]` header (TOML assigns later keys to the table). `load()` merges
the user's file over this template, so a deleted key falls back to the safe default.

## `jh status`
Prints counts per table and per event state. JSON: `{"ok": true, "counts": {...}, "events": {...}}`.

## `jh act` (the approvals ledger, PLAN §8)
- `jh act propose --kind K --target T [--summary S] [--payload PATH]`
  - idem_key = `K:T`. If a row with that key exists in state proposed/approved/done, return it unchanged
    (JSON includes `"existing": true`). If it exists in rejected/expired, a new proposal replaces the key:
    update that row back to `proposed` with fresh timestamps.
  - Sets expires_at = now + approval_ttl_hours.
  - Auto path: if `modes[K] == "auto"` AND K not in never_auto AND today's count for K (states approved+done,
    created today UTC) < caps[K] (missing cap = unlimited) -> state `approved`, approved_by `auto`, approved_at now.
    Otherwise state `proposed`.
  - JSON: `{"ok": true, "id": N, "state": ..., "needs_approval": bool, "callback": "jh:N:a"}`.
- `jh act approve ID --by WHO` -> refused (exit 2) unless WHO is in `approvers`; refused if state != proposed;
  if now > expires_at -> set state `expired`, exit 2 with error "expired". Else -> approved, approved_by, approved_at.
- `jh act reject ID --by WHO` -> same approver check; proposed -> rejected.
- `jh act done ID` -> only from approved (else exit 2) -> done, done_at. Expiry applies only to un-approved proposals.
- A proposal that expired without approval never blocks a new one: `propose` on its key re-proposes it.
- `jh act check ID` -> exit 0 if state is approved, else exit 2. Prints state.
- `jh act list [--state S] [--kind K]` -> newest first.
- `jh act log --kind K [--target T] [--summary S]` -> inbound or informational event, direction `in`, state `logged`,
  no idem key.

## `scripts/backup.sh`
`scripts/backup.sh JH_HOME DEST_DIR` (POSIX sh, works on macOS and Ubuntu; no gws upload in P0):
- `sqlite3 "$JH_HOME/jh.db" ".backup '$DEST_DIR/jh-<UTC stamp>.db'"` (never cp a WAL db)
- tar.gz of JH_HOME excluding `jh.db*` and `vault/` into DEST_DIR
- keep the newest 14 of each kind, delete older
- exit non-zero on any failure

## Tests (write first, all must pass)
- init creates layout, perms (0700 out/vault, 0600 db), schema user_version == 1, idempotent second run,
  never overwrites an edited preferences.toml.
- missing JH_HOME -> exit 1.
- WAL mode on.
- act: propose -> proposed; same kind:target twice -> existing; approve by non-approver -> exit 2; approve by
  approver -> approved; done -> done; done on proposed -> exit 2; expired approval (simulate by setting expires_at
  in the past) -> approve gives exit 2 and state expired; reject then re-propose -> proposed again same id.
- auto mode: with modes.apply="auto" and caps.apply=1 -> first propose approved by auto, second (different target)
  proposed (cap reached); kind in never_auto with mode auto -> proposed.
- `--json` outputs parse as JSON for init, status, act propose/list.
- backup.sh produces a .db that opens and has user_version 1, and a tar.gz without jh.db or vault/.
Tests call the CLI via `subprocess` with `python3 -m jh.cli ...` (add `if __name__ == "__main__": main()`) and a
temp JH_HOME, so they test the real interface.
