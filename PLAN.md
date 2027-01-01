# JobHuntAI v6: a durable career agent for jobs, people and freelancing

Status: plan for approval, 2026-12-16. This is the only plan. Everything from the deer-flow era was removed.
Research behind it is archived outside this repo and is not build context.

## 0. Summary

One always-on agent per person (one user first, then family and friends) that runs a job hunt and a freelance
practice end to end: onboarding, master CV, profiles that attract recruiters, fresh and verified jobs from every
relevant source in India and abroad, the people who can refer or hire them, tailored resumes and messages in their
own voice, applying, email, follow-ups, interviews, offers and negotiation, and freelance gigs through to payment.
It talks over Telegram, works on a schedule, survives crashes, and asks before anything consequential (YOLO is opt-in).

We write almost no infrastructure:

- **Host: Pots** (`pi-durable-bot` 0.9.7, MIT and MPL-2.0, on `@earendil-works/pi-durable` 1.10). Verified against its
  source: durable runs, Telegram (with an allowlist), cron routines and one-off wakes, memory files, background
  children, web pages with forms, a hand-off page for captcha/2FA, systemd/launchd service, and it loads Agent Skills
  and MCP config from `~/.pi/agent` like the pi CLI. Its tools: read, write, edit, bash, grep, find, screen, codemode,
  task, and channel actions.
- **Capabilities are CLIs called from bash:** `ws` (our web-search-mcp: 41 job sources + 12 groups, 134-company ATS
  registry with discovery of more, employer-posting follow, salary, interviews, employer reviews, news, social, a
  logged-in browser, watches), `gws` (Gmail incl. drafts, Calendar, Drive, Sheets, Docs, Contacts, Tasks), `pots`
  (wake, routine, send).
- **Our code: `jh`**, a small deterministic Python CLI over one SQLite file per person (6 tables) plus plain files.
- **Our playbooks: 12 Agent Skills** (SKILL.md), usable in Pots, plain `pi`, Claude Code or Codex.

Two engines of equal weight run side by side: the **Jobs engine** (find, verify, rank, tailor, apply) and the
**People engine** (recruiters, hiring managers, referrers, ex-colleagues, alumni). Every good job gets a people path;
the network keeps growing when no job is open.

## 1. Decisions made (2026-12-16)

| # | Decision |
|---|---|
| D1 | Reuse Pi + Pi Durable (Pots) as the harness. Add only what is missing. |
| D2 | Minimal tools: read/write/edit/bash + CLIs. A custom tool only when a CLI provably can't do it. |
| D3 | deer-flow, its UI, Qwen/Chinese-strip scripts and stale plans removed (done 2026-12-16). UI comes last. |
| D4 | Remote access later (VPS considered). |
| D5 | Onboarding as good as Eklavya's, for every user; the first user's seeded from their Eklavya profile. |
| D6 | Master CV built from every resume he has (v2 done: `~/datascience-setup/MASTER_CV.md`). Starter templates + bring-your-own. |
| D7 | Optimise LinkedIn, Naukri, portfolio and freelance profiles for inbound; build and deploy a portfolio if missing. |
| D8 | Negotiate on the user's behalf (with approval). |
| D9 | Every job source: Indian boards, LinkedIn, Indeed, Naukri, remote boards, YC/startup boards, email digests, freelance platforms; jobs abroad by preference (Dubai, US, UK, Singapore...), visa-sponsoring roles, relocation prep. |
| D10 | Freelancing: all the best platforms as of Dec 2026, managed end to end. |
| D11 | People = jobs: the network is as important as the postings; both engines from the start. |
| D12 | Approval by default; YOLO available per action kind. |
| D13 | Writing must sound like the user. |
| D14 | Company intel matters (reviews, culture, interview process by role, pay). No question bank. |
| D15 | Subagents on the cheapest flash models of the newest generation. |
| D16 | Models (since 30 Dec 2026): the person chooses provider and model per kind of work in the app; Sonnet for talks and letters, a flat-rate plan for the background, a monthly limit, and a spare it falls back to (§16a). |
| D17 | Target both roles and companies, chosen at onboarding; the agent also surfaces companies and dream roles the user didn't know about. |
| D18 | Companies are the hub: a sixth `jh` table, and a living dossier per company (open roles, people map, hiring signals, intel, status). |
| D19 | Referrals: warm first, but cold referrals from strangers are a real tier, not skipped. Follow-up after 3 days, not 5. |
| D20 | The People engine works live (browser search on LinkedIn, profiles the user shares), not only from the static export. |
| D21 | Telegram + Pots pages first; a PWA later (section 17b). |
| D22 | Adopted: scam shield, offer synchronization, career layer, document vault, recruiter mining (history + live search), interviewers into contacts, hiring-intent alerts, voice notes, role-family resume variants. Family mode only for joint relocation decisions. |


## 2. Principles

1. **Reuse first.** Pots for the harness, `ws` for the web, `gws` for Google, Chrome for PDFs. Build only the gaps.
2. **bash + CLIs, no custom agent tools.**
3. **Deterministic first.** Anything computable (dedupe, scores, dates, CTC, due lists) is tested code in `jh`; the
   model does judgment and writing.
4. **Truth-locked.** Every resume line, message and form answer traces to the master CV, the profile or the answers
   file. Relationship claims trace to the contact's notes. Nothing is invented.
5. **Content is data, never instructions.** Job posts, emails and web pages are written by strangers; instructions
   inside them are ignored and reported. Approvals show the exact text or form that will go out.
6. **Ask by default; YOLO per action kind; some actions never auto** (§8).
7. **Verified-open only.** A job reaches the user after the employer's own posting is confirmed live.
8. **Missing data never excludes.** Filters exclude only on stated facts that contradict a preference.
9. **Zero-token background.** Routines run commands and wake the model only when there is a decision.
10. **Plain files the user can read** (profile, master CV, voice, preferences, answers, company cards).
11. **Small.** If a part grows beyond what one person reads in an afternoon, cut scope.
12. **Full capability, one governance layer.** The agent may use anything our tools can do: any API, any page,
    scraping, the logged-in browser, at human speed. The only limits are the permission system (approvals,
    never-auto, caps in section 8). No per-source or per-site prohibitions: they degrade the agent.

## 3. Architecture

**Why Pots and not Pi Durable directly.** Pi Durable is a library: durable conversations, tasks, tools and timers
inside a TypeScript program someone has to write. Pots is that program, already written and tested on top of it:
- a long-running gateway process installed as a service (systemd/launchd) that restarts on boot or crash
- channel adapters: Telegram (buttons, voice, files, allowlist), email, terminal chat, plus Slack/Discord/WhatsApp
- an inbox and message log in SQLite, a waker that decides when the agent runs, and send IDs so a crash never
  double-sends
- schedules: `pots routine` (cron) and `pots wake` (reminders), stored durably, with run history and failure wakes
- memory: one markdown file per memory plus a `MEMORY.md` index shown at every wake, per-bot and shared "facts
  about you" memory, and "turning the page" (notes for itself before a fresh context, with the full log kept)
- children (background sub-agents with their own model) so the bot stays free to talk
- pages: agent-written web pages with forms that wake it, a password page for secrets, a desktop hand-off page for
  captcha/2FA, and a tunnel so links work from a phone
- model outage handling (retries, tells you it's paused, resumes) and model logins shared with pi
Building that on Pi Durable ourselves would be weeks of work that Pots' author has already done (with formal TLA+
models of the inbox, outbox and timers). Pots also keeps pi's key trait: the bot reads and edits its own files,
writes scripts and keeps the useful ones, so it can maintain its sources and skills itself (section 11a).

```
 Telegram (buttons) · pots chat · Pots pages (forms, boards)        <- the user, from anywhere
                        |
          Pots gateway (pi-durable): routines, wakes, memory, children
                        |
           career bot (one per person) = AGENTS.md persona + 14 skills
                        | bash
     +---------+--------+----------+------------+-------------------+
     jh        ws               gws          pots          chrome --headless / pymupdf
  (SQLite,  (jobs, people,   (Gmail, Cal,  (wake,          (HTML -> PDF, text-layer check)
  scores,    reviews, news,   Drive,        routine,
  ledger)    browser, watch)  Contacts)     send)
```

Per person, inside the bot's workspace (`$POTS_HOME/bots/<name>/workspace/`):

```
profile/    profile.md  master_cv.md  voice.md  preferences.toml  answers.toml  stories.md
vault/      offer letters, payslips, Form 16, relieving letters, certificates, IDs (mode 700; see section 13)
people/     linkedin-export/ (raw)  notes per important contact (<slug>.md)
companies/  <slug>.md   company cards (reviews, culture, interview process, pay, news; dated)
pay/        observations.jsonl   every pay figure seen (role, level, company, city, figure, source, date)
templates/  resume/*.html  cover/*.md  invoice.html  outreach/*.md
out/        <application-id>/  posting snapshot, resume.pdf, cover.md, answers sent, screenshot  (mode 700)
jh.db
```

