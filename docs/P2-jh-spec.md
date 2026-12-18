# P2 spec: scoring, scan, verify, sources (wave 2)

Same conventions as `docs/P1-jh-spec.md` (read it, `docs/P0-jh-spec.md`, `AGENTS.md`). Stdlib only, unittest, TDD,
`--json`, exit codes 0/1/2. Depends on `jh/jobs_store.py` (`upsert_job`, `normalize_url`) and the `jobs` table. Do not
edit `cli.py`, `shared.py`, `db.py`, `act.py`, `jobs_store.py` or `cmd_jobs.py`; the stubs `cmd_scan.py` and
`cmd_source.py` are already registered. Modules: `jh/wsparse.py`, `jh/score.py`, `jh/sources.py`, `jh/cmd_scan.py`
(commands `scan`, `verify`, `score`), `jh/cmd_source.py` (command `source`).

External programs are called by name from env vars so tests can fake them: `JH_WS` (default `ws`) is the web
tool, `JH_WAKE_CMD` (default `pots wake --from jh-scan --note`) the wake command. Split commands with `shlex`;
never use a shell. Each external call has a timeout (default 300 s; `JH_TIMEOUT` overrides).

## wsparse.py: parse the text `ws jobs` prints
Real samples are in `tests/fixtures/ws_jobs_sample.txt` (Naukri, foundit, Workday, LinkedIn, Indeed). Shape:
`sources: ...` summary line, blank lines, `== <source> ==` headers, then one job per line, fields separated by
` · `, the last field is the URL. `parse_ws_output(text, now=None) -> {"jobs": [...], "warnings": [...]}`.
Each job: `title` (first field), `company` (second), `url` (last field starting with `http`), `source` (header name),
and where recognised: `location` (the first remaining field that is not one of the others), `remote` (location
or a field says remote), `exp_text` (like `5-10 Yrs`, `3-5 Years`), `posted_at` (ISO `Z`; from relative text like
`27 minutes ago`, `2 days ago`, `Just Now`, `Few Hours Ago`, `Posted Today`, `Posted 6 Days Ago`, `21 minutes ago`,
relative to `now`), `comp_text` (a field with `₹`, `$`, `LPA`, `lakh`, `k` pay or `Not disclosed`; store
`Not disclosed` as empty), `type` (Full time, Part time, Contract, Internship), `skills` (the `skills: a, b` field
as a list). Lines starting with `LOGIN NEEDED` or `ws:` become warnings. Never raise on odd lines: skip and warn.
Tests use the fixture file and small hand-written lines.

