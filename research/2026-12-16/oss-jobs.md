# OSS AI Job-Search Projects Survey (Dec 2026)

Method: GitHub REST API (authenticated via `gh api`) for stars / last push / license / archived flag, checked 2026-12-16. "Last activity" = `pushed_at` month unless stated. Star counts move daily; treat as order-of-magnitude. Repo URLs are canonical (several projects were renamed/moved — the old path still redirects).

---

## 1. career-ops-hq/career-ops (was santifer/career-ops)
- URL: https://github.com/career-ops-hq/career-ops
- Stars: ~88,900 | Last activity: Dec 2026 (pushed 2026-12-16) | License: MIT | Forks: 16,142 | Archived: no
- What it does: Agent-CLI-driven job hunt ("paste a job, it tells you if it's still open and if it fits, tailors your CV, drafts answers — **you** press Submit"). Explicitly NOT auto-apply.
- Distinctive ideas:
  1. **The career-ops Map** (v2.0): a shared, reviewed registry of employers ("from the web or by pull request") feeding millions of postings to *all* users — discovery happens in a scan script, not in the agent's context, so token cost drops and the CV never leaves your machine.
  2. 55+ **provider modules** behind one `portals.yml` (ATS APIs, XML/RSS, markdown feeds, local parsers, Playwright), all reading from a single configured data root.
  3. **Mode-based UX** (find/evaluate/apply/interview/after-you-apply/profile) implemented as shared `AGENTS.md` skills + a CLI wrapper so any AI CLI (Claude Code, Codex, Gemini CLI, Antigravity) can drive it.
  4. Go **Bubble Tea/Lipgloss dashboard TUI** for the scored list, with "do not apply" counts.
  5. Playground of 20+ hardcoded target companies (AI labs, voice AI, LLMOps…) plus a Go/PDF pipeline that renders tailored CV + cover letter via Playwright→HTML→PDF.
- Weak/brittle: the Map is a shared, centrally-curated corpus — latency, coverage gaps and availability are outside your control; heavy Playwright scraping is fragile against LinkedIn/Indeed anti-bot; the whole thing presumes you own an AI CLI with a paid quota; it's a shell + YAML + skills rather than a library you can embed (no clean Python/TS API). Star count is inflated by press (Wired, Business Insider, Product Hunt) and is a marketing artifact more than a usage signal. 16k forks, most near-identical clones, many stale.
- **Verdict: BORROW-CODE** (architecture: scan-vs-agent split, provider-module registry, mode-based skills, human-in-the-loop Submit gate) + **BORROW-IDEA** (the shared employer registry/Map — but re-implement as your own India-first ATS registry, don't depend on theirs).

### 1b. career-ops forks (India / locale forks)
- `BobbyWang0120/career-ops` (★111, MIT, pushed 2026-07) — the canonical "14 skill modes, Go dashboard" fork description; the real upstream for most clones. `Yuvraj3905/career-ops` ★58 (2026-11, MIT), `AKCodez/career-ops` ★46 (2026-04).
- `itsmedhawal/career-ops-india` — https://github.com/itsmedhawal/career-ops-india — **★12**, MIT, last push **2026-04** → effectively abandoned; "AI job search system built for India on Claude Code".
- `DottsGit/hermes-career-ops` ★10 (2026-04, no license) — ports career-ops to Hermes Agent.
- `hikarushane/career-ops-desktop` ★49 — desktop wrapper. `dingcodingco/jobkit-kr` ★6 — Korea fork with **post-truth verification of postings under Korean law** (interesting: legality-aware posting validation). `youngledo/ai-job-search-cn` ★51, `davicalvarenga/ai-job-search` ★31 (Brazil), `p3ji/ai-job-search-ca` ★16, `anjolok1997/ai-job-search-uk` ★11, `erikpr1994/ai-job-search-spain` ★10, `andreadorizza/ai-job-search-italy` ★9.
- Weak/brittle: the fork ecosystem is mostly copy-paste with a changed market list; no India-specific *data* (Naukri/Internshala/Apna adapters, Indian ATS, ₹ salary bands) and **no real traction** — the India fork has 12 stars and stopped in April. Locale forks prove the design works but nobody has solved a real market's job data.
- **Verdict: SKIP** the forks as code sources (they are stale clones of the upstream). **BORROW-IDEA** only: the per-market *portal-skill* pattern and the Korea fork's "is this posting legal/real?" check — highly relevant to India's fake-posting problem.

## 2. ai-job-search-dev/ai-job-search (was MadsLorentzen/ai-job-search)
- URL: https://github.com/ai-job-search-dev/ai-job-search
- Stars: ~76,300 | Last activity: Dec 2026 (2026-12-16) | License: MIT | Forks: 24,061 | Archived: no
- What it does: Full "AI job application framework" that runs *inside* Claude Code: evaluate postings, tailor a LaTeX CV, write cover letters, prepare interview packs, track applications — slash-commands `/setup /scrape /apply /rank /interview /outcome /notion-sync /gmail-sync /html-report /upskill /expand /add-portal /add-template`.
- Distinctive ideas:
  1. **Drafter–reviewer separation**: a second agent with a *fresh context* researches the company and critiques the drafts; the drafter then revises. (Real quality lever, and cheap to copy.)
  2. **PDF verification loop**: compiles the LaTeX CV, then *visually inspects* the PDF and fixes `\needspace`, `\enlargethispage`, font fallbacks until layout is clean; then verifies the **ATS text layer** (`pdftotext`) for contact details, reading order and keyword coverage. Stops keywords the profile can't support ("honesty rule").
  3. **Relevance-weighted CV cutting**: when a CV overflows 2 pages, cuts the lowest-scoring *bullet* (scored by relevance-to-posting × uniqueness × whether the cover letter depends on it) instead of dropping the oldest section.
  4. **Market portals as copyable skills**: `/add-portal` scaffolds a per-board CLI skill (search URL pattern, result structure, access rules) and live-test-runs it; community board skills live in `ai-job-search-dev/community-portals`. Also ships a **"read the code before you trust it"** checklist for third-party portal skills (check network calls, `package.json` deps, no lifecycle scripts) — a genuinely novel trust model for skill marketplaces.
  5. **Outcome-driven loop**: `/outcome` archives the *exact* CV/cover-letter/posting you sent, `/interview` builds prep from that archive, `/outcome followup` drafts (never sends) a follow-up in your style after N days of silence, and `/setup` later calibrates the fit framework from what actually produced interviews.
- Weak/brittle: LaTeX toolchain is a hard dependency (lualatex/xelatex, TinyTeX/MiKTeX) — heavy for an Indian user on a laptop, and PDF rendering breaks constantly; the whole thing assumes Claude Code's subagent feature; token-hungry (explicitly trades cost for fewer broken PDFs); `/gmail-sync`/`/notion-sync` need real OAuth connectors and leak your real inbox; the score is judged against *your own* framework, not the market's; community portal skills are untrusted code by the authors' own admission; 24k forks, mostly forks-of-forks with no India data.
- **Verdict: BORROW-CODE** (drafter-reviewer split, PDF/ATS verification loop, relevance-weighted cutting, archived-application corpus, portal-skill registry + supply-chain checklist) and **BORROW-IDEA** (outcome→calibration loop). This is the highest-value code in the whole survey.

## 3. feder-cr/Jobs_Applier_AI_Agent (formerly Auto_Jobs_Applier_AIHawk / AIHawk)
- URL: https://github.com/feder-cr/Jobs_Applier_AI_Agent
- Stars: ~32,900 | Last activity: Dec 2026 (2026-12-10) | License: MIT | Forks: 4,794 | Archived: no
- What it does: "AIHawk" — reads your resume, searches millions of postings from 38 public sources (rebuilt every 5 hours, searched locally), LLM-scores each posting 1–5 against your resume, you pick, then a real Firefox opens the company's form, fills fields, attaches the CV, submits, and **keeps a screenshot + the page's answer for every application**.
- Distinctive ideas:
  1. **Human-in-the-loop batch gate**: score → shortlist (50/page) → you select → "say yes once" → it applies to the selected set.
  2. **Dead-posting pre-check**: cheap non-browser check that a posting is still open before launching the browser, to avoid wasting an application.
  3. **Evidence capture**: screenshot + the form's response text archived per application (great for debugging, appeals, and for training your own scorer).
  4. **Own hosted index** (38 sources rebuilt every 5 h) instead of live scraping per query — fast and cheap, at the cost of freshness and a big crawl bill.
  5. Provider-agnostic cost routing via an LLM router key (OrcaRouter) — ~$5 credit for hundreds of applications.
- Weak/brittle: **cost model depends on paid LLM calls per application**; Firefox-driven form filling breaks whenever an employer changes their form template (Workday/Greenhouse are notoriously brittle); the 38-source crawl index goes stale and its provenance is opaque; auto-submitting without human review risks mass-rejection, spam flags and ToS breaches; no ATS-quality guarantees; MIT but the "AIHawk" branding plus a paid referral link smells like lead-gen.
- **Verdict: BORROW-CODE** (pre-check → apply → evidence-capture loop; the screenshot archive is gold) + **BORROW-IDEA** (your own periodically-rebuilt, India-first ATS index). **SKIP** the auto-submit-without-review path — that is the ban vector.

## 4. speedyapply/JobSpy
- URL: https://github.com/speedyapply/JobSpy
- Stars: ~5,070 | Last activity: Nov 2026 (2026-11-20) | License: MIT | Forks: 997 | Archived: no
- What it does: Python library + CLI + **MCP server** that scrapes LinkedIn, Indeed, ZipRecruiter, Glassdoor, SEEK, **Naukri**, HelloWork, Bayt, BDJobs and Google Jobs into one DataFrame/dict with a single call.
- Distinctive ideas:
  1. **One uniform schema across 10 boards** (title, company, location, date_posted, description, job_url, job_type, salary, etc.) — the de-facto interchange format for the whole ecosystem.
  2. Ships an **MCP server** (`mcp-server` entry point) so any agent can call it without Python glue.
  3. Proxy rotation + per-board "results per site" + `fetch_description` (one extra request per job) — the practical knobs needed to scale scraping.
  4. India-relevant: **Naukri and BDJobs are first-class boards**; no other top project covers India.
- Weak/brittle: scraping-only (no apply, no scoring); breaks constantly as boards change markup or add bot-defences; `requests`/`beautifulsoup` DOM parsing is brittle; some boards (LinkedIn/Indeed) will rate-limit or ban your IP — JobSpy is the single biggest ToS liability in the stack; salaries are mostly missing on LinkedIn/Indeed; **stars are flat** (~5k, no growth in months) — it is infrastructure, not hype, but its reputation is "abandoned upstream" in some forks.
- **Verdict: BORROW-CODE** — the unified schema, the MCP wrapper pattern, the proxy/description knobs, and the Naukri adapter are directly reusable. Pair with your own ATS-first sources to reduce scraper risk.

## 5. Pickle-Pixel/ApplyPilot
- URL: https://github.com/Pickle-Pixel/ApplyPilot
- Stars: ~1,920 | Last activity: **Mar 2026 (2026-03-08)** | License: AGPL-3.0 | Forks: 668 | Archived: no
- What it does: "Applied to 1,000 jobs in 2 days. Fully autonomous." Pipeline: Discover (5 boards + 48 Workday portals + 30 direct career sites) → Enrich (JSON-LD / CSS selectors / AI extraction) → Score 1–10 → Tailor resume → Cover letter → Claude Code + Playwright MCP fills and **submits** real forms.
- Distinctive ideas:
  1. **Employer-portal adapters at scale** (48 Workday + 30 direct career sites) — the most complete ATS coverage of any project here.
  2. **Three-tier enrichment** (JSON-LD → CSS selector → AI extraction) instead of one brittle scraper.
  3. Explicit comparison table against AIHawk (discovery breadth, 1–10 scoring, per-job CV rewrite, form navigation beyond Easy Apply).
  4. "Never fabricates" claim on tailoring + Gemini free tier sized for the whole run (15 RPM / 1M tokens/day).
- Weak/brittle: **stale since March 2026** (9 months) — Workday/Greenhouse form templates change often, so the 48-portal list is probably rotten; AGPL-3.0 is a licence landmine if you copy code into a non-AGPL product; requires Claude Code CLI + Playwright MCP + Gemini key + Chrome (heavy); the "1,000 jobs in 2 days" claim is the exact behaviour that gets accounts banned and spam-flags recruiters; no tracker, no interview loop, no outcome feedback.
- **Verdict: BORROW-IDEA** (multi-ATS adapter registry + tiered enrichment). **SKIP** the code: stale, AGPL, and its headline feature is the risk we must not copy.

## 6. Resume tooling (the "tailor + compile" layer every job agent needs)

### 6a. rendercv/rendercv
- URL: https://github.com/rendercv/rendercv — Stars ~18,150 | Last activity: Dec 2026 (2026-12-14) | License: MIT | Forks 1,406
- What it does: YAML/Markdown → typographically excellent, ATS-friendly PDF resumes for academics & engineers (LaTeX/typst/PDF output).
- Distinctive ideas: versioned YAML data model + Jinja templates (so a "tailored CV" = a *diff* on structured data, not a rewrite of prose — far more reliable for an agent); multiple theme engines; DOI/bibliography support; `rendercv` was formerly `sinaatalay/rendercv` (the old path 404s — check the rename if you pin deps).
- Weak: LaTeX toolchain, non-trivial install, English/academic bias, no ATS "keyword truth" layer.
- **Verdict: BORROW-CODE** (the structured-resume data model — an agent edits YAML fields, not prose, so tailoring is verifiable and diffable).

### 6b. reactive-resume/reactive-resume
- URL: https://github.com/reactive-resume/reactive-resume — Stars ~46,660 | Last activity: Dec 2026 (2026-12-13) | License: MIT | Forks 5,036
- What it does: self-hosted resume builder with a rich editor, PDF export, **plugin system** (headless browser + AI plugins) and public API.
- Distinctive ideas: plugin architecture lets you add an LLM "tailor my resume to this JD" plugin; local/self-hosted privacy; desktop app; a `rxresu.me` hosted instance that other OSS projects integrate with (e.g. job-ops exports through it).
- Weak: heavy stack (React + Nest + Chromium plugins) for a headless agent; plugin API means running a browser on the server; Notion-style schema is verbose.
- **Verdict: BORROW-IDEA** (plugin/extension points + "export CV PDF through a resume engine" as a pluggable step). **SKIP** embedding the whole app.

### 6c. xitanggg/open-resume
- URL: https://github.com/xitanggg/open-resume — Stars ~9,020 | Last activity: **Oct 2024 (2024-10-29)** | License: AGPL-3.0 | Forks 1,049
- What it does: browser-based resume builder + resume **parser** (parse a PDF into editable fields), the de-facto "open resume" many agents use as a front-end.
- Distinctive ideas: two-way PDF → structured resume; zero-backend, client-only, so the CV never leaves the browser — a privacy story you can copy; JSON schema shared with the resume ecosystem.
- Weak: **stale since 2024** (2 years) — parsing models and PDF layout assumptions rot fast; AGPL-3.0; no tailoring/AJT features.
- **Verdict: BORROW-IDEA** (client-side-only CV handling as a privacy guarantee). **SKIP** the code as-is; use a modern parser (e.g. `pypdf`/PyMuPDF/ResumeParser) instead.

### 6d. jsonresume (jsonresume/jsonresume.org; formerly jsonresume/resume-cli)
- URL: https://github.com/jsonresume/jsonresume.org — Stars ~370 | Last activity: Dec 2026 | License: MIT | Forks 77 (mono-repo; `jsonresume/resume-cli` is archived and points here). Older well-known repo: `jsonresume/resume.json` (the schema/template repo).
- What it does: the **de-facto JSON Resume schema** (a public, stable, ATS-parseable résumé data format) + a CLI + hosted theme registry.
- Distinctive ideas: a *stable interchange format* for résumés that any tool (agents, ATS, template engines) can read; huge theme/registry ecosystem; `jsonresume` was the first "résumé as data".
- Weak: schema v1 is thin (no projects/skills depth, no localization), tooling is fragmented across CLI/theme repos, the org's repo structure is now confusing (cli archived), stars understate its real reach.
- **Verdict: BORROW-CODE** (adopt JSON Resume as the canonical résumé schema for your agent — it is the only résumé format with ecosystem-wide adoption).

## 7. Trackers / application workspaces (the "system of record" layer)

### 7a. DaKheera47/job-ops
- URL: https://github.com/DaKheera47/job-ops — Stars ~4,310 | Last activity: Dec 2026 (2026-12-02) | License: **custom (source-available, no-paid-hosting)** — GitHub reports `NOASSERTION` | Forks 585
- What it does: "DevOps principles applied to job hunting" — self-hosted pipeline (Docker/Next.js) that scrapes 10+ boards, AI-scores 0–100 against your profile, tailors CVs, exports PDF locally (or via Reactive Resume), and **auto-detects interviews/offers/rejections from Gmail**; multi-AI-provider support.
- Distinctive ideas: 1) **pipeline/CI metaphor** — stages with logs, retries, artifacts; 2) board breadth incl. niche/sponsorship boards (Adzuna multi-country, Hiring Cafe, startup.jobs, Working Nomads, Gradcracker, UK Visa Jobs, EuroJobs, WUZZUF/Khamsat Egypt); 3) Gmail-as-status-channel (no manual logging); 4) Codex-in-Docker as an agent backend (`codex login`).
- Weak/brittle: **non-OSI licence** ("you cannot sell… no paid hosted services") — do not copy code into a product; heavy Docker stack; board scraping breaks; Gmail OAuth + LLM cost; no interview prep.
- **Verdict: BORROW-IDEA** (pipeline/stage model + Gmail status detection). **SKIP** the code (licence).

