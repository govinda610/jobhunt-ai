# P5 spec: LinkedIn archive import, stale jobs, health from state (wave 2)

Same conventions as `docs/P4-spec.md` (read its "Rules for every agent"). Never run against `~/.pots` (real data).

## D. `jh import linkedin-archive DIR`  (agent "archive")
New module `jh/cmd_import.py` (register it in `COMMAND_MODULES` in `jh/cli.py`; that one line is the only cli.py edit),
tests `tests/test_import_archive.py` with a **synthetic** archive under `tests/fixtures/linkedin_archive/` (invented
people and companies; same file names and column headers as a real LinkedIn export, listed below). Reuse
`jobs_store.upsert_job`, `jobs_store.upsert_company`, and the Connections import in `cmd_people.py` (move its body into a
function `import_connections(conn, path, as_of)` that both commands call; behaviour unchanged). Idempotent: a second
import changes nothing and reports zero new rows. Every part is optional: a missing file is skipped and reported.
Result: counts per part plus `suggestions` (below).

Files and headers (real export; dates come in several formats, parse all of them to UTC `Z`):
- `Connections.csv` (preamble lines, then `First Name,Last Name,URL,Email Address,Company,Position,Connected On`).
- `messages.csv`: `CONVERSATION ID,CONVERSATION TITLE,FROM,SENDER PROFILE URL,TO,RECIPIENT PROFILE URLS,DATE,SUBJECT,
  CONTENT,FOLDER,ATTACHMENTS`; DATE like `2026-12-15 11:43:55 UTC`. The person's own profile URL is the one that
  appears in the most rows (as sender or recipient). For every other person: message count (both directions), last
  message date. Match contacts by profile URL, normalized (https, lowercase host, no `www.`, no query, no trailing
  slash). Update: `last_contact` = the later of stored and last message; `strength` raised (never lowered) to 4 for 1-2
  messages, 5 for 3-9, 6 for 10-29, 7 for 30+. A person not yet a contact is added (name from FROM, kind `stranger`,
  strength as above). **Recruiters:** a contact whose title matches `recruit|talent|sourc|hiring|\bhr\b|human
  resources|staffing` becomes `recruiter-agency` when their company name matches `consult|staffing|recruit|talent|
  search|placement|hr solutions`, else `recruiter-inhouse`; only when their kind is still the import default
  (`first-degree`) or `stranger`. Message content is never copied into the database.
- `Jobs/Job Applications.csv`: `Application Date,Contact Email,Contact Phone Number,Company Name,Job Title,Job Url,
  Resume Name,Question And Answers`; date like `4/14/22, 9:32 AM`. Each row: `upsert_job` (source `linkedin-history`),
  an application (stage `applied`, channel `linkedin`, `resume_variant` = Resume Name, `created_at` = application
  date, `next_action_at` empty), job status `applied`. Questions and answers (`question:answer | question:answer`) are
  collected into the answers file below.
- `Jobs/Saved Jobs.csv`: `Saved Date,Job Url,Job Title,Company Name`: `upsert_job` (source `linkedin-saved`), label +1
  unless already labelled.
- `Company Follows.csv`: `Organization,Followed On`: company tier `watching` when its tier is `discovered` or empty.
- `Job Applicant Saved Screening Question Responses*.csv` (`Question,Answer`) and `Jobs/Job Applicant Saved
  Answers.csv`: write `profile/answers.linkedin.toml` (a table of question -> answer; newest answer wins), for the agent
  to merge into `answers.toml`. File mode 600.
- `SavedJobAlerts.csv` (`ALERT_PARAMETERS,QUERY_CONTEXT,SAVED_SEARCH_ID`; QUERY_CONTEXT holds `keywords=...`) and
  `Jobs/Job Seeker Preferences.csv` (`Locations,...,Job Titles,...`, values separated by ` | `): nothing is written;
  the result's `suggestions` lists `{"roles": [...], "locations": [...], "keywords": [...]}` for the onboarding skill.
- `Invitations.csv`: count only (`invitations_sent`, `invitations_received`).

## E. Stale jobs and health from state  (agent "upkeep")
Files: `jh/cmd_source.py`, `jh/cmd_scan.py` (only the `verify` command and a new `prune` command; do not touch `scan` or
`score`), `bot/routines.sh`, tests `tests/test_sources.py`, `tests/test_verify.py`, `tests/test_prune.py` (new).

1. `jh source health` reads `profile/sources.state.json` only: a source fails when its `last_error` is set, or its
   `last_ok` is missing or older than 2 days (scans have not been running for it). `--run` keeps the old behaviour
   (run every active source and record). Exit 2 when any fails; the JSON lists each with its reason.
2. `jh verify --stale [--limit N]` (default 40): re-check the jobs a person may still see: status `new` or
   `shortlisted`, `fit >= fit_bar`, freshness not `closed`, `verified_at` missing or older than 72 hours, best fit first.
3. `jh prune [--days 30] [--dry-run]`: delete jobs nobody needs: no application, no label, status `new`, `skipped` or
   `archived`, and either freshness `closed`/`likely_closed` or `last_seen` older than `--days`. Never delete
   shortlisted/applying/applied or labelled jobs or jobs with an application. Events are kept (they are the log).
   Result `{"deleted": n, "kept_reasons": {...}}`; `--dry-run` counts only.
4. `bot/routines.sh`: `sources` routine runs `jh source health` (state only); `recheck` runs
   `jh verify --due && jh verify --stale`; add `prune` daily at 03:30 running `jh prune`.