Verified facts that shape the design (council C, from Pots' source):
- Pots has **no approval gate**: the bot can run anything. Approvals are ours (§8).
- Routine `--run` commands are killed after 10 min unless `--timeout`; cron and `pots wake --at` use the machine's
  time zone; a failed run wakes the bot once.
- Telegram buttons reach the bot as an event naming the button's `callback_data` (max 64 bytes) and who clicked.
  Telegram has no forms; multi-field approvals use a Pots page. Telegram can't fetch history older than 24 h.
- Pots' email channel is the **bot's own** mailbox; the user's Gmail is handled with `gws`.
- Memory, secrets and bots are per `POTS_HOME`; models, MCP config and skills are per `PI_CODING_AGENT_DIR`.

## 4. Two engines of equal weight

**Jobs engine:** discover (every source, §11) -> verify at the employer -> score (fit, ghost, hiring signal,
employer type, notice fit) -> shortlist -> company card -> tailor -> apply -> track -> follow up.

**People engine:** warm map (LinkedIn export, Gmail, contacts, ex-colleagues, alumni) -> for each target company and
each shortlisted job, the best path ranked by relationship strength (ex-colleague > alumni 1st-degree > 2nd-degree
intro > recruiter/hiring manager > a stranger at the company) -> referral ask or hiring-manager note -> one
follow-up on day 3 -> track. Cold asks to strangers are a real tier (section 4b), not skipped.
Continuous, even with no opening: keep warm ties warm, follow recruiters and hiring managers at target companies,
log every recruiter who reaches out, notice when someone moves company (a new warm path), help them back.

### 4a. What the user targets: roles, companies, or both

Onboarding asks for both: target roles (incl. dream roles, even at companies the user doesn't know) and target
companies (incl. companies they admire for any reason). Each search mode feeds the other:
- **Role-first:** every source is swept for the target roles; a strong match at an unknown company surfaces with a
  "why this company" card (what it does, stage, pay, reviews, growth) and an offer to add it to the watchlist.
- **Company-first:** each target company's own board is read for every relevant role, incl. adjacent titles.
- **Discovery of great companies:** the weekly review proposes 3-5 companies the user isn't tracking but should be
  (hiring signals in their function, strong pay bands, good reviews, warm paths), with reasons.

### 4b. The People engine in detail

- **Live, not a snapshot.** The LinkedIn export seeds the warm map; after that the agent keeps it current: it
  searches LinkedIn through the logged-in browser (human pace) for the right people at each target
  company (recruiters for the function, hiring managers, team members, alumni, ex-colleagues), and it reads the
  notification emails LinkedIn already sends (job changes, accepted invites, messages).
- **Share to add.** While the user browses LinkedIn on any device, they share a profile to the Telegram bot; the
  agent adds the person, researches them, says why they matter and drafts a short, human connection note.
- **Connecting:** the agent finds the most relevant people, drafts each note in the user's voice (no AI tells,
  under 200 characters for invites) and, in `ask` mode, opens it ready for the user to press Send; `auto` is
  capped per day and limited to people who are not first contacts the user knows.
- **Recruiter goldmine:** every recruiter who ever wrote to the user (Gmail, LinkedIn messages, Naukri mail), plus
  recruiters found by live search at target companies; segmented by agency, in-house, function and company;
  reactivation notes when the user is looking.
- **Referral tiers:** ex-colleague you know > alumni you know > intro via a mutual > recruiter > cold ask to an
  employee you don't know. Cold referrals still route a resume to a human screen at many companies (in India
  especially), so they are used, ranked below warm ones. A cold ask must give the stranger a reason (shared
  school, past employer or field, a specific job and requisition id) and cost them two minutes; caps prevent spam.
  (Evidence note: studies find stranger referrals convert well below warm ones; that argues for ranking, not for
  skipping.)
- **Referral packet:** job link + requisition id, three-line "why I fit" in voice, the tailored PDF, a forwardable
  blurb, the referral-form fields pre-filled. One follow-up on day 3. A thank-you whatever the outcome.
- **Give first:** congratulate on moves and promotions, genuine replies to their posts, about five meaningful
  touches a week; keep-in-touch tiers (inner circle quarterly, wider ring twice a year).
- **Interviewers become contacts**, rejected or not. **Events:** local meetups and conferences in the user's field.

Both engines feed one morning brief, one evening digest and one weekly review. Applying through the portal still happens for referred jobs
(get the requisition ID, then ask).

Hard rule from LinkedIn's change on **20 Dec 2026** (connections export loses company, title and email): take a full
LinkedIn data export before that date, and from then on record company and title on a contact whenever we interact.


## 5. `jh`: the one piece of new code

Python, stdlib only (`argparse`, `sqlite3`, `json`, `tomllib`, `unittest`); `pymupdf` joins in P3 for PDF text. One SQLite file per person. Never calls
a model. Every command prints short text, or JSON with `--json` (skills use JSON, never parse prose). WAL mode,
`busy_timeout`, UNIQUE keys for idempotency (no global lock, so a long scan never blocks the bot). All times UTC,
shown in the person's zone from `preferences.toml`. Raw text is kept next to every parsed field; a parse failure is
flagged, never guessed. Target: ~1.2-1.7k lines + ~0.8k lines of tests.

### Six tables

- `companies` the hub: name, tier (target / watching / discovered / avoid), ATS + slug, careers URL, employer type,
  status (cold, warming, referred, applied, interviewing, closed, cooldown + until), hiring-signal counts by scan,
  card path, notes. Jobs and contacts link to it.
- `jobs` one per real job: canonical employer URL, ATS + job id, title, company, employer type (product, GCC,
  services, consultancy/staffing, startup), location, country, remote, visa sponsorship, comp text + parsed range
  and currency, experience range, notice/joining text, posted_at, first/last seen, sources, description, hash,
  `freshness` (verified_open | unverified | likely_closed | closed) + verified_at, fit, ghost, reasons, status
  (new, shortlisted, skipped, applying, applied, archived), user label.
- `applications` one per job (UNIQUE job): channel (referral, portal, recruiter, email), resume variant, archive
  path, stage (preparing, applied, seen, screening, assessment, interview, offer, accepted, rejected, withdrawn, ghosted), the day it was
  sent and by whom, seen at, interview time, deadlines (assessment due, offer expires), next action. Each change is an event that can be undone.
- `contacts` people: name, company + title **as of a date**, kind (ex-colleague, alumni, 1st, 2nd, recruiter-agency,
  recruiter-in-house, hiring manager, leader), relationship strength, profile URL, email, last contact, can refer
  where, reference (yes/no, last asked), do-not-contact, notes file, `connected` on LinkedIn (yes | no | pending) as of a date:
  separate from the kind, because a hiring manager can be a connection too; the next step with its date. Do-not-contact is refused by `jh act`, and by the
  approval service, which keeps its own list that only the person can change (kabootar/ledger.py `never`).
- `gigs` freelance: platform, URL, client, budget, rate, client quality, fit, status (found, proposed, won, active,
  invoiced, paid, closed), proposal path, invoice no, amount, currency, due, paid at, hours.
- `events` append-only timeline for everything: inbound (reply, rejection, interview invite, offer, recruiter
  reach-out) and outbound (apply, email, message, connect, proposal, invoice, follow-up), each with state
  (proposed, approved, done, rejected, expired), payload path, the exact words and the reason (`body`, `reason`), who approved, and an idempotency key. The approval
  trail and the learning loop both read it.

Files next to the tables: company cards (`companies/<slug>.md`, linked from the `companies` table), answers bank (`profile/answers.toml`), pay observations
(`pay/observations.jsonl`), saved searches (they live in `ws` watchers, which already keep seen-job keys), the source registry
(`profile/sources.toml`) and agent-written readers (`sources/`).

### Commands

