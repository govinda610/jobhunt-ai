# P4 spec: review fixes (wave 1)

Conventions as before (`AGENTS.md`, `docs/P0-jh-spec.md`): stdlib only, unittest, TDD (write the failing test first and
watch it fail), every command `--json`, exit codes 0 / 1 usage / 2 rule refusal, UTC `Z` times, small flat functions.
The agent that runs `jh` must be able to **maintain the knowledge itself**: synonyms and company groups are data it
edits, not code.

## A. Companies: exact name, normalized key, groups; no company-wide cooldown  (agent "companies")
Files: `jh/db.py`, `jh/jobs_store.py`, `jh/cmd_jobs.py`, `jh/cmd_people.py`, `jh/act.py`, tests
`tests/test_companies.py` (new), and the existing tests these change (`tests/test_jobs.py`, `tests/test_people.py`,
`tests/test_jobs_store.py`).

1. **Migration 2.** `db.MIGRATIONS` may hold SQL strings or Python callables `(conn) -> None`; `migrate` runs either
   inside one transaction and bumps `user_version`. Migration 2 adds `companies.name_key TEXT` (indexed, not unique)
   and `companies.parent_id INTEGER REFERENCES companies(id)`; fills `name_key` for existing rows; then **merges rows
   whose key is equal** (keep the lowest id; repoint `jobs.company_id` and `contacts.company_id`; keep the kept row's
   non-empty columns, fill its empty ones from the merged row; delete the merged row). Test it on a database built at
   version 1 with duplicate-key companies.
2. **`name_key(name)`** in `jobs_store.py` (pure): lowercase; `&` -> `and`; drop punctuation; drop these words wherever
   they appear as whole words: `pvt private ltd limited inc incorporated llc llp plc corp corporation co company gmbh
   ag sa bv nv pte pty`; drop a trailing `india` (or `in`); collapse spaces. Examples: `"DoorWay International Pvt.
   Ltd."` and `"DoorWay International Pvt. Ltd"` -> same; `"PwC India"` -> `"pwc"`; `"Infosys Limited"` -> `"infosys"`;
   `"Walmart Global Tech India"` -> `"walmart global tech"` (NOT merged with `"walmart"`); `"Tech Mahindra"` and
   `"Mahindra Group"` stay different. Words like tech, global, group, services, solutions, labs are KEPT: different
   arms of a group are different companies (own reviews, pay, roles).
3. **One lookup everywhere.** `find_company` matches exact name (NOCASE) first, else `name_key`. `upsert_company` uses it
   and stores `name_key`. `cmd_people.company_id_for` is deleted and callers use `jobs_store.upsert_company` (set tier
   `discovered` default as today).
4. **Groups.** A company may have one `parent_id` (Walmart Global Tech -> Walmart). The group of a company = its root
   (follow `parent_id` up, max 5 steps, stop on a cycle) plus every company whose root is that root. Commands:
   - `jh company link CHILD PARENT` (creates PARENT if new; refuses a link that would make a cycle: exit 1),
   - `jh company unlink CHILD`,
   - `jh company group NAME` -> `{"root": ..., "members": [{id, name}]}`,
   - `jh company suggest-groups [--limit N]` -> pairs `(child, parent)` where the parent's `name_key` is a whole-word
     prefix of the child's key (`walmart` / `walmart global tech`) and the child has no parent yet. It suggests only;
     the agent decides and runs `link`. `company show` adds `parent` and `children` (names).