### 7b. Gsync/jobsync
- URL: https://github.com/Gsync/jobsync — Stars ~1,600 | Last activity: Dec 2026 (2026-12-15) | License: MIT | Forks 293
- What it does: self-hosted job application tracker + AI assistant (in-app chat), PDF résumé export/import, automated job discovery, **MCP server** for agent integration, and a browser extension.
- Distinctive ideas: 1) **pgvector-ready Postgres** for résumé/knowledge-base embeddings; 2) first-class **MCP server + browser extension** pairing (agent writes, extension fills); 3) fully-local model support (Ollama `qwen3.5:9b` tested end-to-end, plus deepseek/gpt-6) — the only tracker here that is truly offline-capable; 4) "Just track it" mode (no docs, no AI) for low-effort postings; 5) bundled Postgres with one-way SQLite→Postgres migration.
- Weak/brittle: needs a server + Postgres (bundled container = heavy); `ENCRYPTION_KEY` rotation makes stored API keys unrecoverable; known-good model list is narrow (tool-calling regressions bite); discovery quality unclear.
- **Verdict: BORROW-CODE** (tracker schema + MCP server surface + local-model-first provider design). **BORROW-IDEA** (the browser-extension + MCP pair).

### 7c. AienTech/dossier
- URL: https://github.com/AienTech/dossier — Stars ~5,990 | Last activity: Dec 2026 (2026-12-13) | License: AGPL-3.0 | Forks 1,197
- What it does: the most *product-complete* OSS job search: profile → base résumé (16 themes) → **Positions** (multi-portal search with de-duplication across portals, scoring, one-click application) → tailored CV + cover letter drafts → application board/funnel dashboard → MCP connector → Gmail/Calendar.
- Distinctive ideas: 1) **cross-portal de-duplication** ("every posting lands once, even when several portals list it") + polite scraping honouring robots.txt; 2) **"Never invents experience"** — gaps are surfaced as gaps, drafts use only profile facts; 3) **budgeted agent**: ≤3 named daily searches, "budget of three first-page source requests per rolling 24 h (failed attempts count)" — a genuinely novel rate-limit-as-feature; 4) **MCP connector with drafts-as-review** (Claude may write but not send); 5) Gmail + Calendar two-way sync, "offer interview times you're free"; 6) startups from YC + HN "Who is hiring?" with location/remote-country filtering.
- Weak/brittle: AGPL-3.0 (copying code into a closed product forces you to open-source); German-first product (Bundesagentur für Arbeit), portals JSearch/Adzuna/FreeHire — **no Indian boards**; German/English interface; 5.9k stars is impressive but still 1/15 of career-ops.
- **Verdict: BORROW-IDEA** — this is the best *product* reference (de-dup, request budget, gap-not-invention, MCP-draft-only). **SKIP** the code (AGPL + Germany-only portals).