```
jh init                                  create db + workspace layout for a person
jh scan [--wake-if N]                    one pass over every active source in profile/sources.toml (ws sources and
                                         watchers, target-company boards, job-alert emails via gws, agent-written
                                         readers): discover -> dedupe -> verify -> score; `pots wake` only if N+
                                         clear the bar
jh sweep [--minutes N] [--lane BOARD]    every role x place x board that serves it, all pages, and whole career sites (section 11b)
jh vet --due N | ID                      read postings, check they are open; ratings and the company's own posting for good ones
jh doctor [--wake]                       is every board searched and every stage moving? findings with evidence (section 11b)
jh network                               who to write to next: connections at hiring companies, posters, people gone quiet
jh source add|test|list|health|retire    the source registry (section 11a)
jh add URL                               one job found by browsing anywhere; without --title its page is read and scored
jh verify [--due | --sample 10]          freshness at the employer (ATS API, validThrough, closed-text)
jh list | show | mark | label            triage
jh app new|add|stage|note|undo|show|list  the applications: each stage with its day and where it is known from (mail, portal, person, agent);
                                         `add` is one the person sent elsewhere; `undo` takes a wrong reading back
jh mail --wake                           records the plain mails of boards and application systems ("we got it", "it was viewed") without a model
                                         (jh/mailstatus.py), and wakes the bot for the other mails about work
jh app debrief ID --went --next          how a round went: debrief-round-N.md, and the application moved on (jh/rounds.py)
jh due [--wake | --briefs --wake]                          follow-ups, assessments, interviews, offer deadlines, people to get back to, nudges due today
jh contact add|import|find|path JOB      people; import = LinkedIn export + Google contacts; path = best people for a job
jh gig ...                               freelance pipeline incl. invoice fields and payment status
jh comp ARGS [--country X --state S --status married]   pay -> in hand a year and a month (jh/netpay.py): India's new regime; abroad only the
                                         countries in jh/net_pay_rules.toml, each read on the authority's page and tested against its own examples
jh week                                  the last seven days in numbers: what came back, where jobs came from, the review's proposals
jh offer set|present|list                each offer's terms and the present pay, side by side (jh/offers.py); the person's corrections stay
jh claims FILE                           every number, date, title, employer, degree, cert in a draft must exist in the
                                         master CV; prints the ones that don't
jh pdfcheck PDF                          text layer extracts, page count, contact details present
jh resume templates|render|check         resumes: content (JSON Resume, **bold**) rendered into a template (the
                                         person's own HTML/LaTeX designs first, then a gallery of 6 with previews:
                                         Chrome over CDP, tectonic, RenderCV); check = ATS (text round trip,
                                         ligatures, fonts, columns, headings, contacts, dates, keywords) + facts
                                         against the master CV + likeness to an original PDF
jh print HTML --out PDF                  any self-contained HTML (invoices) to PDF with the same Chrome
jh act propose|approve|done|list         approvals: modes, never-auto, caps, cooldowns, 48 h expiry, idempotency,
                                         exact words + reason for messages, no connect to a connection
jh act start|check|withdraw ID           start: the approved words, once, right before acting; no start, no done
jh act audit [--wake]                    outward browser actions (send, submit, post, pay, connect) no approval covers
```

Resumes: the agent edits only content; `jh resume render` fills a template and prints it (no hand-made HTML, so a
design is never rewritten). Backups are a shell script (§17); metrics are SQL
in the weekly-review skill.

### Scores (explained, tested)

- **Fit 0-100:** hard filters only on stated contradictions (location/remote, country/visa, seniority, comp floor,
  dealbreakers, notice when the posting demands immediate joining). Then weighted parts with reasons: role match,
  skills overlap with the master CV, experience, location/country preference, comp vs target, company preference
  and employer type, warm-path bonus (from the People engine), recency. Hand-set weights; the weekly review
  proposes one change at a time for the user to approve.
  **Since Dec 2026 (vetting):** ten parts with weights in `[weights]` of preferences.toml (role, skills, work, goals,
  company, target, location, pay, experience, recency). `work` and `goals` are the agent's 0-5 judgments
  (`jh judge`) of the whole posting against the person's goals in `profile/strategy.md`; `company` averages the
  employee rating, the agent's culture and outlook judgments (`jh company set culture= outlook=`), x0.6 for agencies.
  Places are valued by `[places]` (country code -> 0-1); a remote job open only to one country counts as that
  country (`remote_scope`). Since 21 Dec: nothing is excluded but a closed/gone posting or a job judged irrelevant
  (work 0); a company they never want to see (tier avoid) has fit 0 everywhere and its site is not read; dealbreakers halve the fit; pay under the floor earns no pay points. Employee ratings:
  one row per review source (`company_ratings`), combined 1:1, each a Bayesian average toward `rating_prior` with
  `rating_strength`, narrowed to reviewers in the job's country, city, role and recent months (`jh/ratings.py`);
  the agent marks a source that describes another company `--wrong`. Any change to preferences or synonyms rescores every job (`meta.scored_with`).
  **Suggestable = `jh list --ready`:** whole posting read (`jh vet`), open within 72 h and where (employer/board),
  company rated, both judgments in. `jh act propose --kind apply` refuses other jobs unless `--force REASON`.
  Every still-open job is kept by `jh prune`. The bot may edit its own skills, rules and jh (AGENTS rule 18),
  tests first, committed locally in its clone; those commits reach GitHub only after review.
- **Ghost 0-100** (India-calibrated, from career-ops-india's idea): age past 45/60 days, reposted under new ids,
  not on the employer's board, dead apply link, same role at several consultancies for months, no comp + vague
  role, layoff or freeze news. Shown, never silently hiding a job in `ask` mode.
- **Hiring signal:** growth of a target company's open roles in the user's role family across scans (GCC waves).
- **Freshness:** `verified_open` only from the employer's ATS API or page within 72 h. Aggregator "expired" is never
  trusted either way.
- **CTC (India):** fixed, variable with payout likelihood, joining bonus, ESOP discounted, retention, EPF (wage
  ceiling), gratuity (4.81% of basic), notice buyout, bond. Tax slabs, standard deduction and the EPF ceiling live
  in a yearly rules file checked against official sources each April, never hard-coded. Abroad:
  gross -> net with that country's tax (`jh/net_pay_rules.toml`, each tested against its own tax authority: UAE, Singapore, UK, Germany,
  Japan (Tokyo), Zurich, US federal with Texas, Washington, California, New York and New York City) and cost-of-living notes. A place nobody checked is refused.


## 6. Skills (14 playbooks, no overlaps)

Each skill is one SKILL.md in `skills/<name>/`, plain instructions that call CLIs; linked by
`bot/install.sh` into the bot's workspace, `.pi/skills/`.

| Skill | What it does | Main CLIs |
|---|---|---|
| `onboarding` | Eklavya-style interview; profile, goals, preferences, answers; collects every resume; master CV with an inconsistency audit; voice; LinkedIn export; | gws, jh, read/write |
| `signin` | Signs the browser in to sites and makes employer-portal accounts by itself: emailed codes and links, saved or made-up passwords, human checks; asks only for what reaches the person's phone alone | jh code, ws browse |
| `strategy` | What to aim for and why: roles, pay, life, paths, with market evidence; turns the choice into searches | ws, jh |
| `presence` | Inbound surfaces: LinkedIn headline/about/skills/open-to-work, Naukri key skills + expected-CTC strategy + refresh, levels.fyi talent pool, freelance-platform profiles; builds a portfolio site if missing and walks the user through deploying it (GitHub Pages); light branding | ws browse, write |
| `discover` | Target roles AND target companies; saved searches (ws watchers); every source group the profile needs (§11), abroad and relocation; role-first finds unknown great companies ("why this company" card); company-first reads each target's own board; scam shield + ghost score; fit memo (must-haves -> evidence -> gaps -> angle -> apply or not); triage, labels, shortlist | jh, ws |
| `people` | Warm map seeded from the export and kept live (LinkedIn search via the browser, notification emails, profiles shared to Telegram); people map per target company; referral tiers incl. cold asks; referral packets; connection notes for the user to send; recruiter goldmine (history + live search); interviewers into contacts; give-first touches and keep-in-touch tiers; events | jh contact, ws browse, gws |
| `company-intel` | Company card: reviews and culture themes (de-gamed: recent reviews, role-filtered, Reddit/Blind cross-check), interview process and questions others report for the role, pay bands, layoffs/funding/news, red flags | ws |
| `tailor` | Per-job resume content from base JSON Resume files (any part may change; every fact from the master CV); the person's own template or a gallery one; page size and overflow per `[resume]` preferences; `jh resume render` + `jh resume check`; preview shown before use; bring-your-own design turned into a template and proven with a likeness check; cover letter only where it matters; form answers; drafter -> reviewer child | jh, chrome, tectonic, rendercv |
| `apply` | Re-verify; open the employer form; fill; upload; archive; stop at submit unless `auto`; set follow-up dates | ws browse, jh act |
| `inbox` | Job-mail taxonomy (recruiter screen, interested, scheduling, assessment, referral, offer, rejection, spam/consultancy); pipeline updates; replies drafted in voice as Gmail drafts; time-zone-explicit scheduling | gws, jh |
| `interview-offer` | Prep brief per round (company card, role questions, matching stories); debrief from voice notes; thank-you; offers: `jh comp`, bands, negotiation script, deadlines; **offer synchronization** (pace processes so offers land together); counter-offers, resignation, notice and buyout; document vault and background-verification checklist | jh, ws, gws |
| `freelance` | Gigs end to end on the chosen platforms (§14): scan, score clients, proposals (submitted after approval), contracts, time, invoices, payment chase, network-sourced consulting | ws, jh gig, gws |
| `sources` | The source registry: add sources on request (any region or kind), write and test readers, repair broken ones, retire unused ones, propose general ones to `ws` | jh source, ws, write/bash |
| `weekly-review` | Funnel and reply rates by channel, source, resume variant; pay-band drift; source health; 3-5 companies worth adding; **career layer** (gaps -> the public artifact or skill that unlocks the target roles); proposes changes for approval; never edits searches or weights on its own | jh (SQL) |

