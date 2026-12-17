# P1 spec: jh data commands and tools (wave 1)

Read `docs/P0-jh-spec.md` and `AGENTS.md` first (stdlib only, unittest, TDD, `--json` on every command, exit codes
0/1/2, UTC `Z` timestamps, WAL db). The schema is in `jh/db.py`. Helpers are in `jh/shared.py`
(`UsageError`, `open_db`, `require_workspace`, `emit`). Rule refusals raise `act.Refused` (exit 2); bad input
raises `UsageError` or `LookupError` (exit 1). Handlers return a dict; `emit` prints it.

## Conventions for a command module
- File `jh/<module>.py` defines `register(commands, common)`: add subparsers with `parents=[common]` and
  `set_defaults(handler=fn)`. The stub files already exist and are already in `COMMAND_MODULES` in `jh/cli.py`.
  **Do not edit `cli.py`, `shared.py`, `db.py`, `prefs.py`** (unless your section says so).
- Handlers: `home = require_workspace(args)`; `with open_db(home) as conn:` ... (the context manager commits).
- Tests: `tests/test_<module>.py`, each test runs the real CLI with `subprocess` against a temp workspace made with
  `jh init` (copy the `run_jh`/`run_json` helpers from `tests/test_act.py`). Write the tests first and watch them fail.
- Simple, flat, readable code. No classes unless clearly needed. Parameterized SQL only (never f-string values).
- Only keys in a fixed allow-list may be set by `set KEY=VALUE` commands; unknown keys exit 1.

---
## Part A: `jh/cmd_jobs.py` and `jh/jobs_store.py` (companies, jobs, applications)
(You may also edit `jh/act.py` for the cooldown rule below.)

### jobs_store.py
- `normalize_url(url)`: lowercase scheme and host; drop the fragment; drop tracking params (`utm_*`, `ref`, `refid`,
  `trk`, `trackingid`, `gh_src`, `source`, `src`, `lipi`, `eBP`); sort the remaining params; strip a trailing `/`
  unless the path is just `/`.
- `upsert_company(conn, name) -> company_id`: get or create by name (case-insensitive), tier `discovered`.
- `upsert_job(conn, url, title=None, company=None, source=None, **fields) -> (job_id, created)`:
  - `canonical_url = normalize_url(url)`. If it exists: set `last_seen`, add `source` to the comma-separated
    `sources`, fill only empty columns from `fields`; return `(id, False)`.
  - Cross-source duplicate: `content_hash = sha256("title|company|location" lowercased, whitespace collapsed)`.
    If a different URL has the same hash, treat it as the same job: add the source, keep the first URL, `(id, False)`.
  - Otherwise insert (title required, else `UsageError`), `first_seen = last_seen = now`, company via
    `upsert_company`. Allowed `fields`: any `jobs` column except id, canonical_url, company_id, content_hash,
    first_seen, last_seen, sources.

### Commands
- `jh company add NAME [--tier T] [--ats A] [--slug S] [--careers-url U] [--type TYPE] [--notes N]` (upsert by name;
  tier must be one of target|watching|discovered|avoid), `jh company list [--tier T]`,
  `jh company show NAME` (the row plus counts of jobs, contacts, applications),
  `jh company set NAME KEY=VALUE...` (keys: tier, ats, slug, careers_url, employer_type, status, cooldown_until,
  card_path, notes).
- `jh add URL [--title T] [--company C] [--location L] [--country C] [--remote 0|1] [--comp-text T] [--exp-text T]
  [--posted-at ISO] [--description-file PATH] [--source S]` -> `{"id", "created"}`.
- `jh list [--status S] [--min-fit N] [--company C] [--freshness F] [--limit N]` (default 20): order by fit desc
  (nulls last) then first_seen desc; each item has id, title, company, location, fit, ghost, freshness, status, url.
- `jh show ID` -> the full row, `company` name, and its application if any.
- `jh mark ID STATUS` (new|shortlisted|skipped|applying|applied|archived) and `jh label ID +1|-1|0`; both also log
  an inbound event (`act.log_event`, kinds `job_status`, `job_label`) with a short summary.
