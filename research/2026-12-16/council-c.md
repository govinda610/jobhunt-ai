# Council Member C Review: JobHuntAI v6 Draft

## 1. Verification: web-search-mcp (`ws` CLI and server)

- **ws CLI (`ws`):** **CONFIRMED.** Stdlib-only Python script talking to `MCP_URL` (default `http://127.0.0.1:8765/mcp`). Supports `ws jobs`, `ws reviews employer`, `ws news`, `ws browse`, `ws watch` (via `TOOL_WORDS` -> `ws call watch`), `ws call`, `ws find`, `ws help`. Caps stdout at `WS_MAX_CHARS` (6000) and spills full text to `/tmp/ws/NNNN.txt`.
- **Job sources & groups (`jobs.py`):** **PARTIALLY WRONG (count).** Plan says "53 sources". Actual `len(jobs.SOURCES)` is **41** sources + **12** `GROUPS` (`ch`, `uk`, `sg`, `au`, `us`, `ae`, `fr`, `india`, `internships`, `freelance`, `remote`, `startups`) = 53 keys total. `india` group has 12 boards (`linkedin`, `naukri`, `indeed`, `glassdoor`, `foundit`, `shine`, `hirist`, `iimjobs`, `apna`, `timesjobs`, `unstop`, `internshala`). `freelance` group has `upwork`, `freelancer`, `truelancer`, `alignerr` (`guru` is in `SOURCES` though not in `GROUPS['freelance']`).
- **ATS registry (`jobs_companies.json`):** **CONFIRMED.** Contains **134** entries (e.g. Accenture/workday, Adobe/workday, Affirm/greenhouse), plus dynamic `jobs-companies-found.json`.
- **Detail, follow, salary, interviews, company search (`jobs.py`):** **CONFIRMED.** `ws jobs --url URL --follow` (`job_detail(follow=True)`), `ws jobs ROLE --company NAME --salary` (`salary()` via levels.fyi + AmbitionBox), `ws jobs ROLE --company NAME --interviews` (`interviews()` via AmbitionBox + Glassdoor), and `ws jobs --company NAME` (`company_search()`) are all implemented and wired in `ws`.
- **Employer reviews (`reviews.py`):** **CONFIRMED.** `reviews.py` maps `"employer": (glassdoor, ambitionbox)` and `ws reviews employer NAME` invokes it.
- **Watches (`alerts.py`):** **CONFIRMED.** `KINDS` includes `"ats_jobs"` and `"jobs"`. Stores `seen` (up to `KEEP_SEEN = 500` keys per watcher) in `state/alerts.db` (SQLite WAL).
- **Personal Google (`personal_google.py`):** **CONFIRMED (read-only).** Wraps `gwscli` with an allowlist (`search_threads`, `get_thread`, `list_events`, `search_files`, `read_file_content`). Plan correctly uses `gws` directly for drafts/sending/calendar writes.
- **Browser approval gate & Telegram bridging (`browser_actions.py`, `hostenv.py`, `ui.py`):** **CONFIRMED WITH EXISTING API.**
  - `BROWSER_CONFIRM` defaults to `"consequential"` and calls `hostenv.ask_or_pending()` (`APPROVAL_WAIT=30s`, `APPROVAL_TIMEOUT=180s`).
  - On macOS it opens an `osascript` dialog; on Linux/server (`_web()`), it puts the request in `hostenv.APPROVALS`, sends a plain-text Telegram message (no inline buttons) pointing to `PUBLIC_URL/?tab=agent`, and waits.
  - **Existing HTTP API:** `ui.py:261-264` *already exposes* `GET /ui/api/approvals` (returns `hostenv.pending()`) and `POST /ui/api/approvals` (`{"id": "...", "allow": true|false}` -> `hostenv.answer()`), gated by localhost (or `MCP_AUTH_TOKEN`) + header `X-Requested-With: web-search-ui`.
  - **Minimal change needed in `ws`:** No new server endpoint is needed! Just (a) raise `APPROVAL_TIMEOUT` (e.g., env `APPROVAL_TIMEOUT=3600`) when used asynchronously with Telegram, and (b) either have Pots/bot poll `GET /ui/api/approvals` or have `hostenv._web()` emit a webhook/inline-button message to Pots, then `POST /ui/api/approvals` on button press.