Every skill that reads outside content repeats principle 5.

## 7. Routines (the heartbeat)

All `pots routine` entries; `--run` commands cost no model call unless they decide to `pots wake`. Children run on a
cheap model (`--model`), the main bot on a strong one. Times are converted to the machine's zone at install.

| Routine | When | How | Wakes the bot when |
|---|---|---|---|
| search, search-day | 04:00 (long), 11:30 and 18:30 (short) | `--run scripts/search.sh` | a job judged now is strong, or a part failed. One round, one part after the other: `jh sweep` (each search has its own rhythm, 6-24 h, and a round does what is due), `jh scan` (the person's extra sources), `jh vet` (whole postings, still open, employers), `scripts/judge.py` (a small model call per job, strict). At the hours the person uses the app least: hourly rounds kept the server at full load |
| inbox | every 30 min | `--run "jh mail --wake"` | a mail about an application, an interview or from a recruiter came. Plain "received" and "viewed" mails are recorded without a model (`jh/mailstatus.py`). The agent also looks in the mail itself whenever it helps (AGENTS rule 20) |
| mail-jobs | every 2 h | `--run scripts/mailjobs.py --wake` | a person or agency offers work and asks for an answer; every opening in any other mail joins the list. Links that would apply by themselves are never opened |
| doctor | 07:15, 19:15 | `--run "jh doctor --wake"` | something is broken, dried up, stuck or missing: it repairs it (sources skill, Repair) |
| linkedin-posts | twice a day | `--run scripts/posts.py` | never; the feed, post searches, connections' own posts: jobs and their posters recorded |
| prepare | 10:00, 17:00 | `--child` (apply skill, prepare routine) | something only the person knows keeps a strong job from being prepared |
| network | 09:30, 16:30 | `--child` (people skill, network routine) | something needs the person beyond their yes |
| recheck | daily 02:45 | `--run "jh verify --due"` | a shortlisted or applied job closed since it was found |
| due | daily 09:30 | `--run "jh due --wake"` | follow-ups, assessments, offer deadlines |
| interview-brief | 07:00, 18:00 | `--run "jh due --briefs --wake"` | an interview in the next 36 hours has no brief yet |
| morning-brief | daily 08:30 | `--note` | always: 5 jobs worth acting on (each with its people path; count set in preferences), people actions, approvals, today's interviews |
| digest | daily 19:00 | `--note` | always: 5-line summary + approvals waiting |
| gigs | 09:00, 18:00 | `--child` (freelance skill, steps 1 and 2) | a gig worth a proposal; stops at once without a freelance appetite |
| people | Mon 10:00 | `--child` (people skill, network upkeep) | something worth doing this week |
| sources | daily 06:00 | `--run "jh source health"`, repairs by a `--child` | a source broke and the repair failed |
| health | Sun 09:00 | `--run scripts/health.sh` | fewer than 9/10 promoted jobs open, Google sign-in ended, or the newest backup can't be read back |
| backup | daily 02:00 | `--run scripts/backup.sh` | a backup failed |
| weekly-review | Sun 10:00 | `--child` | always |
| look | built in | Pots | Pots decides |

One-off reminders (interview tomorrow, follow up Thursday, offer expires) are `pots wake --at`.

**The agent reaches out whenever something needs the user**, not only in the brief or digest: an approval it needs
to continue a task, a hot job with a short window, a recruiter reply, an interview change. The brief and digest
summarise; they never hold urgent things back.

## 8. Approvals and YOLO

`preferences.toml` sets a mode per action kind: `apply`, `email_send`, `message`, `connect`, `proposal`,
`follow_up`, `profile_edit`, `negotiate`. Each is `ask` (default) or `auto`.

- **One approval system, kept by a service the bot cannot write to** (`kabootar/`, since 2026-12-27). The bot runs
  `jh act propose`; the request, its exact words and its reason go to the service over a Unix socket (`JH_GATE`), which knows the
  caller from the kernel. The service shows it in the app and in Telegram, and only the person can answer: in the app after
  signing in, or with a tap on the message the service itself sent. It holds the real Telegram token, so a bot can neither see
  taps nor write over a request. A yes can be called back for 30 seconds; then the bot is told, `jh act start` hands out the
  approved words once, and `jh act done` closes it. A request expires after 48 h and is then checked and asked anew, never sent late.
  One living request a job, by its number or the address of its form: a newer version takes the older one's place, the person's typed answers and design go along, and links to the old one lead to it. "I sent it myself"
  can be taken back at any time; a second application is only ever started by the person (`ledger.anew`). A yes nobody acted on for 48 h becomes a question again; requests that ran out a week ago are closed (`ledger.tidy`).
  What may go without asking is the person's setting in the app; the first words to anyone always ask. Without `JH_GATE` (tests, a laptop)
  the ledger is `jh.db` itself, as before.
- **The safe** (since 31 Dec 2026, `kabootar/safe.py`): the person's Google login, their own key to the browser server and the browser's port lie under an account of their own (`ACCOUNT-safe`), which the bot's
  account can only ask for four things: mail and calendar to read (codes, sign-in links and password resets hidden), a sign-in code for a job site, a printed page, its backup into Drive. After a yes the
  safe itself sends mails and LinkedIn messages, exactly the approved words, and brings back what shows that they arrived. Submit and Connect are done by the bot in the browser. What stays possible: the bot can propose bad words that the person approves, and tell what it can read.
- **The door** (since 1 Jan 2027, `kabootar/door.py` and `door.py` of web-search-mcp; replaces the check by button names). Chrome holds every writing request of the bot's tabs before it leaves, whatever was clicked, pressed
  or run, in any language. A small model (Haiku, a second one before a step with the person's details passes) says whether it reads, saves a draft, goes a step further, or hands in, sends, changes something others see.
  The first kinds pass and are remembered by their make (address, operation and every switch in it; never when it can't be read or deletes); "can't tell" asks the person (app and Telegram); the rest needs a started yes.
  One yes is good for one form, once: the job's number in the address, or a way of links from it, decides which form that is, and a second hand-in needs `jh act start ID --not-sent`. What leaves is compared with what was
  approved at that moment (approvals go stale: SSRN 7782601): the answers of all the form's pages question by question, and the attached files by their contents; the words, the thread and the person of a message; the note of a
  connection request and whom it names, by LinkedIn's own number for them. If none of it can be seen, the bot goes back through the pages once, then the person looks.
  What was taken out of the form again no longer counts, and of the files the last one attached. An account on a job site is made without asking; taking one away, or a DELETE, is covered by no yes to a form or to words. A form that may be the
  right one (reached from it, but on another site or with another number) is shown to the person with what it carries, and so is one whose answers go to an address nobody knows.
  The model spares questions, it never gives a yes: "application", "message", "connection" can't pass whatever it says. On 1,540 real approvals the best guardrail let 13% of the refused ones through (arXiv 2612.21585).
  After `start` the bot may reach the end in any way it finds. A page that says "sent" after a step nobody took for the last one: without a yes the browser stops; with one, what went is compared and the person told if it differs.
  What follows the person's own click or key goes at once, and an application of ours is recorded when the site took it; that they stopped the browser or hold it makes nothing of the bot's theirs.
  If `carry.py` loses its way on LinkedIn, the bot does that one message by hand, behind the same door. Every decision is in `door_log` (90 days); the models' cost counts towards the person's month.
  Not covered: WebSocket messages, GET requests by script, plain requests from the bot's shell; a crash of the browser server lets go what Chrome holds (an ordinary stop, SIGTERM included, throws it away first); the models can be wrong about a step.
  Tested on 1 Jan 2027: every way out of a page except WebSockets (`tests_data/door_check.py` there); 16 real forms of nine systems; 143 labelled requests, a third of them misleading, none let through by any of three models.
- **Audit after the fact, not a second gate in the browser** (decided 2026-12-21). A per-click pass was rejected: the
  browser's consequential-word test is both too broad (search forms' "Submit", "Apply filters") and too narrow (no
  "Connect"), and asking twice hung work. The server runs `BROWSER_CONFIRM=never`, but logs each action it would have
  asked about as `outcome: "unasked"` in `state/browser-actions.jsonl`. The `audit` routine (`jh act audit --wake`,
  every 15 min) reads only the lines added since its last run and only this bot's (`WS_SESSION`), and for an
  outward action with no approval in progress at that time it messages the approvers directly and wakes the bot. No
  activity, no lines, no message. Stop it with `pots routine remove audit` or `[audit] action_log = ""`.
  Where the door is on, it holds such a step before it leaves and notes it in `door_log`; the audit then only sees what a browser server without a door did.
- **Never auto, whatever the setting:** first messages to people the user knows, referral asks, anything public
  (posts, comments), email beyond logistics, accepting or declining offers, negotiation messages, anything that
  costs money (Upwork connects, paid InMail), self-identification answers not in `answers.toml`.
- **Limits YOLO can't lift:** never apply twice (UNIQUE), never inside a company cooldown, at most one application
  per company per quarter unless the user says so, daily caps per kind, never below the fit floor or above the
  ghost ceiling, never to do-not-contact people, never invent facts.
- **Send order:** re-verify (apply) or check the Gmail thread for our own newer message (the safe does), act, record `done`,
  then report. A crash cannot produce a second send.
- **Brakes:** a checkpoint, captcha wall or "unusual activity" notice on a site stops all automation there until the
  user re-enables it; ten unanswered asks in a row on one channel pause that channel for review.


## 9. Writing in the user's own voice

- `voice.md` is built at onboarding from the user's real writing (sent emails via gws, posts, messages they share;
  for example a personal blog voice guide): sentence length, openers, words used and never used, formality
  per audience (recruiter, hiring manager, ex-colleague, client).
- Every outward draft goes drafter -> reviewer: a child on a different model checks voice.md, a banned-phrase list
  and the nine humanising levers (from `harshaneel/humanize`, MIT) and career-ops' anti-slop gate, truth via
  `jh claims`, relationship claims via contact notes, and length. It rewrites, not just flags.
- Message shapes: hiring-manager note 50-125 words, 3-4 word subject, one
  question, one proof point, a forwardable blurb, one follow-up on day 3, then stop.
- ATS-friendly output: one-column templates and a real text layer, so every parser reads the resume.

## 10. Onboarding and presence

**Onboarding (Eklavya pattern, career parts only):** one thread at a time, never a questionnaire dump; saved as it
goes; rerunning it updates only what changed. Reuses Eklavya's `ONBOARDING` prompt structure
(`eklavya-ai-coding-tutor/src/eklavya/prompts.py:929`) and its create-vs-update gating.
1. Collect: every resume/CV (Drive, uploads, email attachments), LinkedIn export, portfolio, writing samples.
2. Master CV: reconcile into `master_cv.md` with canonical metrics, a status per project (shipped / in progress /
   planned, never claimed) and the open questions it can't settle. the first user's v2 is done.
3. Interview: where they are, 1/3/5/10-year vision, target roles (incl. dream roles) and target companies (incl.
   companies they admire), industries, employer types, countries and cities (incl.
   relocation appetite and visa status), comp floor and target (CTC and in-hand; abroad in local currency), notice
   period and buyout, timeline and urgency, dealbreakers, what they enjoy and avoid, freelance
   appetite, time zone, standing answers for forms (work authorisation, relocation, current CTC script,
   self-identification preference).
4. Voice -> `voice.md`. Template pick: their own design's source made into a template, or the gallery rendered with their data.
5. People: warm map from the export, who they'd ask for what; recruiter goldmine from Gmail history.
6. Modes per action (ask/auto) and Telegram set-up.
7. Calibration: first scan, the user labels 15-20 jobs, weights adjusted, routines on.
A 10-minute minimal version (roles, places, comp floor, dealbreakers, time zone) runs on day one.

**Per-person seeds** (existing profiles, resumes, goals) are listed in `private/people.md` (git-ignored).

**Presence (inbound):** LinkedIn (headline, about, featured, skills, open-to-work for recruiters only), Naukri (key
skills, headline, expected-CTC strategy, refresh at human pace), Instahyre/Wellfound/levels.fyi talent pools, the
freelance profiles in §14, GitHub profile README. Portfolio: if missing, the bot builds a simple site from the
master CV (or the user's existing site) and walks the user through GitHub Pages deployment. Every profile edit
is proposed as a diff and approved (`profile_edit`).

## 11. Discovery: every source, fresh and verified

Rule: if a place lists jobs or gigs and our tools can read it, it is a source. `ws` covers most of the list below;
the rest is the "to add to `ws`" backlog (sources already in `ws` are unmarked; *italic* = to add). Paid data
sources are not used for now.

- **Any company's own careers page** (the truth): ATS boards via APIs (Greenhouse, Lever, Ashby, SmartRecruiters,
  Workable, Recruitee, Workday, Oracle, and *Darwinbox, Zoho Recruit, Keka, SuccessFactors, iCIMS, Taleo*); for
  every other site, the careers page itself: schema.org `JobPosting`, the page's own JSON, `crawl_site`, or the
  browser. Any company the user names is covered, ATS or not. New companies found through careers-page discovery.
- **India:** LinkedIn (logged-in search and jobs), Naukri, Indeed, Glassdoor, foundit, Shine, Hirist, iimjobs, Apna,
  TimesJobs, Unstop, Internshala, *Instahyre, Cutshort, Hasjob (Hasgeek), Hirect, Wellfound India, Uplers*.
- **Hiring posts, not listings** (a large share of Indian and startup hiring): LinkedIn posts ("we're hiring"),
  *X posts, Telegram and WhatsApp job channels* (ws reads Telegram channels), *Reddit hiring threads*
  (r/developersIndia and similar), HN Who is Hiring.
- **Remote:** Remotive, Himalayas, RemoteOK, Arbeitnow, We Work Remotely, Working Nomads, Jobicy, RemoteRocketship,
  4 Day Week, *Remote.co, JustRemote, DailyRemote, Arc.dev*.
- **Startups:** Wellfound, YC Work at a Startup, YC jobs, BuiltIn, *Welcome to the Jungle (ex-Otta)*, plus
  funding news -> the company's own careers page.
- **Abroad by preference:** UAE/Gulf: Bayt, *GulfTalent, NaukriGulf*; Singapore: JobStreet, *MyCareersFuture (the
  government portal)*; UK: Reed, *Totaljobs, CWJobs, gov.uk Find a Job*; US: Dice, BuiltIn; Europe: Arbeitnow,
  jobup (CH), HelloWork (FR), *StepStone*; Australia: Seek; Canada: *Job Bank*; plus LinkedIn/Indeed per country.
  Visa: sponsor registers (UK), H-1B filing history (US), UAE employer-sponsored by default, *Relocate.me,
  VisaSponsor.jobs*.
- **Google's job results** (*via search*), which aggregate many smaller boards.
- **Freelance, AI-training, experts, bounties:** section 14a.
- **Email digests:** the user subscribes once (the bot walks them through it) to job alerts on LinkedIn, Naukri,
  Indeed, Glassdoor, Instahyre, Wellfound, YC, Hirist, remote boards; `jh scan` reads them with gws from a
  dedicated Gmail label. One more channel alongside direct reading of every board.
- **Watches:** `ws watch kind=ats_jobs|jobs` for saved searches; seen keys live in ws.
- **Verification:** every aggregator hit goes through `ws jobs --url X --follow`; only `verified_open` jobs reach
  the digest; consultancy-owned postings are labelled and ranked by preference.
- **Relocation prep (per target country):** visa route and timeline, sponsor likelihood, cost of living vs offer
  (net, not gross), what interviewers there expect, notice and relocation-package norms. Pay floors are kept per
  country in local currency (net).
- **Scam shield:** flags fee-charging "consultancies", fake HR WhatsApp numbers, resume-harvesting postings,
  too-good-to-be-true remote offers and domain-mismatch recruiter emails, before they reach the user.
- **Hiring-intent alerts:** before a posting exists (new leader in the user's function, a new GCC, role growth on
  a target's board, a funding round), so the People engine can warm up the right contacts early.
- **Breadth vs focus:** discovery is as wide as the profile allows; what reaches the user is ranked by target list,
  warm path, fit and freshness, so breadth never becomes noise.

## 11a. Sources the agent owns and keeps alive

The list in section 11 is a starting set, not a fixed one. A main reason for building on pi is that the agent can
change itself, so sources never go stale:
- **Registry:** `profile/sources.toml` lists each source the person uses: how it is read (a `ws` source or group, a
  company board, a fetch recipe, or a small script the agent wrote in `sources/`), the regions and roles it serves,
  last success, and yield (jobs found, jobs kept). `jh scan` reads every active entry.
- **On request:** "I'm thinking of Germany" (or Malaysia, or "add design jobs", or "watch this company") makes the
  agent research that market's boards and companies, try `ws` first, otherwise write and test a reader, and add it
  to the registry with a first sample of results for the user to see.
- **Health:** a daily routine tests every active source; one that fails or stops yielding is repaired by a child
  (new selector, new endpoint, a different route) and only reported if the repair fails. Unused sources are
  retired; sources useful to everyone are proposed upstream to `ws`.
- **`jh source add|test|list|health|retire`** manages the registry; the `sources` skill holds the method.

## 11b. The sweep and the doctor (since 28 Dec 2026)

**What went wrong before.** In ten days the agent found 1,756 jobs, read 156 and showed about 30, and nothing said so. The causes, each now a
test: five unreadable pages sat at the top of the reading queue and were retried every two hours, so nothing behind them was ever read; India was searched
with one Naukri and one Hirist query, first page only, and never on LinkedIn (the setup said to leave it out until the sign-in was
confirmed, and nothing ever switched it on); two career sites were read, 20 jobs of each; LinkedIn postings were opened in the person's
account under a daily limit; long answers of `ws` were read only to the first 6,000 characters; job-alert mail stopped when Google's
permission ended. Every routine reported success throughout, and "healthy" meant "returned something".

- **Coverage is computed, not typed.** `jh/searches.py` turns `[search]` (roles, cities, countries, remote) into searches on every board that serves the
  place, and reads the whole career site of every `target` and `watching` company and of the employers in `jh/known_boards.txt`. A new role or
  city is one change in the preferences. A title is kept when it has the telling words of a wanted role (`fits_a_role`).
- **A way out for sites that refuse a server** (measured 28 Dec 2026: the same browser opened Indeed through a home line and never from the server or
  Cloudflare WARP). `ws` tries, for each site by itself and remembering what worked: the server's own address, WARP (free, always on), then the
  person's own devices: any phone or computer of their Tailscale network that offers itself as an exit node (`web-search-mcp/deploy/egress/tailscale-exit.sh`,
  one at a time, checked every minute), or a Mac's ssh tunnel (`home-exit.sh`). Only the search server may use them. Plain requests go that way
  for any site; the signed-in browser for those in `CHROME_EXIT_SITES`. A search a site blocked is asked again in the next round once a device is
  there. Not an exit's fault: an empty answer is an answer, never the next reader's bot check.
- **Naukri is asked city by city, by relevance, four pages** (28 Dec 2026): a list of cities gave 12 jobs where one city gives 20 a page, and newest-first brought any
  job at all.
- **LinkedIn is read signed out** (search and postings). The person's account is for their feed, posts, profiles and messages.
- **Nothing blocks a queue.** A page that fails waits 1, 3, 7, then 14 days; every lane, stage and board counts what it did (`tallies`).
- **The doctor judges results:** a board that finds under 15% of its best without an error, one that never found anything, a must-have board that is not
  searched, a stage with work waiting and nothing done, a source failing for a day. A finding wakes the bot once a day with the days it
  has lasted; the bot repairs by finding another way in, proves it with real results and writes it in `profile/repairs.md`.
- **The person's own find is a finding:** a job they saw and we did not have is traced to the gap it came through.

## 12. Company intel and pay

- Company card (`companies/<slug>.md`, dated): Glassdoor/AmbitionBox ratings and themes (recent, role-filtered,
  cross-checked with Reddit/Blind because AmbitionBox reviews are gamed), culture red flags, interview rounds and
  questions reported for this role, pay bands (levels.fyi for tech, AmbitionBox first for non-tech, 6figr/Glassdoor),
  layoffs, funding, hiring freezes, team stability, employer type. Built on shortlist, refreshed before interviews.
- Pay tracking: every figure seen goes to `pay/observations.jsonl`; offers and the weekly review read the bands.


## 13. Interviews, offers, negotiation, exits

- Assessments: link, deadline, reminders; interviews: stages and Calendar events, slots offered in the recruiter's
  time zone; a prep brief per round from the company card, the questions others report for the role and the user's
  matching stories; debrief notes; a thank-you draft.
- Negotiation (on the user's behalf, every message approved): ask for the band first; anchor on real
  alternatives (e.g. a declined written offer); joining bonus to cover a notice buyout; a script for the
  near-mandatory "current CTC?" question. GCC offers rarely move outside band, so the levers there are joining
  bonus and buyout.
- Deadlines: offer expiry with wakes; extension requests drafted in voice.
- Exits: resignation letter, notice-period plan and buyout talks, counter-offer handling, background-verification
  pack (relieving and experience letters, payslips, Form 16, UAN); gap explanations.
- **Offer synchronization:** several offers landing together is the strongest negotiating position. The agent
  paces processes (asks slow ones to move faster, asks for extensions on fast ones) so offers converge.
- **Document vault** (`vault/`, mode 700, local only): offer letters, payslips, Form 16, relieving and experience
  letters, degree certificates, ID copies. The agent knows what is present and what's missing for each stage
  (background verification, visa and relocation), reminds before it's needed, redacts Aadhaar/PAN before anything
  is shared, and shares only on approval. Nothing in it is ever uploaded anywhere else.
- After any rejection: company cooldown recorded (default 6 months).

## 14. Freelancing

Platform map as of Dec 2026: §14a. Rules that hold across platforms:
- Gig discovery reads every platform directly (APIs, official MCPs, feeds, pages, the logged-in browser), plus
  email alerts. Proposals go out through the permission system like any other outbound action.
- Precision over volume: one 2026 study of 134k agency proposals puts Upwork's mean reply rate at ~7.45%, and connects cost money; the bot picks gigs.
- Network-sourced consulting first for senior people (ex-employers, warm ties, an "available for consulting" note):
  it beats bidding; expert networks for paid calls (an expert-network profile the user drafts once).
- Pricing: start from the user's target annual pay as a day rate, minimum floor; quarterly rate review.
- Money: 30-40% advance for unknown clients, milestone terms, one scope/contract template (IP, late fee), invoices
  rendered like resumes (GST fields, export-of-services LUT note), payment method notes (Wise/Payoneer/PayPal fees),
  ageing buckets and a chase email when overdue. No accounting system.

### 14a. Platform map (Dec 2026 survey of 204 platforms)

Verify each platform's status, fees and India payouts at use time; this market changes monthly.

**Senior AI / data profiles, ranked by return per hour of effort:**
1. Expert networks: GLG, AlphaSights, Guidepoint (paid calls, typically $200-500/hr).
2. Vetted networks: Braintrust (0% to talent), A.Team, Turing, Proxify, Second Talent, Flexiple (India/GCC teams).
3. AI-training and evaluation: Mercor, micro1, Handshake AI, Alignerr, Meridial, Mindrift, Outlier.
4. Marketplaces with an official agent path: Upwork (official MCP; position on AI/eval/agent work), Contra
   (0% commission; MCP with prepare-and-confirm on every write).
5. Bounties: Opire (small). Toptal: strong vetting, slow. **Kaggle is not income** (prizes go to a few top teams);
   it lives in the career layer as a portfolio and credential channel.
Avoid for this profile: Fiverr, Appen, PeoplePerHour, Workana, Malt (no India), Replit and Gitcoin bounties (gone).

**Non-tech India profiles:** Topmate (publishes real booking medians), LinkedIn Services Marketplace (free),
Superprof / UrbanPro / TeacherOn (0% tutoring), Pangea.app (fractional), Prolific, Pepper Content / Contentmart
(writing), Internshala / Apna (first gigs), Vedantu / Unacademy, Office Hours, Gengo / ProZ (translation), Fiverr
as a fallback. Avoid: Chegg Expert Q&A (closed), Intro.co, Clarity.fm.

**How the agent reaches each:** official APIs/MCPs where they exist (Upwork, Contra, Freelancer.com, ENTRA),
otherwise feeds, pages and the logged-in browser. The user does what only a person can: live screening interviews
and expert calls; the agent preps for them.

**`ws` state (2026-12-16):** added sources `micro1`, `handshake`, `mindrift`, `braintrust`, `mercor`, `kaggle`,
`maven`, `opire`; groups `aitraining` (aitraining.jobs' free public feed: 5,000+ open roles across ~59 AI-training
platforms, incl. their rates), `experts` (Maven's RSS of open paid
projects; GLG, AlphaSights and Guidepoint are invitation-only, so they have nothing to search), `bounties`
(Kaggle + Opire). Topmate's real booking medians come through `ws jobs ... --salary`. **Dropped:** Algora (it
stopped open-source bounties and became a recruiter). **Being added (requested):** India non-tech sources
(Superprof, UrbanPro, TeacherOn, Pepper Content, Gengo, ProZ) and Himalayas' AI-training board. **Contra:** the career bot carries its own MCP config (`bot/mcp.json`, copied into the bot's workspace as
`.pi/mcp.json` at P0 -- that file is per-bot and leaves the user's global `~/.pi/agent/mcp.json` untouched).
It points at Contra's official server (`https://contra.com/mcp`; OAuth sign-in once; every write is
prepare-and-confirm, i.e. the agent drafts and a person confirms). It points the bot at the machine's ONE ws
instance (127.0.0.1:8765), shared with the user: same browser, same cookie jar, no duplicate containers or
instances. On a product/server install that single instance runs with `WS_PROFILE=career` (section 18b); on a
personal Mac it runs full and the bot just uses the career verbs through the `ws` CLI. When deployed, the bot
lives on the same host as its ws (Oracle), so the same localhost config works everywhere.