- `jh app new JOB_ID [--channel C] [--variant V]`: one application per job (return the existing one if present),
  sets the job status to `applying`. `jh app stage ID STAGE [--note N]`: stages `preparing, applied, screening,
  assessment, interview, offer, accepted, rejected, withdrawn, ghosted`; on `applied`: job status `applied` and
  `next_action_at = now + 3 days` (the follow-up); on `rejected`: set the company's `cooldown_until = now + 180 days`
  and `status = 'cooldown'`; every change logs an inbound event kind `app_stage`. `jh app list [--stage S]`.
  `jh app set ID KEY=VALUE...` (keys: channel, resume_variant, archive_path, assessment_due, offer_expires,
  next_action_at; the three dates must parse as ISO-8601 `Z` timestamps or `YYYY-MM-DD`, stored as `...T00:00:00Z`).

### Cooldown rule (in act.propose)
If `kind == "apply"` and the target is `job:<id>`, and that job's company has `cooldown_until` in the future,
raise `Refused("company <name> is in cooldown until <date>")`. Write the test first.

### Tests to include
URL normalization cases; duplicate URL; duplicate across sources by hash; company tiers; list ordering and filters;
app stage side effects (follow-up date, cooldown); cooldown refusal; unknown `set` key exits 1.

---
## Part B: `jh/cmd_people.py`, `jh/cmd_gigs.py`, `jh/cmd_due.py`

### Contacts (`cmd_people.py`)
Kinds: `ex-colleague, alumni, first-degree, second-degree, recruiter-agency, recruiter-inhouse, hiring-manager,
leader, stranger`. Referral tier rank (best first): ex-colleague, alumni, first-degree, second-degree,
recruiter-inhouse, hiring-manager, leader, recruiter-agency, stranger.
- `jh contact add NAME [--company C] [--title T] [--kind K] [--strength 0-10] [--profile-url U] [--email E]
  [--can-refer TEXT] [--notes-path P]`: upsert by `profile_url` if given, else by (name, company), case-insensitive.
  Company title are "as of now": set `as_of`. Create the company row (tier `discovered`) if new: write your own
  small helper for this (do not import from jobs_store; it is being written in parallel).
- `jh contact list [--company C] [--kind K] [--limit N]`, `jh contact show ID`,
  `jh contact set ID KEY=VALUE...` (keys: company, title, kind, strength, profile_url, email, can_refer, reference,
  do_not_contact, notes_path), `jh contact touch ID` (sets `last_contact` now and logs an inbound event
  `contact_touch`).
- `jh contact path JOB_ID`: contacts whose company is the job's company, excluding `do_not_contact`, ordered by
  referral tier rank, then strength desc, then last_contact asc (never-contacted first). Return up to 10, each with
  `tier` (the kind) and `reason` (one short sentence). If none: `{"contacts": [], "hint": "no known contact at <company>"}`.
- `jh contact import-linkedin CSV`: LinkedIn's `Connections.csv` has a few note lines before the header row; find the
  row that starts with `First Name`. Columns: First Name, Last Name, URL, Email Address, Company, Position,
  Connected On. Upsert each as kind `first-degree`, strength 3, `as_of` = the file's mtime date (or `--as-of DATE`).
  Idempotent. Report `{"new": n, "updated": n, "skipped": n}` (skip rows with no name).

### Gigs (`cmd_gigs.py`)
Statuses: found, proposed, won, active, invoiced, paid, closed.
- `jh gig add URL [--platform P] [--client C] [--budget B] [--rate R] [--client-quality 0-10] [--fit 0-100]`
  (upsert by url), `jh gig list [--status S]`, `jh gig set ID KEY=VALUE...` (keys: platform, client, budget, rate,
  client_quality, fit, status, proposal_path, hours, amount, currency, due), 
  `jh gig invoice ID --no N --amount A --currency C --due DATE` (sets invoice fields, status `invoiced`),
  `jh gig paid ID` (sets `paid_at` now, status `paid`).

### Due list (`cmd_due.py`)
`jh due [--wake]`: collect (1) applications with `next_action_at <= now` whose stage is not accepted, rejected,
withdrawn or ghosted; (2) applications with `assessment_due` within the next 48 h; (3) `offer_expires` within the
next 72 h; (4) events in state `proposed` that expire within 6 h; (5) gigs with status `invoiced` and `due <= now`
(overdue invoices). Return the five lists plus `count`. With `--wake` and `count > 0`, run the wake command: the
env var `JH_WAKE_CMD` (default `pots wake --from jh-due --note`), split with `shlex`, with one extra final argument
(a one-line summary such as `3 items due: 1 follow-up, 1 assessment, 1 overdue invoice`); no shell. A failing wake
command exits 1. With `--wake` and `count == 0`, run nothing.