## score.py: pure functions
`fit(job, search, now) -> (score 0-100, reasons[list of str])` where `job` is a dict of jobs-table columns plus
`company_tier`, and `search` is the `[search]` preferences table. **Missing data never excludes**: an unknown value
scores a neutral 0.5 for that part. **Exclusions** (score 0, reason starts `excluded:`) only on stated
contradictions: a dealbreaker word in the title or description; `company_tier == "avoid"`; stated country not in
`countries` while the job is not remote and `remote_ok` is false; stated pay maximum below `comp_floor`; stated
minimum years above `max_years`. Weights (sum 100): role match 30 (best fraction of a target role's words found in
the title; no targets set -> neutral), skills 25 (fraction of the user's skills found in skills+title+description),
experience fit 10 (user range overlaps the job's `exp_text` range -> 1, within 2 years -> 0.5), location 10
(preferred city in location, or remote and `remote_ok` -> 1; unknown -> 0.5; otherwise 0.2), pay 10 (stated and
>= floor -> 1; unknown 0.5), company 10 (in `companies` list or tier `target` -> 1; otherwise 0.5), recency 5
(<=2 days 1, <=7 0.7, <=30 0.4, older 0.2, unknown 0.5). Every part adds a short reason such as
`role 30/30: matches "machine learning engineer"`.
`ghost(job, now) -> (score 0-100, reasons)`: add points, cap 100: age over 45 days +20, over 60 +30 (instead);
freshness `likely_closed` +30, `closed` +40; description under 200 chars +10; title containing one of
`walk-in, urgent hiring, multiple openings, work from home, earn` +15; employer type `consultancy` or `staffing` +15;
description or title containing `registration fee`, `security deposit`, `pay fees`, `training fee`, `refundable`
+50 with reason `scam signal`; no pay and no description +10.
Tests are table-driven; include the exclusion rules and the neutral-on-missing-data rule.

## sources.py and `jh source`
The registry is `profile/sources.toml` (array of tables), state is `profile/sources.state.json`
(`{name: {last_ok, last_error, runs, found, kept}}`). Entry:
```toml
[[source]]
name = "naukri-ml-blr"
kind = "ws"            # ws | company | script
args = 'jobs "machine learning engineer" --in Bangalore --sources naukri,foundit --days 3'   # kind ws: given to JH_WS
company = ""           # kind company: runs `ws jobs --company NAME --query Q`
query = ""
command = ""           # kind script: an executable that prints text in the ws format
serves = ["India", "ML roles"]
active = true
```
Write a tiny TOML writer for exactly this shape (strings, bools, lists of strings) and a test that round-trips.
Commands: `jh source add NAME --kind ws --args "..." [--serves X ...]` (also `--company C --query Q`,
`--command CMD`), `jh source list`, `jh source test NAME` (run it, parse, report `{"count", "sample": first 3
titles, "warnings"}`, writes nothing to the database), `jh source retire NAME`, and `jh source health [--active-only]`
(test every active source; record state; return `{"failing": [{name, error}], "ok": n}`; exit 2 if any fail).
A source "fails" when the command exits non-zero, times out, prints a `LOGIN NEEDED` warning, or returns zero jobs
while its last successful run returned some.

## `jh scan [--source NAME] [--wake-if N] [--no-verify] [--dry-run]`
Exclusive non-blocking `fcntl.flock` on `scan.lock` in the workspace: if another scan holds it, print
`{"skipped": "already running"}` and exit 0. For every active source (or the one named): run it, parse, then for each
item `upsert_job`. Then score **every unscored job** (the new ones, and any a stopped scan stored but never scored)
and store `fit`, `ghost`, `reasons` (JSON); then verify (unless `--no-verify`) only the jobs that clear the bar, since a
page check is slow, and score those again. A failing source is recorded and skipped, never fatal. Result: per-source
`{found, new}`, and `above_bar`: the scored jobs with `fit >= fit_bar`, `ghost <= ghost_ceiling` and freshness not closed or likely_closed (id, title,
company, fit, ghost, url). If `--wake-if N` and `len(above_bar) >= N`, run the wake command with one extra
argument: `"<n> new jobs above the bar: <first three titles>"`. `--dry-run` parses and counts but writes nothing.
Per-source state is updated after each run.

## `jh verify [JOB_ID | --due | --sample N]`
Runs `JH_WS jobs --url URL --follow` for the job. `judge_freshness(output, exit_code, url)` (pure, tested) returns
`(freshness, reason)`: non-zero exit -> `unverified`; output (case-insensitive) containing any of `no longer
accepting`, `no longer available`, `position has been filled`, `job is closed`, `this job has been closed`,
`no longer open`, `page not found`, `404`, `expired` -> `closed`; output containing `company's own posting` and not
`not found` -> `verified_open`; a host among `myworkdayjobs.com, greenhouse.io, lever.co, ashbyhq.com,
smartrecruiters.com, workable.com, recruitee.com, oraclecloud.com` with at least 300 characters of output ->
`verified_open`; anything else -> `unverified`. Store `freshness` and `verified_at` (not for plain failures). When a
job turns `closed` and has an application in a non-final stage, log an inbound event kind `job_closed`.
`--due`: jobs with status shortlisted/applying/applied whose `verified_at` is empty or older than 24 hours.
`--sample N`: N random jobs currently `verified_open`; re-verify; return `{"checked", "still_open", "open_rate"}`;
exit 2 when `open_rate < 0.9` (the weekly health routine uses this).

## `jh score [JOB_ID | --unscored]`
Computes and stores fit, ghost and reasons for one job or all jobs with no fit yet (company tier from the
companies table; `[search]` from `prefs.load`).

## Tests
wsparse on the fixture and edge lines; score tables; sources round-trip and health (using a fake `JH_WS` script that
prints the fixture, or fails, or prints `LOGIN NEEDED`); scan end to end with the fake `ws` (new jobs inserted,
second scan inserts none, a dead source does not stop the others, the lock makes a second concurrent scan exit
cleanly with `skipped`, `--wake-if` runs the fake wake command exactly once, `--dry-run` writes nothing); verify with
fake outputs for each freshness case, `--due`, `--sample` and the 0.9 exit rule.