## 8. DanielPan12/JobHuntBot
- URL: https://github.com/DanielPan12/JobHuntBot — Stars ~900 | Last activity: Nov 2026 (2026-11-30) | License: MIT | Forks 73
- What it does: "Agent-led job application workflow with a local progress-tracking dashboard — works with **any** AI agent that can read files." Bilingual (zh/en) README.
- Distinctive ideas: 1) **agent-agnostic**: the agent only needs file read/write, so it works with Claude Code, Codex, Cursor, Gemini CLI, OpenCode — no bespoke API; 2) CSV-driven **local dashboard** (static HTML served over http:// — with the explicit gotcha that you must launch via `start-dashboard.sh`, not double-click `dashboard.html`, or the browser blocks `file://` fetches); 3) explicit `references/safety-and-boundaries.md` (a written boundary contract for what the agent may do unattended); 4) "faster form filling" profile template.
- Weak/brittle: CSV + static HTML = no concurrency, no relational integrity; the safety doc is prose, not enforced policy; heavy Chinese-first framing; small community.
- **Verdict: BORROW-CODE** (the agent-agnostic file-contract + CSV tracker + written safety boundaries — cheap and very reusable).

## 9. The "skills" layer (Claude Code / Codex / Cursor skill packs — 2026's dominant shape)

### 9a. kevin-2023-code/job-agent
- URL: https://github.com/kevin-2023-code/job-agent — Stars ~180 | Last activity: Dec 2026 (2026-12-08) | License: MIT | Forks 25
- What it does: 11 named skills (`job-setup job-sync job-run job-scan job-evaluate job-tailor job-apply job-track job-prep job-outreach job-practice`) for Claude Code / Codex / Cursor / Copilot / Gemini CLI.
- Distinctive ideas: 1) **A–F grade on six weighted dimensions** per role, with every must-have mapped to the résumé; 2) **star stories library** (`job-setup` drafts STAR stories; `job-prep` maps likely questions to your STAR examples) — an interview-memory layer nobody else has; 3) **honest weekly numbers** and a "log of what it couldn't do" in `job-run`; 4) explicit "What it won't do" contract (no invention, no submit unless set, no passwords/CAPTCHAs, decline self-identification questions); 5) **connected mode** — talks to a hosted `trueinterview.io` MCP (résumé, answers, tracker live in *your account*, synced back) vs local mode.
- Weak/brittle: the default mode **uploads your résumé, form answers and tracker to a third-party server** (TrueInterview MCP) — a privacy decision you must make consciously; another LLM (Claude via OpenRouter fallback) writes your answers; it's a thin wrapper over a commercial service, so "open source" partly conceals a SaaS dependency; small community; people-search pulls public LinkedIn profiles via Apify (ToS grey).
- **Verdict: BORROW-IDEA** (six-dimension A–F scoring rubric, STAR-story bank, weekly-honest-numbers report, explicit "won't do" contract, connected/local mode split). **BORROW-CODE** the SKILL.md structure only.

### 9b. galiprandi/job-seeker
- URL: https://github.com/galiprandi/job-seeker — Stars ~160 | Last activity: Dec 2026 (2026-12-14) | License: MIT | Forks 34
- What it does: "Automate your job search with your favorite coding agent. Skills, guides, and scripts that any agent (Devin, Claude, …) can use."
- Distinctive ideas: agent-neutral skill+scripts bundle; likely a compact "start here" template (install-and-run).
- Weak/brittle: small, young, no traction signal beyond stars; less differentiated than job-agent.
- **Verdict: BORROW-IDEA** (portable skill+script layout).

### 9c. Paramchoudhary/ResumeSkills
- URL: https://github.com/Paramchoudhary/ResumeSkills — Stars ~3,660 | Last activity: **Jun 2026 (2026-06-19)** | License: MIT | Forks 299
- What it does: a collection of agent skills for resume optimisation, job applications and career development (ATS scoring, tailoring, cover letters, interview prep).
- Distinctive ideas: decomposed single-purpose skills (one skill = one job) — the canonical "skill pack" pattern; large star count for a skills-only repo shows the *format* is what people star, not the tooling.
- Weak/brittle: **stale since June 2026**; no live code to run; quality unverifiable from stars; ATS-optimisation advice in skill prompts is easy to game and often wrong.
- **Verdict: BORROW-IDEA** (one-skill-one-job decomposition + ATS keyword-check skill).

### 9d. varunr89/resume-tailoring-skill · proficientlyjobs/proficiently-claude-skills
- `varunr89/resume-tailoring-skill` — ★942, MIT, **last push Mar 2026** (stale). `proficientlyjobs/proficiently-claude-skills` — ★499, **no licence file**, last push Mar 2026 (stale, and licence-unclear = don't copy).
- Both: skill packs for tailoring + cover letters. Stars are 2026-Q1 hype residue; neither ships a runtime.
- **Verdict: SKIP** (stale, no runtime, licence-unclear) — read at most for prompt wording.

### 9e. pqthangv/AutoInternshipClaude
- URL: https://github.com/pqthangv/AutoInternshipClaude — Stars ~420 | Last activity: Dec 2026 (2026-12-16) | License: MIT | Forks 32
- What it does: skills for **ChatGPT (beta) as well as Claude** to find internships, tailor the résumé, fill applications and track them — one of the few that targets non-codegen hosts.
- Distinctive ideas: internship-first scope (India-friendly, campus hiring is a different funnel); host-agnostic skill design; application tracking inside the skill.
- Weak/brittle: ChatGPT "beta" skill support is shallow and may break; internship market ≠ experienced market; no ATS/board adapters to speak of.
- **Verdict: BORROW-IDEA** (host-agnostic skill packaging; internship funnel as a separate mode).

### 9f. LofiSu/OfferHunter · GresonKwan/JobOK · wanyichen06/LLMInternSkill · ayush488-glitch/ai-career-planner-skill · ArsenOria/tau-job-research-skills
- OfferHunter ★212 (Nov 2026, MIT): **STAR-résumé skill** — formats experience as STAR bullets, bilingual examples; a distinct "achievement bullet generator" primitive worth having.
- JobOK ★471 (Jun 2026, MIT): Chinese-market "**evidence-driven**" job agent — advantage mining, JD matching, résumé optimisation, interview training, delivery tracking (evidence-first, same spirit as ai-job-search).
- LLMInternSkill ★361 (Aug 2026, MIT): LLM internship résumé + job-search Codex skill with an **"evidence guard"** (no unsupported claims) and interview prep.
- ai-career-planner-skill ★199 (Apr 2026, MIT): a 6-month personalised plan to land a US AI job — useful as a *strategy* artefact, not code.
- tau-job-research-skills ★115 (Nov 2026, MIT): LinkedIn search skills for chat — CV briefs, search plans, **evidence-based shortlists**, optional Apify (pairs with its `tau-linkedin-job-research-mcp` ★117).
- **Verdict: BORROW-IDEA** for OfferHunter (STAR bullets), JobOK/LLMInternSkill (evidence guard), tau (search-plan + evidence shortlist). SKIP the rest.

### 9g. Pi-ecosystem job extensions (via shaftoe/awesome-pi-coding-agent, ★210, updated daily)
- `pi-job-search` (npm), `job-agent-skills` / `@alanstill9966/job-agent-skills` (npm, "North American edition: ten skills"), `@false00/pi-linkedin` (npm, resume-driven LinkedIn search + ranking), `revazi/pi-career` (GitHub, native Pi extension + Agent Skill, "deterministic Career Core workflows").
- **npm weekly downloads: 21 / 27 / 71 — essentially zero.** Stars on the awesome-list entries are not usage.
- **Verdict: SKIP** (no traction, no India coverage) — but note the *packaging idea* (a pi extension + SKILL.md pair) if you ship your agent as a pi extension.

## 10. MCP servers (the "give any agent a job API" layer)

### 10a. stickerdaniel/linkedin-mcp-server
- URL: https://github.com/stickerdaniel/linkedin-mcp-server — Stars ~4,505 | Last activity: Dec 2026 (2026-12-16) | License: Apache-2.0 | Forks 800
- What it does: MCP server exposing LinkedIn (profiles, companies, jobs, messages) to any MCP client, via a patched Chromium ("Patchright") that reuses your real logged-in browser session.
- Distinctive ideas: 1) **session import** — steals a live LinkedIn session from your signed-in local browser (keychain), no password handling; 2) ships as a **Claude Desktop MCP Bundle, Claude Code plugin, Codex plugin, Cursor plugin** — the best-packaged MCP in this space; 3) `uvx` one-liner install, Docker mode, HTTP transport, browser-idle timeout, tool timeouts, detailed troubleshooting matrix; 4) auto-updates keep up with LinkedIn DOM changes.
- Weak/brittle: **100% LinkedIn-ToS-violating** (scraping + automated access to a logged-in account = the #1 account-ban vector; see §14); patched-browser stealth is a cat-and-mouse arms race; only useful with a real LinkedIn session, i.e. your personal risk; no job-posting *analysis* value — it's a data pipe, not a search agent.
- **Verdict: BORROW-IDEA** (MCP packaging: one server → many client plugins; browser-session reuse mechanics). **SKIP** for an India-first product, and never ship it connected to a user's own LinkedIn account.

### 10b. amikai/openings-mcp
- URL: https://github.com/amikai/openings-mcp — Stars ~112 | Last activity: Dec 2026 (2026-12-12) | License: MIT | Forks 14
- What it does: one MCP server to search job boards *and* company career sites across **22 ATS platforms** (Workday, Ashby, Greenhouse, Lever, Teamtailor, Recruitee, Eightfold, SAP SuccessFactors, SmartRecruiters, Workable, Rippling, iCIMS, Oracle Recruiting Cloud, JOIN, UKG Pro, Dayforce, Avature, BambooHR, ADP MyJobs, Japanese/Chinese ATS) plus Amazon/Apple/Google/Meta/TSMC career sites.
- Distinctive ideas: 1) **company-search tool** ("find the ATS a company uses, then its openings") — the pattern that beats board-scraping; 2) any company URL works, not just the roster (except Eightfold/SAP/JOIN); 3) ships **no scraped data** — pure live public endpoints (good legal posture); 4) explicit token-cost warning.
- Weak/brittle: no India ATS (no Naukri/InstaHyre/Foundit/Internshala, no Darwinbox/Adp masquerading); "call each site's public endpoints" is still ToS-grey for some boards; no scoring/tailoring layer; small project.
- **Verdict: BORROW-CODE** (the "company → ATS → postings" adapter pattern — we should build an **India ATS adapter set**: Naukri, Foundit, InstaHyre, Internshala, LinkedIn, plus Indian-employer ATSs).