### Tests to include
Contact upsert twice; path ordering across kinds and strength; do_not_contact excluded; LinkedIn CSV with the
leading note lines, blank company, rerun idempotent; gig lifecycle; `due` with seeded rows for each of the five
lists and `JH_WAKE_CMD` pointing at a small script that records its arguments (assert it ran once with the summary,
and not at all when nothing is due). Insert seed rows for tests directly with `sqlite3` (the other part's commands
may not exist yet).

---
## Part D: `jh/cmd_tools.py` (comp, claims, pdfcheck)

### `jh comp` (India CTC to cash)
Args: `--fixed N` (annual fixed pay in INR, the CTC fixed part including employer retirals), `--variable N`
(target variable, default 0), `--payout F` (expected payout fraction 0-1, default 0.8), `--joining-bonus N`,
`--retention N`, `--esop-value N`, `--esop-years N` (default 4), `--esop-discount F` (default 0.5),
`--basic-pct F` (basic as a fraction of fixed, default 0.4), `--epf capped|full` (default `full`), `--country india`
(the only one supported now; others exit 1 with "net pay not computed for <country> yet").
Rules (rates, slabs, deduction, rebate, cess, professional tax, EPF wage ceiling, gratuity rate) live in a TOML
string `DEFAULT_RULES` in the module and are overridden by `pay/india_rules.toml` in the workspace when it exists.
`jh comp --show-rules` prints the rules in use and `jh comp --write-rules` writes the default file if absent.
The default rules carry a comment `# VERIFY against the current Finance Act every April` and these values:
new-regime slabs (annual taxable income): 0-400000 0%, 400000-800000 5%, 800000-1200000 10%, 1200000-1600000 15%,
1600000-2000000 20%, 2000000-2400000 25%, above 2400000 30%; standard deduction 75000; rebate: no tax if taxable
income <= 1200000; cess 4%; professional tax 2400 a year; employer EPF 12% of basic (`capped`: of min(basic/12,
15000) a month); gratuity 4.81% of basic.
Computation: `basic = fixed * basic_pct`; `epf = 12% of basic` (or capped); `gratuity = 4.81% of basic`;
`cash_fixed = fixed - epf - gratuity`; `variable_expected = variable * payout`;
`year1_cash = cash_fixed + variable_expected + joining_bonus + retention`;
`steady_cash = cash_fixed + variable_expected`; `esop_annual = esop_value * esop_discount / esop_years`;
`taxable = steady_cash - standard_deduction`; `tax` from the slabs (zero under the rebate), plus cess;
`in_hand_monthly = (steady_cash - epf_employee - tax - professional_tax) / 12` where `epf_employee = epf`.
Output every intermediate figure as a number (rounded to 2 decimals) plus `rules_source` (`default` or the file).
**Worked example the test must assert** (`--fixed 3000000 --basic-pct 0.4 --epf full`, no variable): epf 144000,
gratuity 57720, cash_fixed 2798280, taxable 2723280, tax before cess 396984, tax with cess 412863.36,
in_hand_monthly within 1 of 186584.72.

### `jh claims FILE [--source PATH ...]`
Checks a draft (resume, cover letter, message) against the master CV. Default sources: `profile/master_cv.md` plus
`profile/answers.toml` and `profile/stories.md` when they exist; a missing master CV is a usage error (exit 1).
Extract from the draft every number with a unit or symbol (`%`, `$`, `₹`, `€`, `£`, `k`, `M`, `B`, `LPA`,
`lakh`, `crore`, `x`, `years`, `months`, `bps`) and every four-digit year (1990-2039); ignore bare 1-2 digit
numbers (list numbering). Normalise (lowercase, drop commas and spaces) and search the normalised source text.
Output `{"checked": n, "unsupported": [{"claim": "...", "line": n}]}` and exit 2 when any is unsupported.
Tests: all supported -> exit 0; an invented `$9M` -> exit 2 naming it and the line; list numbers ignored.

### `jh pdfcheck PDF [--max-pages N]` (default 2)
Uses `pdftotext -layout` and `pdfinfo` via `subprocess` (no Python PDF library). Checks: text length >= 300
characters, pages <= max, an email address present, a phone-like number (7+ digits) present, replacement
characters (`�`) under 1% of the text. Output `{"pages", "chars", "checks": {name: bool}}`; exit 2 if any
check fails; exit 1 if the tools are missing. Tests build a tiny PDF by writing raw PDF bytes in the test helper
(no libraries) and skip with a clear message if `pdftotext` is absent.