5. **Referral path over the group.** `jh contact path JOB_ID` ranks contacts at any company in the job company's group.
   Each entry gets `company` (the contact's company name) and `same_company` (bool). Order: tier first (as today), then
   `same_company` before other group members, then strength. The hint when empty names the group root.
6. **Cooldown is not company-wide.** Remove the automatic cooldown on `app stage ... rejected` (no `cooldown_until`, no
   status change). `act.propose` for `apply` on `job:N` no longer refuses because of past rejections; instead its result
   gets `"history"`: earlier applications at any company in the job's group (`{application_id, title, company, stage,
   updated_at}`), newest first, empty list when none. It still refuses (exit 2) when the company or its group root has
   an explicit `cooldown_until` in the future (the agent sets that only when a company documents a real policy).
   Update the existing cooldown tests to this behaviour.

## B. Scoring with synonyms and abbreviations  (agent "scoring")
Files: `jh/synonyms.py` (new), `jh/score.py`, `jh/cmd_scan.py` (only the `score` command), tests `tests/test_synonyms.py`
(new), `tests/test_score.py`, `tests/test_scan.py` (only score-command tests).

1. `jh/synonyms.py`: `DEFAULT_GROUPS`, a list of term groups; the first term is the canonical form. Include at least:
   machine learning/ml; artificial intelligence/ai; generative ai/genai/gen ai/gen-ai; large language model/llm/llms;
   natural language processing/nlp; deep learning/dl; computer vision (phrase only); reinforcement learning/rl;
   machine learning operations/mlops/ml ops; data science/ds; senior/sr/sr./snr; junior/jr/jr.; lead/tech lead/tl not
   (keep lead alone); engineer/engg/eng; developer/dev; manager/mgr; associate/assoc; principal/princ; vice president/vp;
   software development engineer/sde; software engineer/swe; machine learning engineer/mle; retrieval augmented
   generation/rag; python/py (only as whole word); kubernetes/k8s; javascript/js; typescript/ts; postgresql/postgres.
   Plus Indian-market words: bengaluru/bangalore/blr; gurugram/gurgaon/ggn; mumbai/bombay; noida; delhi ncr/ncr;
   hyderabad/hyd; chennai/madras; pune. Location groups apply to location matching too.
2. The person's file `profile/synonyms.toml` (optional, the agent writes it) adds groups: `groups = [["agentic ai",
   "ai agents", "agents"], ...]`; a user group whose terms overlap a default group is merged into it. Loader:
   `load_groups(home)`.
3. `canonical(text, groups)`: lowercase; replace each term (whole words, longest terms first, `.` allowed inside a term)
   by its group's canonical form; return the text. Pure.
4. `score.fit` canonicalizes the job title, description, location and the search's roles, skills and locations before
   matching (`fit(job, search, now, groups=DEFAULT_GROUPS)`). `"Sr. ML Engineer"` fully matches role
   `"senior machine learning engineer"`; `"GenAI"` in a description matches skill `"generative ai"`; location
   `"Bangalore"` matches preference `"Bengaluru"`. Dealbreakers are also matched on canonical text.
5. `jh score --all` rescores every job (needed after the person or agent edits synonyms or preferences); `score` and
   scans pass the loaded groups.

## C. Job-alert mail, smarter  (agent "alerts")
Files: `jh/mailalerts.py`, `jh/cmd_alerts.py`, `tests/test_alerts.py`, `tests/fixtures/alerts/` (synthetic only).

1. **Never re-read a mail.** State file `profile/alerts.state.json`: `{"seen": {message_id: first_seen_utc}, "last_run":
   ...}`. By default `jh alerts` fetches only messages not in `seen` (list ids, subtract seen, read the rest), and adds
   them after a successful run. Prune `seen` entries older than 400 days. `--again` ignores the cache (for inspection).
   `--days` still bounds the Gmail query. A run that fails writes nothing.
2. **Pace instead of retrying.** Reads go through one rate limiter: at most `READS_PER_SECOND = 4` gws calls started per
   second across the worker threads (stdlib `threading.Lock` + `time.monotonic`). Keep the quota retry as the safety
   net. Test the limiter as a pure unit with an injected clock.
3. **New senders** (study real examples first, read-only, from Gmail with `gws gmail users messages list/get`; keep
   them only under a new private directory in /tmp and **never copy any real text, names, ids or links into the repo**;
   fixtures are synthetic):
   - LinkedIn job-alert digests from `jobalerts-noreply@linkedin.com` (board `linkedin`; canonical url
     `https://www.linkedin.com/jobs/view/<id>/`).
   - Recruiter mails relayed by Naukri: sender address ends `@naukri.com` and the local part is not one of the known
     alert senders, subject like `✉️ Job | <Title> in <Location>` (board `naukri`). Also capture the recruiter: name
     from the From display name, company from the body when stated.
   - LinkedIn InMail from `inmail-hit-reply@linkedin.com`: a recruiter's message about a role (board `linkedin`): the
     job when the mail names one with a link; always the recruiter (name, title/company when stated, profile link).
   In `--json`, jobs may carry `"recruiter": {"name", "company", "title", "profile_url", "email"}` (absent when
   unknown); and a top-level `"recruiters"` list collects recruiter mails even when they name no job. The text output
   (ws format for `jh scan`) is unchanged.
4. Senders still unknown keep the `unknown sender` skip reason.

## Rules for every agent
Read `AGENTS.md`, `docs/P0-jh-spec.md`, `docs/P1-jh-spec.md`, `docs/P2-jh-spec.md`, `docs/P3-alerts-spec.md`, this file,
and the code you change. Edit only your files. Other agents work in parallel on the other parts: if the full suite
fails only in their test files, say so and move on. No git commands, no installs, no network except (agent "alerts")
read-only Gmail. Final reply: files changed with `wc -l`, the last 12 lines of your tests, the full-suite result, and
every deviation from this spec with the reason.