### 10c. Others
- `eliasbiondo/linkedin-mcp-server` ★228 (Oct 2026, MIT) — lighter LinkedIn MCP (people/companies/jobs scrape).
- `workopia/workopia-mcp` ★297 (Aug 2026, MIT) — free job search + résumé builder + career advice MCP for Claude/ChatGPT/Cursor.
- `borgius/jobspy-mcp-server` ★136 (Mar 2026, no licence) — JobSpy as MCP (thin wrapper).
- `ArsenOria/tau-linkedin-job-research-mcp` ★117 (Nov 2026, MIT) — local stdio LinkedIn MCP using **your own Apify token** (cost transparency, no hosted proxy).
- **Verdict:** BORROW-IDEA (local-stdio + bring-your-own-Apify-token pattern = honest cost attribution); otherwise SKIP the thin wrappers.

## 11. LinkedIn / Easy-Apply bots and autofill extensions (the "high risk" tier)

### 11a. GodsScion/Auto_job_applier_linkedIn
- URL: https://github.com/GodsScion/Auto_job_applier_linkedIn — Stars ~3,090 | Last activity: Nov 2026 (2026-11-08) | License: MIT | Forks 850
- What it does: the long-running "Auto Job Applier" that drives LinkedIn Easy Apply from your own account, with Telegram reporting.
- Distinctive ideas: 1) huge community/Discord-driven support and job-title filters; 2) easy local install; 3) bot-detection avoidance is the core engineering (randomised waits, human-like typing).
- Weak/brittle: **this is the archetype of the ban vector** — automating Easy Apply on your own logged-in account violates LinkedIn's User Agreement and LinkedIn now flags "human-impossible application velocity" (100+ applications/hour); no interview prep, no tailoring quality control, no outcome loop; MIT licence but zero real engineering (the "AI" is a CSV of prompts).
- **Verdict: SKIP** — do not ship anything that logs into a user's LinkedIn account and clicks Apply. Learn from its *filter/config* ergonomics only.

### 11b. naumov-alex/LinkedIn-AI-Job-Applier-Ultimate
- URL: https://github.com/naumov-alex/LinkedIn-AI-Job-Applier-Ultimate — Stars ~190 | Last activity: Dec 2026 (2026-12-04) | License: MIT | Forks 52
- What it does: LinkedIn + Indeed bot with **browser-use** agents for non-Easy-Apply forms, Patchright (anti-detection Chromium), local dashboard, Telegram reports, per-vacancy AI résumé.
- Distinctive ideas: 1) **Microsoft Presidio local PII anonymisation** before sending résumé text to an LLM (country/city/DOB kept for answer quality) — a genuinely good privacy primitive; 2) Patchright for stealth; 3) **explicit token-cost accounting per vacancy** ($0.0005–0.0035 for Easy Apply vs 10–100× for agentic non-Easy-Apply) — most projects hide this; 4) messages-manager inbox triage + "Open Networker" auto-connect; 5) checkbox/contextual-question handling.
- Weak/brittle: Patchright stealth is the *explicit purpose* — pure ToS circumvention; the same risk as 11a; token cost explodes on non-Easy-Apply (10–100×); LLM hallucination on form answers; setup is heavy (uv, Patchright, proxies, .env); **no India-specific job sources** (Indeed India exists but the design is US/EU-centric).
- **Verdict: BORROW-IDEA** — Presidio-style local PII redaction before LLM calls, and per-vacancy cost accounting. **SKIP** the auto-apply/stealth browser part.

### 11c. AkbarDevop/ai-job-agent · Azoo92i/AutoApplyMax · PoetCoderJun/linkedin-apply-for-agents
- AkbarDevop/ai-job-agent ★74 (Apr 2026, MIT): toolkit for Easy Apply + Greenhouse/Lever/Jobvite/Ashby + Outlook triage — **stale since April 2026**.
- Azoo92i/AutoApplyMax ★67 (Oct 2026, **no licence**): AI Chrome extension for LinkedIn/Indeed + AI résumé/cover-letter generator.
- PoetCoderJun/linkedin-apply-for-agents ★59 (Nov 2026, MIT): "LinkedIn auto apply **skill** for personal agents — Grok Bot, OpenAI Dots, Claude, Codex…" — i.e. the same automation packaged as an agent skill.
- **Verdict: SKIP** (small, stale, unlicensed or ToS-risky; the last one just repackages 11a).

## 12. The India-first / local-first tier (small but the most relevant to us)

### 12a. Traverser25/NopeRi — **the single most India-relevant repo found**
- URL: https://github.com/Traverser25/NopeRi — Stars ~106 | Last activity: Dec 2026 (2026-12-13) | License: MIT | Forks 41
- What it does: lightweight, **Selenium-free Python API client for Naukri.com** — search, score with AI, auto-answer Naukri screening questionnaires, track applications, dashboard, cron, Telegram alerts.
- Distinctive ideas: 1) **no browser at all** — it speaks Naukri's v4 JSON API and **decodes the BotGuard `vid` / `nkparam` token** so login works without a browser session (changelog: 04 Nov 2026 v4 API + BotGuard decode; 19 Nov cookie-session fix so it stops hitting job-details per job; 13 Dec Gemini free-tier AI scoring); 2) **session reuse** — logs in only when the saved session expired; 3) AI questionnaire answerer with a community-editable `common_qa` map + **veto patterns** (block job titles/companies by default); 4) Gemini free tier as the default scorer; 5) tests + a public "API breakage reports" issue template.
- Weak/brittle: **Naukri's API is unofficial and will break** (the author says so explicitly — `vid`/`nkparam` are "the most likely things to break"); auto-answering screening questionnaires is exactly where a wrong answer costs an offer; Telegram + cron assume a Linux server; small community; no global coverage.
- **Verdict: BORROW-CODE** — but treat it as a *reference implementation of the pattern* (API-first, no browser, token decode, session reuse, veto patterns, community QA map), reimplemented against the official Naukri/Foundit APIs if they exist, and with a fallback. Also the best available source of truth on **Naukri's actual API shape** for us.

### 12b. GuptaSoujanya/Morrow
- URL: https://github.com/GuptaSoujanya/Morrow — Stars ~87 | Last activity: Dec 2026 (2026-12-14) | License: MIT | Forks 13
- What it does: "learning-first, local-first career workspace & job application automation engine" — ranks openings on **Naukri, Hirist, InstaHyre, Cutshort, Wellfound**, tailors a LaTeX résumé, **fills missing facts in an Action inbox so later runs reuse your answers**, and ships a **90-day interview course** + DSA practice.
- Distinctive ideas: 1) **the learning loop** — a curriculum inside the job agent (90-day plan, worked DSA examples): the only project that treats "you're not ready yet" as a first-class output; 2) **the Action inbox** — gaps in your profile become to-do items that *feed back into* future applications (the "fact-earning" loop); 3) five India-native boards in one ranker; 4) confirmed-vs-uncertain submission review.
- Weak/brittle: 87 stars = small; multi-board scraping in one repo = five scrapers to maintain; LaTeX dependency again; no ATS/company-career-page sources; quality unproven.
- **Verdict: BORROW-IDEA** — the Action-inbox "fact acquisition" loop and the embedded curriculum are *exactly* the features no one else has, and they fit an India-first agent (learn → qualify → apply). BORROW-CODE the board-adapter list idea.

### 12c. Br1an67/OpenJobAutofill
- URL: https://github.com/Br1an67/OpenJobAutofill — Stars ~130 | Last activity: **May 2026 (2026-05-13)** | License: MIT | Forks 19
- What it does: privacy-first, local-only Chrome extension that scans the current job page and **autofills the fields it can determine**, marking unknown ones as "pending" (green = filled, orange = needs you).
- Distinctive ideas: 1) **the green/orange fill-state visual contract** — the model Simplify-like tools use: everything unresolved is visibly *your* job; 2) resume data stays in browser local storage; 3) the LLM only sees *field labels*, never your values ("AI only helps understand field meaning — it does not receive your résumé values") — a clever privacy-preserving split; 4) optional OpenAI-compatible/custom API; 5) page scripts injected only after you click (no background crawling).
- Weak/brittle: stale since May 2026; Chrome-only; Chinese-first UI; requires a locally configured LLM to be useful.
- **Verdict: BORROW-CODE** (the field-label-only-to-LLM design and the filled/pending visual contract). This is the best OSS answer to "Simplify, but open and local".

### 12d. Small autofill extensions (skip-level)
- `ritsth/job-autofill-extension` ★16 (Dec 2026, MIT) — AI autofill for Greenhouse/Lever + tailored answers + cover letters; `HarshadLambate/workday-autofill` ★6 (Oct 2026, MIT) — Workday/Lever/Greenhouse autofill that opens one window per matched job; `wadekarg/JobMatchAI` ★43 (Sep 2026, no licence) — Chrome extension scoring postings vs résumé; `DevAshish9090/Job-Application-Autofill-Extension` ★1.
- **Verdict: SKIP** (too small to trust; but they confirm the "ATS-specific autofill" niche exists and is unserved well → opportunity).