## 2. Verification: `gws` CLI (`/opt/homebrew/bin/gws`, v0.22.5)

- **Gmail helpers & drafts:** **CONFIRMED.** `gws gmail --help` lists `+triage`, `+watch`, `+send`, `+reply`, `+reply-all`, `+forward`, `+read`. `gws gmail users drafts --help` lists `create`, `send`, `get`, `list`, `update`, `delete`. Drafts can be created with `drafts create` (`--json` raw RFC 2822 base64url payload) and sent later on approval with `drafts send`.
- **Calendar & timezone:** **CONFIRMED.** `gws calendar --help` lists `+insert`, `+agenda`, `events`, `freebusy`. `gws calendar +insert` accepts RFC3339 timestamps with explicit offsets (e.g. `+05:30`), `--attendee`, `--meet`; `gws calendar events insert` accepts full JSON bodies with IANA `timeZone`.
- **People / Contacts:** **CONFIRMED.** `gws people --help` lists `contactGroups`, `otherContacts`, `people`.


## 3. Verification: Pots (`pi-durable-bot`)

Source of truth: the repo's own `docs/` (fetched via `ws fetch` on raw.githubusercontent.com), `src/` (via the GitHub API), `package.json`, and `skills/*/SKILL.md`. Version checked: `package.json` version **0.9.7**, latest release tag **v0.9.7**, dependency `@earendil-works/pi-durable` **1.10.0**, `engines.node >= 24`, license **"MIT AND MPL-2.0"** (the plan says "MIT" — close enough, but MPL-2.0 also applies to parts of the package).

**3.1 Routines `--run` / `--child` / `--note` — CONFIRMED.**
From `docs/schedule.md`:
> "`pots routine add <name> (--every <duration> | --cron "<expr>") (--note "<text>" | --run "<command>" | --child "<brief>" [--model <provider/modelId>] [--thinking <level>]) [--timeout <duration>]`"

> "`--note` wakes the bot with the note at each time. `--run` makes Pots run the command at each time, in the bot's shell, folder and environment, with `POTS_FROM` set to the routine's name. The command decides itself whether to wake the bot with `pots wake` … `--child` starts a child at each time with the text as its brief, without waking the bot; the child decides itself whether to wake it."

Extra facts the plan should know: a cron expression is "in this computer's time zone" (`src/cli/agent.ts`); `--run` commands are killed after 10 minutes by default (`--timeout` overrides); a missed time while the gateway was down is made up once, and `--run` gets `POTS_DUE` / `POTS_DUE_TIMES` in its environment; a failed run wakes the bot once with its output. So the plan's `--run "jh scan --wake-if 1"` shape is exactly right, and `jh` must finish inside 10 minutes or set `--timeout`.

**3.2 `pots wake --at` — CONFIRMED.** `src/cli/agent.ts`:
> `at: Flag.String("at").pipe(Flag.optional, Flag.withDescription('At this local time, for example "2026-10-28 09:00", or Unix ms.'))`

There is also `--in <duration>` (`90s, 30m, 2h, 1d`), `--note`, `--from`, `--id` (idempotent wake), `--list`, `--cancel`. **Caveat:** `--at` is *the gateway machine's* local time, not the person's timezone — the plan's "one-off reminders are `pots wake --at`" works, but the timezone rule the plan already flags must also apply here.

**3.3 Telegram `wakeFrom` allowlist — CONFIRMED.** From `skills/telegram-channel/SKILL.md`:
> "Add the channel to `channels` in your `bot.json`: `{ "id": "telegram", "type": "telegram", "secrets": "~/.pots/secrets/telegram-<your bot ID>.env", "wakeFrom": [] }` — Anyone on Telegram can find a bot and DM it, so `wakeFrom` lists who may wake you here; with `[]`, nobody does yet."

> "Ask the person to DM you once … the log has it with their address, `telegram:@<their user ID>` … Put that address in `wakeFrom`. A `@username` never matches, as usernames change: use the address the log gives."