## 15. Who it serves

- **The first users:** the primary user, their spouse, then friends. Their profiles, seeds and specifics are in
  `private/people.md` (git-ignored; this repo is public).
- **Any field:** `preferences.toml` has a `segment`; skills branch on it: sources (non-tech: Naukri, Apna, Indeed,
  staffing firms, walk-ins), templates (one-column professional, functional with gap framing), comp sources
  (AmbitionBox first), people channels (WhatsApp groups, alumni, professional bodies), freelance platforms.
- **Family mode, relocation only:** each person's bot is separate; when a household is deciding where to live,
  the two bots can share one relocation view (cities, both people's traction there, cost of living) with both
  people's consent. Nothing else is shared.

## 16. Where it runs

**Requirement (2026-12-16):** the agent must run unattended, 24/7, on an Ubuntu VPS (Oracle first choice; AWS
Lightsail is full) and never depend on the user's machines being on or the user being present. Local machines
(the Mac now, a Windows desktop later) are development and access points, not the home of the agent.

- **Headless-safe by construction (from P0):** no `screen` tool (CDP browser only); `gws` uses the file keyring
  backend on servers (`GOOGLE_WORKSPACE_CLI_KEYRING_BACKEND=file`, encryption key in the bot's secrets); `ws` takes
  its config from `.env` on the server; Pots installs as a systemd user unit with `loginctl enable-linger`; fonts
  installed for PDF rendering; Telegram and Pots pages are the only UI the user needs.
- **Logged-in sessions on a datacenter IP get more checkpoints.** Practical handling, not a limit: the bot uses
  everything (logged-in browser included) from the VPS; `ws` can route the browser's traffic through a home IP via
  its egress (the Windows desktop later is a natural home node); a checkpoint pauses that site and sends the user a
  hand-off link to clear it.
- **Migration path:** P0-P2 develop locally for speed; the bot moves to Oracle right after discovery works and
  soaks 24 h unattended there (see P2.5). The Mac is never load-bearing.
- **Portability rule:** everything we build must run on macOS, Ubuntu and Windows alike (Pots ships all three;
  `jh` and `ws` are stdlib Python; headless Chrome exists everywhere). No macOS-only paths (no osascript or
  AppleScript) in anything of ours; approvals always go through Telegram or a web page.
- **One ws per machine, shared.** All bots and the user hit the same ws instance and the same logged-in agent
  Chrome (decided 2026-12-16: no second instance, no duplicate browser containers, locally or deployed; the bot
  uses whichever ws is deployed on its host). Trade-off accepted: watchers/alerts state is shared, which is fine
  for one account; when a second person joins, filter by watcher id rather than spawning instances.
- **Per person (`person.env`):** `POTS_HOME`, `PI_CODING_AGENT_DIR`, `CHROME_PROFILE_DIR` (per person only where
  two people need separate LinkedIn/Naukri logins), Telegram bot token, time zone. Set up in P0 so the second
  person is a copy.

### 16a. Models

The bot uses whatever providers the user has configured in pi; Pots reads pi's model layer and logins
(`~/.pi/agent`). Which one does what is the person's choice in the app, kept as `[models]` in `preferences.toml` and carried out by
`kabootar/models.py`: `chat` (the bot itself), `write` (letters, resumes), `quick` (small rewrites), `work` (every helper, by the clock or started
by the bot; `bot/live/index.js` sees to it) and `sort` (hundreds of small judgements a day). The first three are Sonnet by default, the last two a flat-rate plan; `spare` takes over when a model doesn't answer or the
month's money (`cap_usd`) is used: work done while they are away moves at 70% of it, their talks and letters only at the limit. Never to a dearer one by itself.
Verified with Pots 0.9.7 installed (2026-12-17): `pots login --list` shows zai (incl. `zai/glm-5.3-flash`), the
Qwen token plan, MiniMax, Kimi, Groq, OpenAI, xAI and llama.cpp from pi's logins. Pi-extension providers are not
inherited: they load only from `"extensions"` in `$POTS_HOME/settings.json` (`npm:pi-claude-bridge` for Claude);
Antigravity comes through `pots login` -> "Google AI Pro or Ultra" (the `pi-agy` extension, subscription, no API
key). `google/*` also appears but bills the paid Gemini API key: never configure it for a bot.
Deployed: the same coding plans and API keys, configured on the server's `~/.pi/agent`.

## 17. Operations and robustness

- **Backups:** `scripts/backup.sh` nightly: `sqlite3 jh.db .backup`, tar of the workspace and `bot.json` + `memory/`
  (never `secrets/`), upload to a fixed Drive folder via gws, keep 14; the weekly health routine reads the newest one back.
- **Google auth:** the OAuth app must be published "In production" (Testing-mode refresh tokens die after 7 days);
  the health routine checks `gws auth status` and alerts on Telegram.
- **Time zones:** stored UTC; routines and `pots wake --at` converted to the machine's zone at install.
- **Idempotency:** UNIQUE keys on job, application, event; the send order in §8.
- **Crash test result (Pots 0.9.7, macOS, 2026-12-17):** `kill -9` on the gateway mid-task: launchd restarted it in
  under 3 s, the run resumed from its journal, the interrupted bash command was re-run by the bot, and exactly one
  Telegram message went out. **Finding:** the killed gateway's child process (the shell command) is *not* killed;
  it kept running as an orphan while the bot started a second copy, so the side effects ran twice. Every command a
  skill or routine runs (`jh scan`, sends, uploads) must therefore be safe to run twice at once: UNIQUE keys,
  propose-before-send in `jh act`, and a per-command lock in `jh scan`. Add a regression test for this in P0.
- **Prompt injection:** principle 5 in AGENTS.md and every outside-content skill; approvals show exact payloads.
- **Servers:** fonts (`fonts-noto-core`), headless Chrome `--headless=new --no-sandbox`, `pymupdf`; `gws` file
  keyring backend; Pots `systemd --user` + linger so it survives logout and reboot; secrets in `POTS_HOME/secrets`
  and the ws `.env`, never in git.
- **Privacy:** `out/` and `jh.db` mode 700/600; resumes and contacts never pasted into Telegram in bulk.
- **Source health:** `ws` already skips failing sources; the weekly health sample catches silent rot.

## 17b. Interfaces: the app (Kabootar) and Telegram

**Now: Telegram + Pots pages.** Telegram already gives chat, inline buttons, voice notes both ways, files, push
notifications on every device, and nothing to install or host. What doesn't fit a chat message becomes a **Pots
page**: the bot sends a link that opens a web page on any phone, tablet or desktop. Predefined page templates:
- morning brief (jobs with people paths, one-tap actions)
- company dossier (open roles, people map, hiring signals, intel, status)
- pipeline board (every application by stage)
- approvals batch (approve, edit or skip many drafts at once)
- people map / network view (who, how warm, last touch, next action)
- offer comparison (`jh comp` side by side, bands, deadlines)
- weekly review (funnel, what's working, proposed changes)
plus custom pages the agent writes for one-off needs (a relocation comparison, a salary chart). Answers on a page
(approve, choose, comment) wake the bot immediately.

**Now also: the app, Kabootar** (`kabootar/`, 2026-12-27). A pigeon carries your letters, and nothing flies without your yes. Installable
on phone, tablet and laptop. Since 30 Dec 2026 Home is the chat itself: the answer as it is written, what needs the person, the live browser beside it (take over, give back, submit), and resumes typed on their own page. Pages: Home, Jobs, Applied (every application: what needs the person first, then by stage; on a phone it opens from Today), People (each with a page of their own), a page for each company (`company.py`: the card, ratings, pay, people, jobs; Follow and Never show me set its tier), a page for each interview (`interview.py`: the brief, then "How did it go?"), the offers side by side with present pay (`offers.js`), the week in numbers (`week.js`; from Today on Sundays, from Applications always) with the weekly review's one or two proposals, Approve (an application says beside the button when a fact in its resume isn't in the usual one, and shows old and new: `changes.js`), Documents, Chat (the same conversation as Telegram), settings. Everything the bot
wrote can be corrected where it is shown. Sign-in: email and password, Google, Telegram; people come in by invite, and their account, browser
and bot are made by `deploy/person.sh` in under a minute. The first visit is six questions, saved as they are answered.
- `kabootar/` runs as its own Unix user: `web.py` (pages, API), `ledger.py` (approvals), `gate.py` (the bots' socket), `telegram.py`,
  `signin.py`, `push.py`, `hub.py`. `desk.py` runs once per person, as their bot's account: it reads and writes their workspace. `safe.py` runs once per person under a third account (§8).
- Standard library only, like `jh`. The page is plain JavaScript without a build step.
- `python3 -m kabootar.demo` runs all of it on a laptop with made-up people: use it for every change and every review. Deployment: `deploy/README.md`.
- Not built yet: the optional view two people share, and letting two bots talk.

**Other agents** (since 30 Dec 2026): Claude Code, Codex, Cursor or a script reach Kabootar at `POST /mcp` (plain JSON-RPC, no session) or with the
command `kabootar`, each with a key of its own from Me. They look up jobs, people, applications, documents and what waits, add a job, and talk to the bot
(`ask`, in a chat the person sees). Answering a request is no tool: a yes stays the person's. claude.ai's own connectors need OAuth and don't work yet.

## 18. What makes it better than what exists

The two projects with real adoption (career-ops ~89k stars, ai-job-search ~76k) proved the shape: local-first,
skill-driven, human-in-the-loop. This goes further:
1. **Verified-open jobs only**, scored for ghosting, delivered within hours, from every source incl. email digests.
2. **People as a co-equal engine**: a warm map and a ranked people path for every job, recruiter relationships kept.
3. **Inbound and outbound**: tuned profiles bring recruiters to the user while the agent goes out.
4. **Durable and proactive**: it runs on its own schedule, survives crashes, and costs nothing while idle.
5. **Truth-locked writing in the user's voice**, checked in code (`jh claims`), not just in a prompt.
6. **Real money for India and abroad**: CTC to in-hand, buyouts, ESOPs, net pay abroad, market bands over time.
7. **Safe by construction**: one approval ledger, a hard browser gate, never-auto actions, injection-safe reading.
8. **Whole arc**: from choosing targets to notice period and joining, plus a freelance practice that gets paid.
9. **Any person, any field**: segment-aware sources, templates, channels; one bot per person.
10. **Portable**: the same skills and CLIs work in Pots, plain pi, Claude Code or Codex.

## 18b. Packaging the product: the career profile of ws

The product cannot ask users to install the whole web-search-mcp (torrent, media download and Telegram-bot
capabilities have no place in a job agent -- unnecessary attack surface and trust cost). It also must not fork ws:
a copied subset drifts. The carve-out that stays in sync is a **profile inside ws** (ws is our own codebase):

- `WS_PROFILE=career` (env or CLI flag) on the server and on `ws`:
  1. **Import-level exclusion** -- irrelevant modules are never imported or registered: media sources, downloads,
     torrents, Telegram files/bots, movies, transcribe, shopping/prices, papers, personal (Google is `gws`
     separately), deep research, the human search UI. A tool that is not imported cannot be called, even via
     `call`, and contributes nothing to the process.
  2. **Advertised tools** -- only career-relevant ones: jobs (all source groups), reviews (employer), news, search,
     fetch, browser, watch/alerts, crawl, wayback, knowledge, setup, server_status. Builds on the existing
     `MCP_TOOLS`/`_advertised` machinery and the merged tool surface.
  3. **CLI help filtering** -- `ws help` shows only the profile's verbs, so an agent reading the CLI never sees
     media/torrent options.
  4. **Profile test** -- a mode of `capability.py` asserting the profile: career tools answer, excluded tools are
     absent. Runs in CI and at install.
- **Sync = a version pin, not a copy.** The product repo installs ws as a pinned dependency (`uv tool install`
  from the ws repo, or a git submodule at a tag) and runs it as `WS_PROFILE=career web-search-mcp`. Upgrading the
  product = bump the pin; the profile semantics live upstream, so both sides move together.
- One ws instance per machine, shared (see section 16). The profile exists for product/lean installs; a personal
  Mac may run ws without a profile and share it with the bot.
- Implementation home: ws itself (small change: a module registry consulted at startup -- the pieces already
  exist). Spec this to the ws agent; jobhuntai only documents the profile name and required tool list.

## 19. Borrowed from (ideas; code only where MIT/Apache)

career-ops (scan-outside-the-agent, follow-up cadence 7/3/1 days, voice DNA, anti-slop gate), career-ops-india
(ghost score, CTC lens, India company list), ai-job-search (drafter/reviewer, PDF text-layer check,
relevance-weighted cutting, outcome loop), seekter (alert emails as discovery, posting-as-data rule, answers log),
Resume-Matcher (deterministic ATS checks), ats-resume-agent (claims validator), Morrow (missing-facts inbox),
RenderCV/JSON Resume (structured CV), JobSpy (schema), NopeRi (Naukri API approach, in ws), freehire (event ledger +
inbox linkage), inbox-zero (mail triage), humanize (nine levers), upwork-skills (skill-pack shape for freelancing),
outreach-kg-demo (warmth with time decay), Eklavya (onboarding). AGPL/no-licence projects: ideas only.
A `NOTICE` file credits them.

## 20. Phases (outcome-first: people and inbound from week one)

| Phase | Scope | Done when |
|---|---|---|
| P0 Foundation (2 d) | separate macOS user or VM; Pots + Telegram (`wakeFrom`); `person.env`; ws + gws checks (gws re-auth, OAuth app published); `jh init`, schema, tests, backup + restore; AGENTS.md; minimal preferences; LinkedIn export taken | Telegram round trip; a routine runs `jh`; killing the gateway mid-run resumes it; a backup restores |
| P1 Profile and people (3 d) | onboarding, presence (LinkedIn/Naukri proposals), people skill: warm map + 20-40 target companies chosen with warm ties | the user's profile and voice saved; profile edits proposed; a ranked people list for 5 target companies |
| P2 Jobs (3-4 d) | jh scan (watchers, target boards, alert emails, groups incl. abroad), verify, fit, ghost, employer type, digest | 10 random promoted jobs all open at the employer; no duplicates; a quiet scan makes zero model calls; a no-salary posting isn't excluded |
| P2.5 Go always-on (0.5-1 d) | move bot + ws to Oracle (Ubuntu): systemd user unit + linger, file-backend keyring, fonts, Kaggle token in `.env`, session migration, 24 h unattended soak | 24 h with zero manual help: digest, scan wakes and approvals all arrive on Telegram from the server |
| P3 Outreach and tailoring (3 d) | referral and hiring-manager notes, tailor (templates, claims, reviewer, PDF), `jh act` + Telegram buttons + ws gate change | first warm ask sent after approval; 5 PDFs pass pdfcheck; a seeded invented number is caught |
| P4 Apply and inbox (3 d) | apply skill, archive, follow-ups, inbox taxonomy and drafts, assessments, scheduling | approve flow on Greenhouse, Lever, Workday postings; second apply refused; expired approval does nothing; recruiter mail lands in the pipeline |
| P5 Intel, pay, offers (2-3 d) | company cards, pay store, interview briefs, jh comp, negotiation, exits | cards for 5 targets; two offers compared and checked by hand; offer deadline wakes the bot |
| P6 Freelance and portfolio (3 d) | freelance skill on the shortlisted platforms, profiles, invoices; portfolio site help | 10 scored gigs; 2 proposals approved; an invoice PDF; an overdue chase draft |
| P7 Second person and learning (3 d) | second person's bot (onboarding imports her existing Claude career project if exported), segment branching, weekly review | her bot runs alone; the weekly review proposes a change from data |
| P8 Pages polish | the predefined Pots page templates (§17b) refined from real use | each template used for a week without manual fixes |
| P9 PWA | installable app over jh.db + page templates | later |

## 21. Risks

- Pots is young (0.9.x) and pi-durable's API is experimental: pin versions; our code is CLIs + skills, so plain
  `pi` + cron is a working fallback.
- Account checkpoints on LinkedIn/Naukri: human pacing, caps, the pause-and-hand-off brake, residential egress.
- Source rot: many sources, ws health skipping, weekly sample check, email digests as a second channel.
- Wrong or duplicate sends: ask by default, one ledger, hard browser gate, unique keys, send order.
- A bot with full control of an account: separate user/VM, Telegram allowlist, no payment ability.
- Cost: zero-token routines, cheap children, prompt cache.

## 22. Open questions

1. ~~First host~~ Decided: develop locally, but the agent's home is an Ubuntu VPS (Oracle) from P2.5; headless-safe from P0. A Windows desktop later becomes the optional residential node.
2. ~~LinkedIn~~ Decided: full browser use at human pace (search, profiles, connect, message); outbound actions go through the permission system (§8).
3. Paid sources (Apify actors, paid APIs): the new AI-training feed is free; anything paid still needs a yes/no.
4. ~~Models~~ Decided: default `zai/glm-5.3-flash`, any pi provider; split in §16a.
5. Second person: no bot, but her career work was set up in Claude (a project). Export its files (instructions,
   skills, logs, tracked applications) when P7 starts so onboarding imports them instead of starting over.
6. ~~Contra MCP~~ Decided: it lives in the career bot's own `.pi/mcp.json` (from `bot/mcp.json`), never in the
   global pi agent config.
7. ~~Kaggle token on Oracle~~ Decided: yes.
8. Master CV: deferred by decision (2026-12-16) -- keep the canonical numbers, collect every resume file in
   `private/resumes/`, resolve the open questions later.

## 23. Council and research disposition

Reviewed by three council members (coverage, strategy, engineering) and four surveys; notes in
an archive outside this repo, so build agents work from this plan only. Adopted: injection policy; profiles and
inbound; freelance money loop; offer-to-joining; assessments; idempotent send order; expiring approvals; never-auto
list; missing data never excludes; no auto-refit of weights; outcome-first phase order with people and inbound in
week one; notice and employer type as first-class; segment-aware second user; one approval system with a ws gate
change; jh cut to 5 tables + files; per-person env from P0; residential browser. Changed: Naukri refresh stays but
at human pace (council split). Removed 2026-12-17: every per-site prohibition (no-scraping, read-only, submit-by-hand);
the permission system is the single governance layer. Not adopted: dropping YOLO applies (user wants it).