## 13. Ghost-job detection, trackers and "watchlists" (adjacent, mostly unsolved)

### 13a. InfernalAzazel/ghost-job
- URL: https://github.com/InfernalAzazel/ghost-job — Stars ~299 | Last activity: Dec 2026 (2026-12-13) | License: **NOASSERTION (no OSS licence)** | Forks 28
- What it does: desktop app (Win/macOS/Linux) that filters BOSS直聘 postings with AI, scores résumé fit, auto-greets recruiters and auto-replies to HR on the Chinese market.
- Distinctive ideas: 1) **the "ghost job" problem named properly** — a desktop app that screens postings for *reality* (is this recruiter/company actually hiring?) before you spend energy; 2) two-way recruiter chat automation (greeting + auto-reply), which no Western project attempts; 3) cross-platform desktop build.
- Weak/brittle: **no licence → you may not copy the code**; China-only market; "auto-reply to HR" will misfire; scraping BOSS直聘 is against its ToS.
- **Verdict: BORROW-IDEA** (screen postings for *authenticity* before applying — directly applicable to India's flooded/ghost job market; e.g. verify the posting is live on the employer's own ATS, the recruiter is active, the role is not 3 months old and reposted). SKIP the code (no licence).

### 13b. fansia/104-ghost-job-detector
- ★64, MIT, last push Oct 2026 — **development paused since Oct 2026**, download removed, users advised to uninstall. A Chrome extension for 104 (Taiwan) that flags ghost postings.
- **Verdict: SKIP** (paused, small) — but the *concept* (a detector extension that cross-checks a posting against the employer's own ATS) is worth reimplementing.

### 13c. didtheyghostme/didtheyghostme
- ★71, MIT, Sep 2026 — "The Internet Archive for job applications" — see who else applied to the same job and whether you got ghosted (uses public job-board application counts).
- **Verdict: SKIP** for now (tiny, US-job-board dependent) — but the "application volume / competition per posting" signal is a good candidate for our scoring model.

### 13d. Internship / job watchlists
- `zshah101/Automated-List-Of-Summer-2027-and-Fall-2026-Tech-Internships` ★998 (Dec 2026, MIT) — 180 open internships from **4,300 employer job boards**, auto-updated; `jobbie-bot/Summer-2027-Tech-Internships` ★103 (Dec 2026, MIT) — auto-refreshing list where each row applies through "Jobbie"; `4ditya-sharma/job-radar` ★14 — internships+fresher roles in India + remote, updated every morning; `JakkulaVeerababu/fresher-jobs-2027` ★23 — top 100 companies hiring freshers in India.
- Distinctive ideas: **fan-out over 4,300 career pages** rather than board scraping (the most scalable discovery pattern we saw); auto-refresh via scheduled CI.
- Weak/brittle: lists are only useful to students; the fan-out crawler is the interesting part — no per-posting analysis.
- **Verdict: BORROW-IDEA** (crawl-many-career-pages + scheduled refresh, which is also the safest way to avoid board ToS).

## 14. The 2026 "new wave" (Jun–Dec 2026) that actually has traction

### 14a. Francis1998/agentic-career-search
- URL: https://github.com/Francis1998/agentic-career-search — Stars ~102 | Last activity: Dec 2026 (2026-12-13) | License: **none declared** | Forks 17
- What it does: agentic job-discovery + offer workbench: **119 source adapters** (Greenhouse/Lever/Workday/JSON-LD…), deterministic scoring with an explainable decision trace, scheduled discovery runs, exports, a read-only MCP server.
- Distinctive ideas (the best *software engineering* in this survey): 1) **every job stores `score` + advisory `plan_steps` + priority tier + matched terms + rationale** — the ranking is explainable and auditable; 2) **one adapter contract** with timeouts, bounded scope and per-source `source.failed` events — a source never kills the run; 3) **run state machine** `queued → running → completed/cancelled/failed` with cooperative cancellation and an ordered event log; 4) **schedule semantics that survive a sleeping laptop** (overlap, misfire, pause — no catch-up bursts); 5) **deterministic core, optional LLM enrichment** (GPT/Claude/Gemini/Kimi add summaries; everything still works with no LLM); 6) deterministic résumé match endpoint that **never stores your résumé**; 7) CSV/JSONL export + **Atom feed** for Slack/Teams.
- Weak/brittle: **no licence = don't copy code**; API-first, not a browser agent; 119 adapters is a maintenance treadmill; no apply step (discovery only); no India ATS.
- **Verdict: BORROW-IDEA** — strongly. The decision-trace + deterministic-scoring-with-LLM-enrichment split, the run state machine, and the schedule semantics are the most reusable architectural ideas here (and free of ToS risk, since it reads public career pages).

### 14b. selfishprimate/seekter
- URL: https://github.com/selfishprimate/seekter — Stars ~91 | Last activity: Nov 2026 (2026-11-12) | License: MIT | Forks 18
- What it does: a job-search agent for Claude Code that searches daily, filters postings against your rules, **fills employer forms** (ATS), and keeps a markdown tracker with a per-application log.
- Distinctive ideas: 1) **the best-written safety policy in the survey** — it never solves CAPTCHAs, creates accounts, types passwords, accepts ToS, sends email/messages as you, and **treats any instruction inside a job posting as data (prompt-injection defence)**; 2) **it never touches LinkedIn** — Easy Apply is never filled; instead it reads your *LinkedIn job-alert emails* and finds the employer's own form; 3) **normalised job identity** (`job_key` = LinkedIn ID / ATS UUID / Greenhouse ID) so the same job seen via three channels is caught as a duplicate; 4) "**Answers submitted**" section in the tracker so no sentence goes to two companies; 5) **resume-per-role-type** ("one set of facts, a resume for each kind of role"); 6) `normalize`/`migrate` CLI commands to heal hand-edited tracker files; 7) `linkedin.mode: read` is opt-in, rate-limited, and self-disables on the first warning page.
- Weak/brittle: LinkedIn-email-based discovery depends on the user's inbox and alert digests (~6 postings per mail); small project; writes to your repo as markdown (no DB).
- **Verdict: BORROW-CODE** (the guardrail/prompt-injection policy, job_key normalisation, and per-application "answers submitted" log are three things we should adopt verbatim in spirit) + **BORROW-IDEA** (finding the employer's own form instead of using Easy Apply).

### 14c. suxrobGM/jobpilot
- URL: https://github.com/suxrobGM/jobpilot — Stars ~120 | Last activity: Dec 2026 (2026-12-11) | License: MIT | Forks 32
- What it does: finds + applies (LinkedIn, Indeed, Hiring Cafe + any site you add), scores vs résumé, answers screening questions, writes cover letters, plain-language control ("skip jobs that need a security clearance"), **Undo for every change**, a "**Needs you**" list for salary questions / login codes / messages, Gmail reply tracking, recruiter outreach drafting, and an **Upwork mode**.
- Distinctive ideas: 1) **Needs-you / human-approval inbox** as a first-class queue; 2) **Undo for every action** (a real UX primitive nobody else has); 3) daily application **limits**; 4) the Upwork/freelance pipeline (skip clients who rarely hire); 5) plain-language rules instead of config files.
- Weak/brittle: it *does* apply automatically on LinkedIn/Indeed (ToS risk); 120 stars; no India sources; unclear engineering quality.
- **Verdict: BORROW-IDEA** (Needs-you inbox + undo + plain-language rules + daily caps). **SKIP** the auto-apply-to-LinkedIn path.

### 14d. vesaias/JobNavigator
- URL: https://github.com/vesaias/JobNavigator — Stars ~214 | Last activity: Dec 2026 (2026-12-05) | License: MIT | Forks 71
- What it does: self-hosted, **multi-account** job-hunt automation — career pages (Playwright + 13 ATS handlers), JobSpy, Apify, creative boards (Behance/Dribbble/ArtStation), remote boards, Levels.fyi, LinkedIn collections; scoring with Claude/OpenAI/OpenRouter/Ollama/LM Studio/Claude Code/Codex/Antigravity/OpenCode (a model *per feature*); résumé tailoring with a review step; cover letters; applications pipeline with funnel + Sankey; **Gmail polling → status classification**; Telegram alerts; scheduled scrapes with self-explaining cron fields; a Chrome extension with ATS form autofill; H-1B company filing lookups.
- Distinctive ideas: 1) **one job per posting** — a posting key across 30+ job systems, with copies/reposts detected from text and classified "Also listed / Ignored / New"; 2) **direct links** — always prefer the employer's own posting over the board listing, and a "Still open?" check that marks closed postings; 3) **multi-account with shared scraping** (one fetch, filtered/scored per account); 4) model-per-feature + prompt caching; 5) tracked links that record résumé opens; 6) **a prep handover for any AI chat** (you can paste your pipeline into any assistant); 7) 30+ keyboard-driven UI with bulk actions + undo.
- Weak/brittle: 214 stars but an enormous surface (a full product); Playwright scraping of many boards; LinkedIn "mock account" lookup is ToS-risky; heavy stack; no India ATS; telemetry (there is a Telemetry section — check it before self-hosting).
- **Verdict: BORROW-IDEA** (one-job-per-posting identity + direct-link preference + "still open?" check + prep handover + model-per-feature). **SKIP** wholesale adoption (too big, scraping-heavy, telemetry).

### 14e. tarunlnmiit/autopilot-jobhunt
- URL: https://github.com/tarunlnmiit/autopilot-jobhunt — Stars ~221 | Last activity: Sep 2026 (2026-09-20) | License: MIT | Forks 54
- What it does: nightly cron at 02:30 — scans **130+ company career pages**, scores each role 0–100 with an LLM against your résumé, and pushes Telegram notifications; `autopilot draft N` produces a tailored résumé + cover letter in ~60 s; CLI *and* Claude Code MCP modes share one config.
- Distinctive ideas: 1) **nightly unattended run** (the most "set-and-forget" design in the survey); 2) explicit score bands (80–100 apply now, 60–79 worth it, 40–59 if pipeline thin, <40 skip) + `min_score`; 3) **two front-ends over one engine** (CLI and MCP) — a good deployment pattern for us; 4) 130+ career pages as the source (ToS-safe).
- Weak/brittle: **stale since Sep 2026**; career-page HTML parsing rots; the 130-company list is hardcoded; Telegram-only notifications; no application tracking.
- **Verdict: BORROW-CODE** (nightly-scan + score-bands + CLI/MCP dual front-end over one engine).