And `docs/how-it-works.md`: anyone not on the list "is only logged, as `unlisted`, with who, where, when and its kind … but not its text, files or the platform's data … It reaches no judge and no wake". **Caveat for the plan:** in a group whose address is on `wakeFrom`, *everyone* in that group wakes the bot — so "a button works only for the allowlisted user" cannot be enforced by `wakeFrom`; it must be enforced in `jh act` by checking who clicked.

**3.4 Telegram inline buttons and how a press reaches the bot — CONFIRMED, with mechanics the plan needs.**
From `skills/telegram-channel/SKILL.md`:
> "**Buttons** go under a message as an inline keyboard. Post the message yourself with `call`: `sendMessage` … with `reply_markup.inline_keyboard` … `callback_data` is 1 to 64 **bytes**, not characters … a few words or an ID, never a long text … A button with a `url` instead of `callback_data` opens the link, and its click does not reach you."

> "**When someone clicks.** Pots answers the click to Telegram itself (`answerCallbackQuery`) at once, so the button stops spinning. … The click wakes you straight away, not through the judge and without waiting for more messages, as an `interaction` event. … The wake says which button (its `callback_data`) and who clicked (their person address)."

`src/channels/telegram/index.ts` confirms the event text: `clicked button "Approve" (callback_data jh:approve:123)`. So: the bot must construct the keyboard itself via `call telegram sendMessage` (Pots has no built-in approve-button helper), `callback_data` is capped at 64 bytes (fine for a short ledger id, not for a JSON payload), and Telegram has **no forms** — only buttons; a multi-field approval needs a Pots page. Also Telegram only delivers missed messages from the last 24 hours and cannot read history.

**3.5 Which skill paths it loads (exact dirs) — CONFIRMED, and yes it reads `~/.pi/agent/skills`.**
`src/agent/resources.ts`:
> "pi's context files and skills, found and written the way the pi CLI does: AGENTS.md … from pi's agent folder and from the working directory up to the root, and skills from `~/.pi/agent/skills`, `~/.agents/skills`, the `.pi/skills` and `.agents/skills` folders, pi's settings and pi packages. Shared with the pi CLI. Then the skills that come with Pots (PACKAGE_SKILLS), for every bot: pi takes the first skill of a name, so a person's own skill of the same name is used instead."

