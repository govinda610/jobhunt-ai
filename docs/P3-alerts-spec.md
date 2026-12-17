# P3 spec: `jh alerts` (job-alert emails as a job source)

Job boards email the person digests (Hirist, Naukri, Indeed, LinkedIn, foundit; more later). `jh alerts` reads those
emails from Gmail through `gws`, extracts each job, and prints them in the same line format as `ws jobs`, so it is
registered as an ordinary source and `jh scan` dedupes, verifies and scores them with everything else:

    jh source add gmail-alerts --kind script --command "jh alerts --days 3" --serves India

It is read-only: it never marks, moves or deletes mail.

## Command
```
jh alerts [--days N] [--json] [--home PATH]       default --days 3
```
- Default output (no `--json`): the `ws jobs` text format that `jh/wsparse.py` parses (read `wsparse.py` and
  `tests/fixtures/ws_jobs_sample.txt`; reuse the same field order `title · company · location · comp · experience ·
  posted · skills: ... · url`, omitting empty fields exactly as wsparse expects). One `== <board> ==` header per board
  (`hirist`, `naukri`, `indeed`, `linkedin`, `foundit`), so each job's `sources` is the real board. First line
  `sources: hirist: 12, naukri: 3, ...`. Print nothing else on stdout; diagnostics go to stderr.
- `--json`: `{"messages": N, "jobs": [{"board", "title", "company", "location", "experience", "comp", "url",
  "message_id"}], "skipped": [{"message_id", "from", "subject", "reason"}]}`.
- Exit 0 when Gmail was read (even if nothing found). Exit 1 when `gws` fails or is missing (message on stderr).
- Stateless: running twice prints the same jobs; `jh scan` dedupes. Module-level code, no files written.
- `gws` is called through the env var `JH_GWS` (default `gws`), so tests use a fake. `gws` prints the line
  `Using keyring backend: keyring` before its JSON: skip to the first `{`.
- Fetch: `gws gmail users messages list --params '{"userId":"me","q":Q,"maxResults":100}'` with
  `Q = newer_than:{days}d (from:hirist.com OR from:naukri.com OR from:indeed.com OR from:linkedin.com OR
  from:foundit.in OR from:monsterindia.com)`, then per id `... messages get --params '{"userId":"me","id":ID,
  "format":"full"}'`. The HTML body is the `text/html` part (walk `payload.parts` recursively; `body.data` is
  base64url). A part is optional: a message with no HTML is skipped with a reason.

## Parsers (pure functions, one per sender family; `parse(sender_address, subject, html) -> list[job]`)
Convert the HTML to text lines (drop script/style, newline at block-level closings, unescape entities, collapse
whitespace, drop empty lines and zero-width characters) and read the anchors. Study real examples before writing:
`/tmp/alertbodies/*.html` hold one real sample per sender (private: **never copy text, names, tokens or links from
them into any file in the repo**; fixtures are synthetic, see Tests).
- **hirist** (`info@hirist.com`, `info@jobfeed.hirist.com`): job links are tracker links
  `https://postoffice.hirist.com/CL0/<percent-encoded real URL>/1/...`. The real URL (the encoded part, decoded once,
  `?query` dropped) is `https://www.hirist.com/j/<slug>-<id>`. Only `/j/` links are jobs (`/course/` and unsubscribe
  are not). Two layouts: the "jobfeed" digest (anchor text `Title Company · 4-9 Yrs · Noida/Gurgaon`; look at the HTML
  for the separate title/company/experience/location elements) and the "picks" digest (anchor text
  `Company - Title (6-9 yrs)`, the location on the next line). The same job often appears more than once in one mail:
  emit it once.
- **naukri** (`naukrialerts@naukri.com`, `jobalert@naukri.com`, `toptier@naukri.com`): one-job mails list
  `company / rating / title / location / salary / experience / View & apply`; multi-job and "early access" mails list
  `title / location / salary / 'descriptor' / View opportunity`. Links are `dl.naukri.com?data=<percent-encoded JSON>`:
  decode the JSON and, if it holds a job id or URL, build `https://www.naukri.com/job-listings-<jobid>`-style or use
  the URL it contains; otherwise keep the tracker link as the url. For "early access" roles the company is the
  quoted descriptor (that is all the mail gives). Mails that are not job lists ("Recruiters are searching...",
  event invites) yield nothing: skip with reason `no jobs`.
- **indeed** (`donotreply@match.indeed.com`): one job: subject `Title @ Company`, body lines Title / Company / Location;
  url = the "View job" anchor (a `cts.indeed.com` redirect; keep it).
- **linkedin** (`jobs-noreply@linkedin.com`): anchors to `/comm/jobs/view/<id>/`; the canonical url is
  `https://www.linkedin.com/jobs/view/<id>/`. Under each: `Title`, `Company · Location (mode)`. The mail "your
  application was sent to X" lists the job the person applied to first, then "similar jobs": emit only the similar
  jobs (the first job is not new). Other LinkedIn mails (messages, archives) yield nothing.
- **foundit** (`jobmessenger@monsterindia.com`): blocks `Title / Company / Location / Apply now|Quick Apply`; the
  url is that block's `Apply now` anchor (a login token link: keep it, it is the only link).
- Any other sender: skipped with reason `unknown sender`. Marketing mails of a known sender that yield no job: skipped
  with reason `no jobs`.
A parser never raises on odd HTML: it returns what it found (possibly nothing).

## Files
`jh/mailalerts.py` (gws fetch + the parsers, pure parsing separate from fetching), `jh/cmd_alerts.py` (`register`),
register `cmd_alerts` in `COMMAND_MODULES` in `jh/cli.py` (the only edit allowed outside your own files).

## Tests (TDD, unittest, stdlib)
- `tests/fixtures/alerts/<board>*.html`: **synthetic** minimal emails (invented companies such as Acme Robotics,
  invented tokens like `abc123`, no real names) that reproduce each real structure above. Include the Hirist tracker-link
  encoding, a LinkedIn "application sent" mail, a Naukri one-job and a multi-job mail, a foundit block list, an Indeed
  mail, one marketing mail and one unknown sender.
- `tests/test_alerts.py`: parser unit tests per board on those fixtures (exact titles/companies/urls); end to end
  through the CLI with a fake `JH_GWS` script that serves `messages list` and `messages get` from the fixtures
  (base64url-encode the HTML), checking text output parses with `wsparse` and `--json` skip reasons; `gws` failing
  exits 1; and that `jh scan` with a `script` source running `jh alerts` stores the jobs (copy the scan test
  helpers from `tests/test_scan.py`; use the fake gws through the environment).
- Do not call the real `gws` in tests.

## Rules
Read `docs/P2-jh-spec.md`, `jh/wsparse.py`, `jh/sources.py`, `jh/cmd_scan.py`, `jh/shared.py` and `tests/test_scan.py`
first. Do not edit files other than the ones named above. No git commands, no installs, no network. Do not send,
mark or modify any mail.