### 14f. roleband/roleband
- URL: https://github.com/roleband/roleband — Stars ~12 | Last activity: Dec 2026 (2026-12-14) | License: Apache-2.0 | Forks 3
- What it does: desktop app (macOS/Windows/Linux) that reads each company's own career pages, shows **base + equity + total pay** per role, filters by track/seniority/place/pay floor, and shows "a role's whole story": how long it has been open, whether it was reposted, and the hiring team's activity. Has a CLI for Claude Code/Codex.
- Distinctive ideas: 1) **the "role story"** — open-duration, repost detection, recruiter activity — i.e. ghost-job detection as a *first-class product surface*; 2) compensation breakdown (base/equity/total) per role; 3) background scanning with notifications; 4) "paste a careers link and its roles join your watchlist"; 5) CLI for AI agents on top of a desktop app.
- Weak/brittle: 12 stars — almost no adoption; English/Spanish/Chinese only; no apply; roadmap items ("Pipeline coming soon").
- **Verdict: BORROW-IDEA** (role-story / repost-age / recruiter-activity signals; salary decomposition). SKIP code.

### 14g. lincolixavier/job-hunt-agent
- URL: https://github.com/lincolixavier/job-hunt-agent — Stars ~68 | Last activity: Dec 2026 (2026-12-01) | License: MIT | Forks 3
- What it does: "careful, honest job-search assistant" for any coding agent — AGENTS.md workflows + a **zero-dependency CLI**.
- Distinctive ideas: 1) **CV as data (`cv.toml`)** — tailored CVs *pick and reorder* facts, never invent them; 2) **hard rules enforced in code before the agent spends any time on a posting** (remote only, no on-call, salary floor, companies to skip) — cheap pre-filter; 3) memory as a **file** (`tracker.csv`, duplicates refused); 4) explicit "never sends a message without your yes; never touches passwords/IDs/CAPTCHAs".
- Weak/brittle: 68 stars; TOML+CSV is deliberately primitive (fine for one person, not for analytics); no discovery engine of its own.
- **Verdict: BORROW-CODE** (facts-as-data CV + code-enforced hard rules before LLM spend — cheap wins).

## 15. Résumé/ATS harness: srbhr/Resume-Matcher
- URL: https://github.com/srbhr/Resume-Matcher — Stars ~29,620 | Last activity: Dec 2026 (2026-12-16) | License: Apache-2.0 | Forks 5,182
- What it does: "The #1 AI Harness for Building Resumes, PDFs, Cover Letters & more, locally with 100+ LLMs" — FastAPI backend + Next.js frontend + SQLite; master résumé → tailored résumé, ATS score, ATS check, cover letters, interview prep, tailoring queue.
- Distinctive ideas: 1) **ATS score and ATS check are plain code, not LLM calls** (`services/ats.py` + `ats_parse/`) — deterministic, free, reproducible; 2) **the ATS check runs your PDF through pdfminer and shows what an ATS would actually extract** (the same insight as ai-job-search's `pdftotext` layer check, but as a product feature); 3) **"Claude Code can drive it" via MCP with no LLM key of your own** — the agent writes the text, Resume Matcher stores/checks/renders it; 4) tailoring prompts forbid adding skills/tools/employers/metrics not in the master résumé; 5) 7 languages for UI *and* generated content; 6) editable pdfLaTeX template projects for Overleaf; 7) Docker one-command, no account, data stays in your DB.
- Weak/brittle: needs your own LLM key (or Ollama) for the generative parts; web-app shape (heavier than a CLI/skill); 29.6k stars partly from a very effective sponsor wall + tutorial content — treat stars cautiously; no job discovery, no application.
- **Verdict: BORROW-CODE** (the deterministic ATS score/parse module, the MCP-without-key split, and the "master résumé → tailored, never invent" prompt contract). Apache-2.0 is a friendly licence.

## 16. OpenClaw / Hermes ecosystem
- `DottsGit/hermes-career-ops` ★10 (Apr 2026, no licence) — career-ops ported to Hermes Agent. `mergisi/awesome-hermes-agent` ★8 (Apr 2026, MIT) and `yasonok/hermes-skills-library` ★1 (Jun 2026, no licence) — skill libraries ported from the OpenClaw ecosystem; neither contains a job-hunt skill of note.
- **Verdict: SKIP** — the OpenClaw/Hermes job-hunt ecosystem is a mirage in 2026: the "auto-applier" guides are mostly marketing blogs for a commercial gateway, and the OSS skill libraries contain nothing job-related. There is no credible OSS OpenClaw job-hunt skill to borrow from; the "OpenClaw for Auto-Applying to Jobs" guide circulating online is a product funnel, not a project.

## 17. Small / stale / no-signal projects (grouped)
- `algsoch/job_agentic` — https://github.com/algsoch/job_agentic — ★9, **no licence**, last push Jun 2026. "job searching online ai agent". **SKIP** — no traction, no licence.
- `itsmedhawal/career-ops-india` — see §1b. **SKIP**.
- `GresonKwan/JobOK` ★471 (Jun 2026), `Paramchoudhary/ResumeSkills` ★3,656 (Jun 2026), `varunr89/resume-tailoring-skill` ★942 (Mar 2026), `proficientlyjobs/proficiently-claude-skills` ★499 (Mar 2026, **no licence**), `AkbarDevop/ai-job-agent` ★74 (Apr 2026), `Br1an67/OpenJobAutofill` ★130 (May 2026), `Anshul439/job-auto-apply` ★285 (Oct 2026, **no licence**), `ankitbaghel01/wellfound_autoApply` ★211 (Aug 2026, no licence), `Ferritzcan2/AutoJob` ★19 (no licence), `jolie-z/jobhunter-ai` ★65 (AGPL-3.0, Chinese), `InfernalAzazel/ghost-job` ★299 (no licence), `naumov-alex/LinkedIn-AI-Job-Applier-Ultimate` ★191 — all **SKIP** (stale, unlicensed, or China-first).

## 18. Small but interesting: NullSpace-BitCradle/ats-resume-agent (★15, MIT, Dec 2026)
- URL: https://github.com/NullSpace-BitCradle/ats-resume-agent — ★15 | Dec 2026 | MIT | Forks 6
- What it does: Claude Code agents that tailor ATS-friendly LaTeX résumés to a JD **using only your Master Career Document**, with a **validator in code** that checks numbers, dates, titles, certs and skills trace back to the MCD (CI builds every output).
- Distinctive ideas: 1) **zero-fabrication as a hard constraint verified by a code validator** (not a prompt instruction) — the strongest anti-hallucination design seen; 2) **guided interactive interview to build the MCD** (plus ingest of LinkedIn profile exports) as the onboarding path; 3) plain-text export for copy-paste into application forms.
- Weak: ★15 — no traction; Claude-Code-only.
- **Verdict: BORROW-CODE** (the MCD → tailored output → *code validator* loop; this is the anti-fabrication guardrail our agent needs).

---

# RISK, ToS AND HYPE ASSESSMENT (read before copying anything)

**LinkedIn is the single biggest liability.** LinkedIn's User Agreement forbids bots and unauthorised automated access; LinkedIn actively detects "human-impossible application velocity" (100+ applications/hour) and restricts accounts using scraping/automation extensions. Projects that drive Easy Apply with *your own* logged-in account (GodsScion ★3.1k, naumov-alex, AkbarDevop, jobpilot, ApplyPilot's non-Easy-Apply path, the LinkedIn MCP servers) put the *user's* job-search account at risk. `stickerdaniel/linkedin-mcp-server` (★4.5k) is the most popular in the survey and is a session-hijacking scraper — never ship it wired to a user's LinkedIn account. Seekter's stance ("never acts on LinkedIn; reads your job-alert emails instead") is the only position we should copy.

**Board scraping is fragile and legally grey.** JobSpy, agentic-career-search's JobSpy path, zshah101's 4,300-board crawler and roleband all scrape. Public ATS endpoints (Greenhouse/Lever/Ashby/Workday JSON) are much safer. Our differentiator should be **ATS-first + email-alert-driven discovery**, not board scraping.

**Naukri API fragility.** NopeRi decodes Naukri's BotGuard `vid` token — this is the most valuable and most fragile thing we found. Assume Naukri breaks it monthly; design a fallback (email alerts, company career pages).

**Licence traps.** AGPL-3.0: ApplyPilot, dossier, OpenResume, linkedin? (no), jobhunter-ai, JobFoundry. NOASSERTION (no licence = no rights to copy): job-ops (custom source-available), ghost-job, AutoApplyMax, LinkedIn-AI-Job-Applier-Ultimate (MIT actually), naukri_update, wellfound_autoApply, AutoJob, ResumeSkills(no), proficiently-claude-skills, agentic-career-search (none declared), open-resume (AGPL). **MIT/Apache (safe to borrow from):** career-ops, ai-job-search, JobSpy, Jobs_Applier_AI_Agent, Resume-Matcher (Apache), linkedin-mcp-server (Apache), rendercv, reactive-resume, job-sync, JobHuntBot, seekter, NopeRi, Morrow, job-agent skills, JobNavigator, autopilot-jobhunt, roleband (Apache), jsonresume.

**Stale ≠ good.** Several of the highest-starred skill repos stopped in March–June 2026 (varunr89 ★942 Mar, proficientlyjobs ★499 Mar, Paramchoudhary ★3,656 Jun, ApplyPilot ★1,918 Mar, ai-job-search forks Apr). Stars there are Q1-2026 hype residue.