Exact dirs: `~/.pi/agent/skills` (agent dir = `PI_CODING_AGENT_DIR`, default `~/.pi/agent`), `~/.agents/skills`, `<project>/.pi/skills`, `<project>/.agents/skills`, plus pi settings/packages and the Pots package's own `skills/`. Project dirs are only read when the project is trusted (`projectTrusted()` in the same file). So the plan's "link `skills/` into the bot's skills path" works, and putting skills in `~/.pi/agent/skills/<name>/SKILL.md` makes them available to plain `pi` too (the plan's portability goal).

**3.6 MCP config sharing with `~/.pi/agent` — CONFIRMED.** `docs/computer.md`:
> "They are set in pi's files: `~/.pi/agent/mcp.json` for every bot on the computer and the `pi` command line, and `.pi/mcp.json` in a bot's `workspace/` for that bot alone. … A server added, removed or changed applies from the bot's next wake, with no restart."

Sign-ins live in `~/.pi/agent/mcp-auth.json`; `pots mcp` is `pi mcp`. Also confirmed in `docs/for-agents.md`: "Logins, API keys and local endpoints are stored in pi's files in `~/.pi/agent/`, so the `pi` command line, if you use it, shares them." **Consequence for two people:** the MCP config and model logins are shared per *machine/agent dir*, not per POTS_HOME (see 3.7).

**3.7 Two bots for two different people on one machine — plan's reasoning is PARTIALLY WRONG; the fix is cheaper than stated.**
`src/core/home.ts`:
> `export const POTS_HOME = process.env.POTS_HOME ?? join(homedir(), ".pots");`
> `export const BOTS_DIR = join(POTS_HOME, "bots");` / `export const MEMORY_DIR = join(POTS_HOME, "memory");` / `export const SECRETS_DIR = join(POTS_HOME, "secrets");`

So the shared "facts about you" memory is **`$POTS_HOME/memory`, i.e. shared between bots with the *same* POTS_HOME**, not "across all bots on one computer" as `docs/memory.md` phrases it (that phrasing assumes one POTS_HOME). A second `POTS_HOME` therefore already separates: bot folders, memory, secrets, the gateway pid/socket, and the page server port (the page server is "one per POTS_HOME", port "chosen once and kept in settings.json").
**What POTS_HOME does NOT separate: the pi agent dir** (`~/.pi/agent`: models/logins, `mcp.json`, `mcp-auth.json`, skills) — it is shared unless `PI_CODING_AGENT_DIR` is set per person. And on Linux, "One Pots per Linux user" applies to the systemd unit.
So the plan's advice ("run each person under their own OS user (or VM), each with its own `ws` instance and Chrome profile") is *sufficient but stronger than necessary*. The minimal workable split is: separate `POTS_HOME` + separate `PI_CODING_AGENT_DIR` + separate ws state dir/port + separate Chrome profile/CDP port + separate Telegram bot token. OS-user separation remains the strongest option and is what I would still recommend for the wife's bot, but it is not required by Pots.
**Also plan-relevant:** on macOS the screen is shared across bots ("A screen runs one task at a time … also across bots and the Pots processes of the same user"); on Linux a second bot gets its own Xvfb (~0.5–1 GB). If we plan on CDP-browser only and never the screen tool, both bots can share one OS user.

**3.8 Linux systemd install — CONFIRMED.** `src/cli/service.ts`:
> "systemd: a user unit, or a system unit with --system. One Pots per Linux user: a system unit that runs as another user …"

The user unit is `~/.config/systemd/user/pots.service` with `WorkingDirectory=${POTS_HOME}`, `Restart=always`, `Environment=POTS_HOME=…`; `pots service install` also runs `loginctl enable-linger <user>` so bots survive logout; `pots service logs` reads the journal. `pots init --system` installs the system-wide unit (needs sudo). The plan's "Pots installs as a systemd service" is right.

**3.9 Any approval step for risky actions — the plan's implied Pots approval layer DOES NOT EXIST. WRONG as implied.**
`docs/for-agents.md`:
> "**The bot gets full control of the computer it runs on**, as the user who runs `pots init`. It runs commands, installs software and uses the screen, with no approval step."

The only consent Pots itself asks for is one-time, at setup (the setup page: "The page asks you to accept that the bot gets full control of the computer"). Pots offers *mechanisms* the bot may choose to use — answer pages with `approve`/`reject` radios (`skills/pages/SKILL.md`), Telegram inline buttons, a desktop page for captcha/2FA — but there is **no enforced gate** on a tool call. There is an internal `toolPolicy` hook in the agent host (`src/agent/agent.ts`: "A host's policy, asked before every tool call … It lets the call run (undefined), changes its arguments, refuses it before it runs ({ block: reason })"), but it is not exposed as documented user configuration, so it is not something to build on.
Therefore: the plan's entire approval/YOLO section (ask/auto/never_auto, caps, cooldown, 48 h expiry, idempotency) **must be built by us** — which the plan does in `jh act` — but it must not be credited to Pots, and the plan's "second gate" (web-search-mcp `BROWSER_CONFIRM`) is currently the *only* enforced gate in the stack.

**3.10 Email channel (AgentMail) — CONFIRMED, with limits that matter.**
`docs/channels.md` (Email row):
> "An address of its own: AgentMail's `name@agentmail.to` (free), one on your own domain, or any mailbox with IMAP and SMTP … Each email conversation is one place … Email comes within seconds (IMAP IDLE, and AgentMail's WebSocket). Set its `wakeFrom` list: without one, anyone can wake it by emailing it. With the list, it wakes for the senders and conversations on it, and a sender counts only when the email's DKIM signature shows it is really them."

> "No edits, reactions or typing sign. Reads only INBOX … The provider's limits: AgentMail's free plan sends 100 emails a day and adds 'Sent via AgentMail'."

This is the **bot's** mailbox, not the user's — the plan correctly uses `gws` for the user's Gmail. Two consequences: (a) recruiter mail must reach the user via `gws`/Telegram, not via the Pots email channel; (b) the email channel has no buttons and no forms, so an email-borne approval must be a link to a page.

**3.11 Other claims checked and confirmed**
- "Pots gives us web pages with approve/reject forms" — CONFIRMED (`skills/pages/SKILL.md`: "Approve or reject | radio inputs with values `approve` and `reject`").
- "a desktop hand-off link for captcha/2FA" — CONFIRMED (`docs/pages.md`: "A desktop page for the steps only you can do … Press Done to hand it back; the bot is woken with your note").
- "model logins shared with `~/.pi/agent`" — CONFIRMED (quoted above).
- "a systemd/launchd service" — CONFIRMED.
- "It reads AGENTS.md and Agent Skills from the same places pi does" — CONFIRMED (3.5).
- "Pots pages (approve/reject UI) | Pots | nothing to build" — only half right: the *page template* is free, the *approval workflow* (what is shown, who may approve, expiry, idempotency) is ours.

## 4. SIMPLICITY: is `jh` (plan section 4) minimal?

**Verdict: no. The plan's `jh` is roughly 2x the size it needs to be, and several of its tables re-implement things `ws`, `gws` and Pots already do.**

**4.1 Tables that duplicate something that already exists**
| Plan table | Duplicates | Verdict |
|---|---|---|
| `searches` (saved searches) | `ws` watchers: `alerts.py` `KINDS` includes `"ats_jobs"` and `"jobs"`, each watcher holds `query`, `interval`, and a `seen` list of up to `KEEP_SEEN = 500` item keys, and `watch(action="new")` returns exactly "what arrived since last time" | **Drop the table.** Let `ws` own saved searches + seen-key dedupe; `jh` consumes the new-items feed. Note this makes the dedupe a ws feature, which is also the right place for it (the seen key is the job URL). |
| `companies` (card cache) | nothing — but it is read-mostly cache + prose | **Make it files**, not a table: `companies/<slug>.md` (or `.yaml`). Fits the plan's own principle 8 ("Plain files the user can read"). |
| `answers` (form fact bank) | nothing, but it is small and human-edited | **Make it a file**: `answers.yaml` next to `preferences.yaml`. |
| `salaries` (every pay figure seen) | nothing, but it is append-only analytics | **Make it an append-only CSV/JSONL** per role+city. "Bands over time" is a query, not a relation. |
| `ledger` (one timeline, outbound rows with propose→approved→done) | its own columns on the things it tracks | **Merge into the rows it tracks.** `applications`, `outreach`, `gigs` each need `status, proposed_at, approved_at, done_at, payload_path, idempotency_key`. A separate ledger table is mostly a view over those. |
| `outreach` | — | **Merge into `contacts`** as columns (`last_ask_at`, `ask_job_id`, `ask_state`) — outreach is 1-to-few per contact. |
| `engagements` + time logs + invoices (GST fields, LUT, milestones) | nothing, but it is an accounting system | **Cut from v1.** The requirement itself says "no accounting system, just 'was it invoiced, was it paid'". Keep one `gigs` table with `status, client, budget, invoice_no, amount, due, paid`. |
| `applications` archive folder (posting snapshot + PDF + cover letter + answers + screenshot) | — | Keep the row; keep the archive on disk/Drive, but do not duplicate job fields into it. |

Result: **5 tables** (`jobs`, `applications`, `contacts`, `gigs`, plus `preferences`/prefs as YAML) instead of 13. Everything else becomes files.

**4.2 Commands to cut, merge or move out**
- `jh search add|list|rm` → **cut** (ws watchers).
- `jh company NAME` → **move to the `company-intel` skill** writing `companies/<slug>.md`; a CLI for it is not earning its keep.
- `jh metrics` → **move to SQL in the `weekly-review` skill**; `jh metrics` is a thin wrapper over queries the model can already write.
- `jh backup|restore` → **move to a shell script** (`sqlite3 .backup` + `gws drive files upload`) — a Python subsystem with "tested restore" is heavier than needed.
- `jh resume render` → **shell out to headless Chrome** (`chrome --headless --print-to-pdf`) or to `ws browse … pdf`; no renderer in `jh`.
- `jh resume check` → **one pymupdf/pdftotext call**; ~15 lines, not a module.
- `jh act propose|approve|done` → keep, but implement as a single `jh act <id> <state> [--reason]` plus a separate `jh act never-auto` listing.
- `jh claims` → keep (cheap, high value), ~120 lines.
- `jh comp` → keep, one module with the CTC formula table.
- Keep thin: `jh init`, `jh scan`, `jh add`, `jh verify`, `jh list|show|mark|label`, `jh app …`, `jh due`, `jh contact …`, `jh gig …`, `jh answer get|set`.

**4.3 Scheduling and reminders: do not build them in `jh`.**
Pots already owns cron (`pots routine`), one-off reminders (`pots wake --at`), and "wake me when there is something to decide". `jh` should *compute* due dates and let a routine decide. The plan's section 6 is already right in spirit; make sure `jh` has no scheduler of its own.

**4.4 Python vs TypeScript — Python.**
- `jh` is invoked from `bash` by the agent; the language boundary is the CLI, so TS buys nothing from Pots.
- The code `jh` most wants to share (job normalisation, ATS parsing, posting fields) is Python inside `web-search-mcp` (`jobs.py`, `jobs_company.py`, `alerts.py`). In Python that sharing is an import away; in TS it is a rewrite.
- No build step: stdlib `argparse`, `sqlite3`, `json`; `uv tool install .` stays a one-liner. TS would add a compile/`node_modules` step for a single-user CLI.
- Counter-argument for TS: the Pots codebase is TS, so one language for the stack. It loses on the import argument and on build friction. **Recommendation: Python, stdlib-only (plus `pymupdf` for the PDF text layer, or shell out to `pdftotext`).**

**4.5 Realistic `jh` line count.** The plan says "1.5-2.5k lines plus tests". Realistic:
- **Minimal `jh` as I would scope it** (5 tables, ~12 commands, fit/ghost scoring, CTC, claims, no freelance accounting): **~1,200-1,700 lines of Python + ~600-1,000 lines of pytest.**
- **The plan's `jh` as written** (13 tables, 20+ commands, resume render/check, metrics, backup/restore, engagements + invoices + time logs + GST, a `searches` engine): **~3,000-4,000 lines + ~1,500-2,500 lines of tests** — i.e. the plan's estimate is about **2x optimistic**. The P0 slice the plan promises ("jh skeleton, schema, lock/WAL/UTC, backup") is realistically **~400-500 lines**, not a fraction of 2k.

## 5. HIDDEN COMPLEXITY

**5.1 Two people on one machine.** Hidden items: (a) one macOS/Linux screen is shared across bots (only one agent at a time; a second bot on Linux needs its own Xvfb, ~0.5-1 GB); (b) `~/.pi/agent` (models, `mcp.json`, `mcp-auth.json`, skills) is shared unless `PI_CODING_AGENT_DIR` is set; (c) ws state dir, MCP port and Chrome profile/CDP port all collide by default (`MCP_PORT` 8765, `CHROME_CDP_URL` default 9333, `WEB_MCP_STATE_DIR` default `state/`); (d) Telegram token per bot is per-POTS_HOME (fine) but two people must not share a bot token; (e) `pots init` on a shared account writes the setup page into the *first* browser session.
**Simplest workable:** one OS user, two **POTS_HOME**s (`~/.pots-user1`, `~/.pots-wife`), each with its own env file pinning `POTS_HOME`, `PI_CODING_AGENT_DIR`, `MCP_PORT` (8765/8766), `WEB_MCP_STATE_DIR`, `CHROME_PROFILE_DIR`, `CHROME_CDP_URL` (9333/9334), its own Telegram bot token, its own `jh.db` inside the bot workspace, and its own `jh` cron/routine set. **Never use the screen tool** — CDP browser only, so the shared-screen rule never bites. If that is still too much, two OS users (the plan's suggestion) is the fallback, not the starting point.

**5.2 VPS + logged-in browser sessions.** Hidden items: datacenter IPs get challenged by LinkedIn/Naukri far more; session cookies are effectively IP-bound, so `setup_cli.py export-cookies/import-cookies` moves the *profile* but not the trust; `ws` already has `deploy/egress/` (a SOCKS exit node) and `EGRESS_PROXY` for exactly this; a headless server has no desktop for the `screen` tool at all.
**Simplest workable:** keep the browser on a **residential** IP and put the bot next to it. Concretely: run Pots + ws + Chrome on the Mac (or a cheap always-on home box) and treat "VPS" as a later, optional move. If a cloud box is mandatory, terminate the browser's egress at home via `ws` egress (SOCKS exit from home to VPS) and accept occasional re-login. **Do not plan a VPS-hosted logged-in LinkedIn session as a first-class deliverable.**

**5.3 Telegram approvals bridged to the `ws` approval API (`ui.py` GET/POST `/ui/api/approvals`).** Hidden items: the pending approval lives in the **ws server process memory** (`hostenv.APPROVALS`), so only that same ws server can answer it; `_allowed()` in `ui.py` restricts the API to localhost **unless `MCP_AUTH_TOKEN` is set**, and even then demands the `X-Requested-With: web-search-ui` header; `hostenv.ask_or_pending()` gives the *caller* only `APPROVAL_WAIT` (30 s) before returning "not answered yet", so a human answering on Telegram typically exceeds it and the ws call returns the "NOT DONE … carry on without it" text — the identical call must be retried later, minutes afterwards.
**Simplest workable: do not bridge.** Make `jh act` the *single* approval ledger; the agent asks on Telegram with inline buttons (3.4) and only calls `ws browse` after the user pressed one; set `BROWSER_CONFIRM=never` for the bot's ws instance (the bot has already obtained consent) and keep `consequential` for humans driving ws by hand. Two approval systems double the bookkeeping and the timeout semantics make the bridge flaky. If a bridge is ever needed, the shape is: ws's `hostenv._web()` posts the request to a small local endpoint, the bot turns it into a Telegram button, the press POSTs back `{"id","allow"}` to `ui.py` — but that is a project, not a one-liner.

**5.4 PDF rendering on a headless server.** Hidden items: headless Chrome needs `--no-sandbox` and a writable `--user-data-dir`; **fonts** — a slim VPS has no fonts and will render boxes (install `fonts-liberation`/`fonts-noto-core`); Chrome's `Page.printToPDF` only works in headless *new* mode; ATS checks need the text layer, so `pymupdf` (already a `web-search-mcp` dependency) or `poppler-utils`' `pdftotext`; page count needs `pdfinfo`/pymupdf (not `pdftotext` alone).
**Simplest workable:** `google-chrome --headless=new --no-sandbox --print-to-pdf=out.pdf file:///…/resume.html` (or `ws browse … pdf`, which already uses `Page.printToPDF` via `browser_vision.pdf`), then check the text layer with `pymupdf` (`page.get_text()` per page) — one dependency, no PDF library inside `jh`. Install fonts and `pymupdf` in the deploy step.

**5.5 Backups.** Hidden items: SQLite in WAL mode cannot be `cp`-ed while running (you get a torn file — use `sqlite3 .backup` / `Connection.backup()`); the workspace (profile, master CV, templates) is as important as `jh.db`; **Pots' own state** (`POTS_HOME`: `bot.json`, `memory/`, `notes.md`) also needs backing up; secrets (`POTS_HOME/secrets`, ws credentials) must be excluded or encrypted; Drive uploads need a stable folder id and a retention policy; a backup nobody restores is worthless, so the restore test is a scheduled routine, not a one-off.
**Simplest workable:** nightly script → `sqlite3 jh.db ".backup out/jh-$(date).db"` → `tar` the workspace → `gws drive files upload` to a fixed Drive folder, keep last 14; a monthly `jh restore --to DIR` routine verifies the newest backup restores into a scratch dir. Store the Drive folder id in `preferences.yaml`. Back up `bot.json` + `memory/` but never `secrets/`.

**5.6 Hidden complexity the plan does not mention at all**
- **Timezone**: Pots cron and `pots wake --at` are in the *machine's* zone; `jh` stores UTC. Two people, one machine, one zone → one person's 09:30 routine fires at the wrong hour. Rule needed: `preferences.yaml` holds `tz`, and every routine time is written as UTC or the machine zone is set per bot.
- **Concurrency**: the plan says "exclusive lock per command". A 4-hourly scan holding an exclusive lock blocks the bot's interactive `jh` calls for its whole duration. Better: WAL + `busy_timeout` + `UNIQUE` constraints on `(job_id)`, `(idempotency_key)`, `(watcher, key)`.
- **Context/cost**: 15 skills + 15 tables + a weekly review is a lot of prompt surface for one long Pots conversation; Pots children default to `xhigh` thinking on the bot's own model. A "profile refresh" child every weekday is expensive.
- **Model choice**: `pots routine add --child --model <id>` exists — pin a cheap model for `scan`/`verify`/`health` children and the strong model for the main bot.
- **Secrets**: Pots masks its own secrets in tool output; `jh` must not print raw tokens, and PDFs of resumes (with phone numbers) land in `out/` — that directory needs restrictive permissions.

## 6. Top 10 engineering changes to the plan (ranked)

1. **One approval system, ours.** Drop the "bridge ws's approval API to Telegram" idea and the implied Pots approval layer (Pots has none). `jh act` becomes the single ledger (propose → approve → done, per-action mode, never_auto list, caps, cooldown, 48 h expiry, idempotency key). Telegram inline buttons carry only a short `jh:<id>` in `callback_data` (64-byte limit). Set `BROWSER_CONFIRM=never` for the bot's ws; keep `consequential` for humans.
2. **Design multi-user isolation in P0, not P8.** Add a `person.env` per person (`POTS_HOME`, `PI_CODING_AGENT_DIR`, `MCP_PORT`, `WEB_MCP_STATE_DIR`, `CHROME_PROFILE_DIR`, `CHROME_CDP_URL`) and make `jh` and the routine installer read it. Without this, "the wife's bot" in P8 turns into a port/profile/secrets archaeology exercise.
3. **Cut `jh` to 5 tables + files.** Drop `searches` (use `ws` watchers, which already store seen job keys), make `companies`/`answers`/`salaries` files, merge `ledger` and `outreach` into the rows they track, and defer freelance accounting (`engagements`, time logs, invoices, GST) to a later phase. Delete `jh search`, `jh company`, `jh metrics`, `jh backup` as CLIs.
4. **Correct the Pots section of the plan.** State plainly: Pots has no enforced approval gate; the email channel is the bot's own mailbox with no buttons; Telegram misses messages beyond 24 h and can double-send on a crash; shared memory is per-`POTS_HOME` (not per machine); the agent dir `~/.pi/agent` is what actually crosses people; license is MIT **and** MPL-2.0; `pots wake --at` is machine-local time; `--run` commands are killed at 10 min unless `--timeout` is set.
5. **Move all scheduling to Pots, and fix the timezone rule.** `jh` computes due dates; `pots routine`/`pots wake --at` schedule them. Add `tz` to `preferences.yaml` and state that cron and `--at` use the machine's zone (or convert explicitly to UTC).
6. **Keep the browser on a residential IP.** Do not promise a VPS-hosted logged-in LinkedIn/Naukri session in the plan; the default host is the Mac (or a home box), and a VPS is an optional later move using `ws` egress as the exit. This also removes the headless-desktop problem from the critical path.
7. **Replace "exclusive lock per command" with WAL + `busy_timeout` + unique idempotency constraints**, so a long scan never blocks the bot's interactive calls, and add a restore test to the acceptance criteria of P0/P1, not a later phase.
8. **Shrink the skill surface and pin child models.** 15 skills → ~8 merged ones (`discover`, `tailor-apply`, `inbox-interview-offer`, `network-referral`, `company-pay`, `freelance`, `weekly-review`, `onboarding-mastercv-voice`); one short SKILL.md each, no overlap. Set `--model`/`--thinking` per routine: cheap model for `scan`/`verify`/`health`, strong model only for drafting and reviews.
9. **Make verification honest and cheap.** Verify freshness only against employer ATS APIs and `validThrough`, drop the low-signal heuristics ("boilerplate-heavy", "always hiring") to a non-gating signal, and never let a ghost/fit heuristic silently hide a job in `ask` mode — the plan already says this; make it an invariant with a test.
10. **Fill the operational gaps the plan skips:** fonts + `pymupdf` on any server, `sqlite3 .backup` (never `cp` a WAL database) for backups, `POTS_HOME` (bot.json/memory) in the backup set but never `secrets/`, restrictive permissions on `out/` (resumes contain phone numbers), and a `--json` contract for every `jh` command so skills never parse prose.