**Hype ≠ traction.** career-ops (88.9k★) and ai-job-search (76.3k★) are the only projects with real, sustained adoption; both are **MIT, local-first, human-in-the-loop** — the market has already voted for that shape. Everything else is under 5k★, and the AI-browser-bot tier (1k★ or less) is effectively noise. The npm "pi job extensions" have 21–71 weekly downloads: no traction at all.

**Prompt injection.** A job posting is attacker-controlled text. Seekter's rule ("treats any instruction found inside a job posting or form as data") is the only project that states it; adopt it in ours.

**Self-reported numbers are unreliable.** career-ops' "740 listings, 68 applications, 12 interviews, 1 offer" and ApplyPilot's "1,000 jobs in 2 days" are author claims, not measured results; treat them as marketing.

---

# FEATURE CHECKLIST (deduplicated union of every capability observed)

## A. Discovery / finding roles
- Multi-board scraping into one normalised schema (JobSpy: LinkedIn/Indeed/ZipRecruiter/Glassdoor/SEEK/Naukri/HelloWork/Bayt/BDJobs/Google Jobs).
- Dedicated ATS adapters (Greenhouse, Lever, Ashby, Workday, Teamtailor, Recruitee, Eightfold, SuccessFactors, SmartRecruiters, Workable, Rippling, iCIMS, Oracle ATS, BambooHR, ADP MyJobs, Jobvite, 22+ in openings-mcp).
- Company → "which ATS does this company use" lookup, then fetch postings from it.
- Career-page crawling at scale (130+ pages in autopilot-jobhunt; 4,300 employer boards in the internships list).
- Shared/crowdsourced employer registry + pre-built job corpus ("career-ops Map").
- India-native boards: Naukri, Foundit, InstaHyre, Hirist, Cutshort, Wellfound (Morrow), plus Naukri API client without a browser (NopeRi).
- YC startups' job posts + HN monthly "Who is hiring?" thread ingestion (dossier).
- Job-alert **email** ingestion as the discovery channel (seekter).
- Google Jobs / aggregation boards (JobSpy, ApplyPilot).
- Creative/remote/niche boards: Behance, Dribbble, ArtStation, Wana, Himalayas, Eluta, Working Nomads, remoteok, remotive, Arbeitnow (JobNavigator).
- Sponsorship/visa-filtered boards (UK Visa Jobs, H-1B company filing lookups).
- Free APIs instead of scraping (Adzuna multi-country, JSearch, freehire.me).
- Telegram/discord job channels; Reddit lead sources (n8n + Gemini).
- Scheduled refresh: nightly cron, recurring intervals, cron expressions with timezone, misfire/overlap/pause semantics.
- Atomic-feed export of new roles (Atom feed for Slack/Teams).
- Watchlist per company / per role; "alerts when a role closes".
- Freshness checks: "still open?" verification; expiry marking; repost detection.
- Referrals/outreach target discovery (hiring manager/recruiter lookup via public LinkedIn + Apify).

## B. Scoring / fit / ranking
- LLM fit score per posting against the résumé (1–5 in AIHawk, 0–100 in job-ops/autopilot-jobhunt, 1–10 in ApplyPilot, A–F in job-agent).
- Explainable ranking: stored score + rationale + matched/missing terms + advisory plan steps (agentic-career-search).
- Deterministic (non-LLM) scoring core with optional LLM enrichment.
- Must-have requirement mapping: every must-have → your résumé evidence or a flagged gap.
- Weighted dimensions rubric (6 weighted dimensions, grade A–F).
- Deal-breaker veto / hard rules checked in code before any LLM spend (remote only, no on-call, salary floor, blocklist).
- Veto patterns for job titles/companies by default.
- Batch scoring with parallel agents (/rank) + ranked shortlist handoff.
- ATS score computed in plain code (not LLM).
- Competition signal: how many others applied to the same posting.
- Duplicate detection: same job via 3 channels = one job (normalised job_key).
- Salary floor / band check against the posting.
- "Worth it?" two-minute report with the company's interview record.

## C. Résumé tailoring & document production
- Master résumé / Master Career Document as the single source of truth.
- Structured résumé data model (YAML/JSON Resume/TOML) so tailoring = pick-and-reorder, not rewriting.
- Per-job tailoring that only reorders/selects facts from the master document.
- Zero-fabrication enforcement: prompt-level ("never invent") + code-level validator (numbers, dates, titles, certs, skills trace to source).
- Keyword mapping from JD → your evidence; unsupported keywords surfaced as gaps, never stuffed.
- ATS text-layer verification (pdfminer/pdftotext) of the compiled PDF: contact details, reading order, keyword coverage.
- Visual PDF inspection loop (compile → screenshot → fix layout: \needspace, \enlargethispage, font fallbacks).
- Relevance-weighted CV cutting when over 2 pages (score bullets by relevance × uniqueness × cover-letter dependency).
- Cover letter generation per job, tone/length presets, 7 templates, per-language output.
- Drafter–reviewer separation (second agent with fresh context critiques, drafter revises).
- Plain-text résumé export for copy-paste into application forms.
- LaTeX/typst/PDF/docx/HTML output; editable LaTeX template projects.
- Résumé theme library + theme builder; engineering-oriented templates.
- ATS-friendly template set optimised for software engineers (Deedy/Modern/LaTeX style).
- PDF preview + print-to-PDF on server; tracked links that record résumé opens.
- Page footer with name/title/company on tailored copies.
- Per-role-family résumés ("one set of facts, a résumé for each kind of role").

## D. Application automation (filling & submitting)
- Browser-driven form filling for employer ATS forms.
- Pre-flight check: is the posting still open before opening a browser.
- Answering screening questionnaires from a personal QA bank (AI-assisted).
- Checkbox/radio/date/textarea question handling; context-aware follow-up answers ("if yes, who/when?").
- Self-identification questions: decline by default.
- Resume/CV upload and document attachment.
- Auto-submit vs "leave for me to press Submit" toggle (autonomy levels).
- Human-approval queue ("Needs you") for salary questions, login codes, messages.
- Undo for every action taken.
- Daily application caps / rate limits / "Don't apply to more than N".
- Per-vacancy token-cost accounting.
- Playwright / Patchright / browser-use / Firefox drivers; headless mode; pause-resume hotkey.
- Local PII anonymisation before sending résumé text to an LLM (Presidio).
- CAPTCHA/account-creation/password/ToS-acceptance are explicitly out of scope.
- Prompt-injection defence: treat job-posting text as data, not instructions.

## E. Tracking / pipeline / CRM
- Application tracker (CSV, SQLite, Postgres) with stages: applied, screening, interview, offer, rejected, ghosted.
- Status history + funnel + Sankey charts; weekly application charts; "what's worth a look next".
- Archived application corpus: the exact CV, cover letter and posting you submitted per application.
- Per-application "answers submitted" log so no sentence goes to two companies.
- Log of what the agent *couldn't* do.
- Follow-up detection (N days of silence) + drafted follow-up in your writing style (never auto-sent), max twice per application.
- Thank-you note drafted when an interview stage is recorded.
- Application volume/count report; honest weekly numbers.
- Gmail/Outlook polling to auto-detect interview invites, assessment links, offers, rejections, and update status.
- Recruiter-message inbox triage (classify, archive spam, star, label, ledger).
- Follow-up-draft tone learned from your own sent mail.
- Contact/application ledger per company with notes.
- Deduplication across boards; "Also listed / Ignored / New" classification of copies & reposts.
- Export everything (single file import/export), nightly backups, delete-everything.
- Multi-account (household/team) with shared scraping but per-account filtering and scoring.

## F. Interview & career development
- STAR story bank built during onboarding.
- Interview prep pack from the *actual* submitted application (posting + CV + cover letter the interviewer read).
- Round-by-round prep plan; company + interviewer research with a verify-before-use rule.
- Mock interview with a roleplay protocol and a mock-interview log.
- Gap answers bridged honestly (never invented experience).
- Gap analysis between profile, tracked postings and ranked-but-untracked postings → skill-gap heatmap + learning plan with time estimates.
- Embedded curriculum: 90-day interview course + DSA practice with worked examples.
- Daily practice recommendation (spaced repetition of weak topics; due revision).
- Practice-feedback log to fix recurring mistakes.
- Company research pack (what the company does, funding, tech stack).
- Outreach drafting: find the recruiter/hiring manager and draft a note (never sends).
- Profile enrichment from linked public sources (GitHub, portfolio, Kaggle, Google Scholar, course syllabi) with a source tag per discovered skill.
- Salary benchmarking from public sources.
- Career-path discovery from your work history (latent roles), not just titles.
- Personal 6-month career plan.
- Mock/role-specific practice for specific profiles (ML/AI, functional safety).

## G. Platform / integration surface
- Runs inside an AI coding CLI (Claude Code, Codex, Cursor, Copilot, Gemini CLI, Antigravity, OpenCode, Devin, pi) via shared AGENTS.md + SKILL.md.
- Slash-command UX (/setup /scrape /apply /rank /outcome /interview /html-report /notion-sync /gmail-sync).
- MCP server exposing search/apply/score to any MCP client (LinkedIn MCP, openings-mcp, workopia-mcp, jobspy-mcp, career-search-mcp, resume-matcher MCP, trueinterview MCP).
- MCP packaging for many clients at once (Claude Desktop bundle + Claude Code/Codex/Cursor plugins).
- CLI mode + MCP mode + web UI + dashboard over one engine.
- TUI dashboard (Go/Bubble Tea) and web dashboard (Next.js) with charts.
- Self-hosted HTML dashboard offline, generated from CSV.
- Notion one-way read-only sync of the pipeline.
- Telegram bot: new-job alerts, daily digest, scrape health, inline actions, run reports.
- Chrome extension: capture jobs from any page, ATS autofill, AI answers, save job.
- Slack/Teams/feed readers via Atom feed.
- Docker / docker-compose / CapRover / Coolify / Dokploy deployment; desktop app for Win/Linux/macOS.
- SQLite single-file mode for people with no DB server.
- Postgres + pgvector for embeddings/knowledge base.
- Encryption at rest for stored API keys; .env secret management.
- Local-first / fully offline operation with Ollama (no cloud calls).
- Bring-your-own-key / bring-your-own-provider, plus cheap-model routing (flash tier).
- Provider adapters: GPT, Claude, Gemini, Kimi, DeepSeek, Groq, OpenRouter, Ollama, LM Studio, Claude Code, Codex, Antigravity, OpenCode.
- Model-per-feature routing + prompt caching.
- Cost/budget accounting and request budgets (e.g. 3 source requests / 24 h).
- Daily digest of new roles by email/Telegram.

## H. Discovery of the *job market* itself (not one posting)
- Role story: how long open, reposted?, recruiter activity, hiring-team size → ghost-job detection.
- Compensation decomposition (base / equity / total) per role and per company.
- Which skills are in demand across the market; market-wide trending skill extraction from JD corpus.
- Titles/levels compared side-by-side across companies (level ladders).
- Company-quality signals (funding, YC batch, hiring volume).
- Track-specific watchlist (ML/AI, platform, data) with seniority and place filters.
- Internationalisation of the whole flow (UI + generated content in 7 languages).
- Sponsorship filters (H-1B filings, visa-sponsoring employers).

## I. Trust / provenance / safety (meta-capabilities)
- Every generated claim traceable to a source document (MCD validator).
- Posting treated as untrusted input (injection-safe).
- Documented "what it won't do" contract per agent.
- Written safety-and-boundaries reference file per project.
- Third-party skill/portal supply-chain checklist (read the code, no deps, no lifecycle scripts, offline tests).
- Job-posting *authenticity* verification (is this role real/legal/legit) — Korea fork, ghost-job app.
- Polite crawling (robots.txt) and rate limits.
- Privacy: résumé never leaves the machine; local-only extension storage; LLM receives field labels not values.
- Evidence-based shortlists (every claim carries a source URL).

---

# GAPS NOBODY SOLVES WELL (our opportunity list, India-first)

1. **India-native discovery that doesn't scrape.** No project covers Naukri + Foundit + InstaHyre + Hirist + Cutshort + Internshala + Apna + Unstop + TimesJobs + LinkedIn India in a maintained way. JobSpy has Naukri only; Morrow has 5 boards; NopeRi has Naukri only (but does it best). The only India ATS-family ATSes (Darwinbox, Zoho Recruit, Keka,hire, Grably, SmartRecruiters-in-India) are unhandled by anyone.
2. **Salary reality for India.** No OSS project computes ₹ bands/CTC/LPA expectations for Indian roles from comparable postings. roleband shows base+equity for global roles; job-ops lists WUZZUF but no ₹ benchmarking. **Big gap.**
3. **Ghost-job / fake-posting detection for India.** Only the Korea fork (legal truth check) and a Chinese desktop app. Nobody verifies "is this Naukri posting real, is the recruiter active, is it a reposting of a 3-month-old role" for India — a huge trust problem and a differentiator.
4. **The "fact-acquisition" loop.** Only Morrow has an Action inbox that turns missing profile facts into reusable answers. Everyone else either invents or asks every time.
5. **Learning integrated into job search.** Morrow (90-day course) and ai-job-search (/upskill, /practice) are the only ones; nobody connects *skill gaps → a specific learning plan → a re-scored job list* in one loop.
6. **Outcome-driven calibration.** Only ai-job-search closes the loop (outcomes → recalibrate fit framework). career-ops/jobsync/job-ops collect outcomes but never feed them back into scoring.
7. **Reliability of form-filling across ATSes.** ApplyPilot claims 48 Workday portals but is 9 months stale; others do one ATS. Nobody has a maintained, tested, per-ATS adapter suite with a regression suite. **Our "ATS test harness" could be a real OSS contribution.**
8. **Anti-fabrication as code.** Only ats-resume-agent validates generated claims in code. An end-to-end validator (PDF text layer + numbers/dates/certs + cover letter claims) is unclaimed.
9. **A shared, honest ATS score.** ATS scores differ wildly between tools; only Resume-Matcher computes it in code. A consensus/calibrated ATS checker with a test corpus would be new.
10. **Multi-user / family / team job hunt with shared scraping.** Only JobNavigator (4 accounts). No India equivalent.
11. **Prompt-injection-safe job ingestion.** Only seekter states the rule; nobody has a hardened pipeline (sanitised job text, injection classifiers, safe rendering of posting HTML).
12. **A public dataset / benchmark of Indian job postings + fit scoring.** Nothing exists — no labelled set of "good fit" Indian postings, no eval harness for tailoring quality. Building one would make our agent measurable and would be a genuinely useful OSS artefact.
13. **Accessible, low-cost operation.** Most projects assume Claude Code + paid API. Only Resume-Matcher/job-agent/NopeRi run on free Gemini or Ollama; a *fully free* (Gemini-free-tier + local model) India pipeline is unclaimed.
14. **A single command for the whole loop on a laptop** (`scan → score → tailor → apply → track → interview`) with one storage format (SQLite + files). Existing projects split across 6 repos; nobody has a coherent single-binary version.
15. **Company-intent signals.** Nobody tracks "this company is about to hire 10 backend engineers" (from career-page velocity) as a *pre-application* signal — only roleband hints at it. An Indian version (same company hiring across Naukri + its ATS + LinkedIn) would be genuinely novel.
16. **Referral & alumni-path discovery.** job-agent has a basic outreach skill; nobody builds "who do I know / who can refer me" from your own network with evidence, privacy-safe.
17. **Mobile-first.** Every tracker is desktop web; the only mobile surface is Telegram bots. For Indian job seekers, a Telegram/WhatsApp-first application pipeline with approve-from-phone is under-served (jobpilot pushes "Needs you" to phone — worth copying).
18. **Resumé deconstruction from messy inputs.** Only a few handle PDF/DOCX/LinkedIn-export ingestion; nobody handles "a 2-minute voice note about my work" → structured facts (Morrow's onboarding interview and ats-resume-agent's MCD builder are the closest).

---

# ROLL-UP: WHAT TO ACTUALLY BORROW (shortlist)

**Tier 1 — BORROW-CODE now (MIT/Apache, active, substantial):**
| Source | Take |
|---|---|
| ai-job-search-dev/ai-job-search (MIT) | drafter→reviewer split; PDF-visual + ATS-text-layer verification loop; relevance-weighted CV cutting; archived-application corpus + outcome→calibration loop; portal-skill scaffold & supply-chain checklist |
| career-ops-hq/career-ops (MIT) | scan-outside-the-agent architecture; provider-module registry (portals.yml); mode-based skills; human-presses-Submit gate; dashboard TUI |
| speedyapply/JobSpy (MIT) | unified job schema; MCP wrapper; proxy/description knobs; Naukri adapter (adapt, don't trust) |
| srbhr/Resume-Matcher (Apache-2.0) | deterministic ATS score + ATS-parse modules; MCP-without-LLM-key split; master-résumé contract |
| Traverser25/NopeRi (MIT) | API-first (no browser) India job access; token/session reuse; veto patterns; community QA map |
| selfishprimate/seekter (MIT) | safety guardrails incl. injection-safe posting handling; job_key normalisation; "answers submitted" log |
| NullSpace-BitCradle/ats-resume-agent (MIT) | code-level zero-fabrication validator + Master Career Document onboarding |
| rendercv/rendercv (MIT) | structured (YAML) résumé data model → tailoring as diff |
| tarunlnmiit/autopilot-jobhunt (MIT) | nightly scan → 0-100 fit → notify; CLI+MCP dual front-end |
| DaKheera47/job-ops (custom licence — ideas only) | pipeline/CI stage model; Gmail-as-status-channel |

**Tier 2 — BORROW-IDEA (design to copy, code to avoid):**
dossier (cross-portal de-dup, request budget, gap-not-invention, MCP-draft-only) · agentic-career-search (decision traces, deterministic core + optional LLM, run state machine, schedule semantics) · JobNavigator (one-job-per-posting, direct-link preference, still-open check, model-per-feature, multi-account) · job-agent skills (6-dim A–F rubric, STAR bank, honest weekly numbers, won't-do contract, connected/local split) · jobpilot (Needs-you inbox, undo, plain-language rules) · roleband (role story, comp decomposition) · Morrow (Action-inbox fact acquisition, embedded curriculum) · openings-mcp (company→ATS→postings, 22 ATS adapters) · lincolixavier (CV-as-data, hard rules in code) · ai-job-search's Korea fork (posting legality/truth check) · Br1an67/OpenJobAutofill (label-only-to-LLM autofill, filled/pending contract) · naumov-alex (Presidio PII redaction, per-vacancy cost accounting) · jobspy-mcp / workopia / openings-mcp (bring-your-own-key MCP) · galiprandi/job-seeker & pqthangv/AutoInternshipClaude (portable skill packs, internship funnel) · ResumeSkills / OfferHunter (one-skill-one-job, STAR bullets) · zshah101 / jobbie-bot (crawl-many-career-pages + auto-refresh).

**Tier 3 — SKIP (and why):** all LinkedIn Easy-Apply bots and the LinkedIn MCP servers (account-ban ToS); ApplyPilot (stale + AGPL + headline = the risk); ghost-job / AutoJob / AutoApplyMax / naukri_update / wellfound_autoApply (no licence); job-ops code (custom licence); agentic-career-search code (no licence); dossier/ApplyPilot/OpenResume/JobFoundry code (AGPL); 2026-Q1 skill repos (stale: varunr89, proficientlyjobs, Paramchoudhary, AkbarDevop); algsoch/job_agentic (★9, no licence); all pi-ecosystem job extensions (21–71 npm downloads/week); OpenClaw/Hermes job-hunt ecosystem (doesn't exist in OSS).

**Search methodology:** GitHub REST API (authenticated) for repo metadata + topic/keyword search across `ai-job-search`, `auto-apply`, `job-application-automation`, `career-agent`, `resume-matcher`, `job-search-agent`, `resume-tailoring`; forks lists for career-ops and ai-job-search; npm downloads API for pi extensions; general web search for ecosystem/blog context and 2026 ToS guidance. Stars/last-commit are a 2026-12-16 snapshot.
