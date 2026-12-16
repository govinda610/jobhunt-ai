start
# Career Agent (India-first) — OSS & Practices Survey: ADJACENT surfaces beyond job discovery
Research date: 2026-12-16. Sources: web search (SearXNG/Tavily), GitHub API (live star/license/pushed_at), Reddit (Arctic Shift / agent Chrome), HN.
All star counts & dates below are live from api.github.com on 2026-12-16. Marketing claims flagged as such.

## 1. Freelancing: finding gigs, proposals, client management

### Platforms (market landscape, not OSS)
- Upwork / Freelancer.com / Contra / Fiverr / Malt / Toptal / Braintrust / Arc / PeoplePerHour / Lemon.io.
- Fee comparison (Nov 2026): https://clientpilot.dev/blog/freelance-platform-fees-compared — Upwork 10% service fee + Connects; Contra 0% commission but payment fees; Malt ~5–10%; Fiverr 20% seller fee; Braintrust/Arc/Lemon.io higher but enterprise-grade. VERIFY.
- AI-training / "expert gig" platforms (pay claims are marketing, wildly divergent):
  - Mercor: homepage "avg $85–$103/hr"; Outlier: "$7.50–$150/hr" per listings; Alignerr: "$10–$140/hr", ~548 listings (aigigjobs Sep 2026); DataAnnotation $25–$50/hr.
  - Skeptic: many lists are affiliate content farms (freelanceatlas, herohunt, spirelight, remowork, aigigjobs). Reddit/first-hand reports say real rates for screening/queue time are much lower; "advertised average" is the ceiling not the median.
  - Worth noting as an agent niche: these platforms need screening quizzes, portfolio proof, and long-form written answers — the same "AI-assisted but human-verified" pipeline as job applications.

### OSS projects (live GitHub metadata)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| abullaisi/upwork-skills | 134 | MIT | 2026-12-15 | Community "agent skills" for Upwork freelancers (proposal writing etc.) from a Top Rated Plus playbook |
| zcrossoverz/upwork-mcp | 14 | none | 2026-03-21 | MCP server for Upwork: search jobs, analyze opportunities, submit proposals, manage client comms |
| rachiittt/ProposalPilot | 0 | MIT | 2026-10-18 | Proposal generator |
| jhashivam0022/freelanceflow-ai | 0 | — | 2026 | Brief → structured proposal, open-weight local models |
| dungnotnull/solopreneur-ops-agent | 4 | none | 2026-06-11 | "AI back office": drafts client emails, proposals, invoices |
| CodingSamrat/crivio | 0 | none | 2025-06 | Lightweight CRM + invoice manager for freelancers |
| redmonkin/core-client-hub | 0 | AGPL-3.0 | 2026-12-01 | Client mgmt: proposals, contracts, invoices, client portal (Supabase) |
| lukasglarborg/freelancer-kit | 0 | none | 2026-04-20 | 16 "skills": invoicing, proposals, contracts, finances |
| Muaddd1/FreelancerOS | 1 | — | 2026-11-05 | Clients, projects, invoices, proposals, contracts, time tracking, analytics |
| jeanmako/figtree2 / ganesh358/... (Bonsai-style) | 0 | — | 2026 | proposals+contracts+invoices SaaS clones |
| sherry141/AI-Upwork-Proposal-Agent (LangGraph) | 2 | MIT | 2025-08 | multi-agent proposal generator |
| Hurlas13/upwork-autopilot-ai-agent | 0 | MIT | 2025-12 | Autonomous Upwork freelancer + account manager (heavily hyped, 0 traction) |

Reality check: the OSS "freelance proposal agent" field is **almost entirely 0–5 star weekend projects**; the only traction is in the *skill-pack* format (upwork-skills, 134★, MIT, actively pushed) rather than apps. That format is worth copying: skill packs are markdown instructions + templates, cheap to maintain, and match how agents actually consume playbooks.

### Distinctive ideas worth borrowing
- "Proposal kit" as a versioned, git-tracked artifact: client briefs + your proof points + your tone → generated proposal + a human-edit checklist. Skill-pack shape (upwork-skills) beats an app.
- Reuse the *same* proof-point store for proposals, resumes, cover letters, and outreach (one "evidence base" per candidate/ freelancer) — this is the single highest-leverage internal data structure.
- Client-comm automation (invoices/contracts/status) is a separate, safer, higher-margin product than proposal writing: it touches money and no ToS.

### Risks
- **Upwork ToS explicitly forbids**: "use a robot, spider, scraper, or similar mechanisms on our site without written permission"; copying/dispersing content found on Upwork; combining the API with UI automation/scraping to exceed scope; rotating IPs/headers to evade limits; fan-out across multiple accounts/credentials to exceed outbound ceilings; auto-submitting proposals without human review; bulk profile/feed scraping; mass messages without oversight. Upwork now has official API + MCP with per-day/per-user/per-recipient ceilings and requires human review for consequential actions. (source: upwork.com/legal-and-policy/terms-of-service, read 2026-12-16)
- Practical rule: **draft locally, submit manually**. Drafting with an LLM is not a ToS problem; auto-clicking "Submit" is (auto-bid bots are the #1 ban signal per multiple 2026 vendor audits).
- Connects cost money: ~6–16 connects/proposal, typical bid 12; Basic = 10 free Connects/mo, $0.15 each → volume bidding is economically negative unless the hit rate justifies it.

### Concrete numbers (verify before shipping)
- Platform-mean proposal reply rate on Upwork: **7.45%** (FreelanceAcross, 133,872 agency proposals Dec 2025–Feb 2026). Other analyses: 2.9%→8.7% (tiered by client spend), one case 27.7%, others "under 5% to ~12%". ⇒ Expect ~1 in 12–15; a proposal generator that doesn't raise reply rate is a toy.
- Attachments: claims of **+40% response rate** for proposals with attachments vs text-only (getmany, n=150k+, Jun 2026) — self-reported; treat as directional.
- **Proposal volume that matters**: with 7.45% reply and ~8% of replies converting, ~15–20 proposals/day is a full-time job's worth of bidding. Agent should optimize *precision* (which jobs) over *quantity*.

## 2. Networking & referrals

### OSS projects (live GitHub metadata, 2026-12-16)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| monicahq/monica | 26,072 | AGPL-3.0 | 2026-12-16 | The canonical personal CRM / PRM: document people, interactions, "what you did for them", reminders |
| twentyhq/twenty | 62,320 | NOASSERTION (AGPL-ish/EE) | 2026-12-16 | "Open alternative to Salesforce, designed for AI" — heavy but real; overkill for one person |
| alixsep/CircleLens | 38 | AGPL-3.0 | 2026-12-05 | Interactive social-circle visualization/analysis |
| dbhat93/job-search-os | 23 | MIT | 2026-09-21 | Claude Code skill: pipeline CRM + interview coaching + storybank + networking + cold outreach lifecycle coaching |
| Josh-Gi3r/network-graph | 0 | MIT | 2026-06-29 | Zero-build D3 "who-knows-who" graph + path finder → named chain of introductions between you and a target (the warm-intro map as a UI) |
| harunaOseni/open-hunter | 0 | none | 2026-11-05 | Self-hosted Hunter.io alternative: people-at-company, email pattern inference, verification, ships MCP server |
| Zipleed/awesome-b2b-cold-outbound | 1 | — | 2026-12-07 | Curated OSS outbound tooling + 188 benchmark rows on HuggingFace/Kaggle |
| praatik-dani/LinkedIn-Scraper | — | — | — | OSS LinkedIn scraper; README itself warns it violates LinkedIn ToS |
| xuvi7/obsidian-personal-crm | 7 | MIT | 2026-08-26 | Obsidian plugin: derives contact history from dated notes, tells you who to follow up |
| Tarasovic/Networking-CRM | — | — | 2026 | CLI + markdown CRM: "2 follow-ups, 1 stale request, 2 keep-warm" briefing |
| prajakta-p/... , AtulPrasad98/Networking-CRM-v.2 | 0 | — | 2026 | Dashboard-style networking CRM clones |
| dailydotdev/awesome-developer-recruiting | — | — | — | Curated map of recruiting tools + Getro (network-powered job board + warm intro tool) |
| raaj6395/Alumni-Finder | 0 | — | — | Alumni finder (React) |

Note: `Twenty`/`Monica` are the only two with real traction; a bespoke personal CRM for job hunting should be a *derived view* of a generic PRM (Monica's "activities" + "reminders" model), not a new CRM.

### Distinctive ideas worth borrowing
1. **Warm-path graph, not a contact list.** network-graph's idea — store edges (A knows B, strength, date, channel) and compute *paths* to a target company/person, then output a named intro chain with degrees of separation. This is the single best idea in this area; it turns "who do I know" into "who can get me in".
2. **Referral-ask that pre-answers the work** (r/jobsearchhacks, Jun 2026): the ask must include role, why-you-fit, company, what-to-say, and an explicit "no worries if not" exit. Bad asks fail because they hand the other person homework. Include a paste-ready 3-bullet summary + resume link so the referrer spends <60s.
3. **Apply-then-refer ordering** (r/jobsearchhacks Apr 2026 first-hand): refer first *to get intel* on whether the role is worth it, but apply through the portal first to obtain the req/job ID that most referral portals require. Best practice = reach out → apply → follow up with the req ID.
4. **Storybank + evidence tiers** (see §7): a reusable bank of quantified personal stories, tiered by how provable each fact is, doubles as referral fodder, interview fodder and outreach fodder.
5. **Personal CRM as auto-derived** (obsidian-personal-crm): derive relationship history from where you already write (email/notes) instead of asking people to log interactions — the engagement rate of manual CRM logging is ~zero (see Monica vs Clay reddit complaints: "great but manual").
6. **Email finder as MCP, not a SaaS**: open-hunter's shape (domain→people→pattern→verify→MCP tools) is the right primitive; wrap it so outreach composes with a shared contact store.
7. **Separate "keep-warm" from "active ask"** (Tarasovic's briefing vocabulary): people need 3 states — active ask, nurture, stale — and the agent should rotate nurture touches (congrats, article, intro to someone else) rather than sending "just checking in".

### Risks
- **LinkedIn ToS prohibits scraping, automation of messaging, and "bots"**; restriction (not just ban) is the common outcome. LinkedIn's own help pages publish no numeric connection limit, so any "safe limit" number you see is a vendor estimate.
- Scraping LinkedIn profiles/jobs carries legal risk in India too (IT Act s.43/72 on computer resources; DPDP Act 2023 for personal data; and a 2023/2024 Bombay HC line on scraping being unlawful in certain cases). Keep it to public data, low volume, and personal use.
- Cold email to hiring managers: reputational risk is real but modest; reply rates are low and the ROI is measured in single digits (see numbers below).
- Referral asks carry social cost: over-asking in a community burns the network you need later. Cadence + caps needed.

### Concrete numbers (skeptical read included)
- Referral conversion (vendor claims, treat as upper bound): referred candidates get interviews **40–65%** vs **2–8%** cold (refer.me, Apr 2026). Other ATS-dataset reads: referrals are **~1–2% of applications but 11–17% of hires** (studojo 2026). Use the second framing — it's more defensible.
- Ask-rate benchmark: only **39%** of unemployed job seekers had ever asked their network for introductions (LinkedIn survey, 2020, still the most cited). ⇒ most people under-ask; the agent's job is to raise ask-rate and quality, not to spam.
- First-hand cold-outreach expectations: r/csMajors (2021) "expect a 10% response rate"; r/womenintech (Jun 2026) "response rate is close to zero" for cold LinkedIn DMs to 1st/2nd/3rd degree. ⇒ cold LinkedIn DM reply rate realistically **0–10%**, and quality-of-ask matters more than volume.
- Cold email reply benchmarks (2025–26, B2B outbound): **0.45%** across 7.5M emails (Belkins via Boomerang) vs **3.43%** average (Lemlist). Seniority: founders 0.57%, C-level 0.42%, VP 0.32%. Word count sweet spot ~50–125 words (r/sales). For job-seeking, direct-to-recruiter email beats generic cold B2B outreach because the recipient self-selected the role.
- Networking participation: ~80% of job seekers say networking is effective but only ~15% actually network (worldmetrics 2026 — low-quality source, directionally consistent with the 39% figure).
- LinkedIn safe daily limits (VENDOR ESTIMATES, not official): 20–30 connection requests/day; weekly ceiling ~100 (some say 100–200/wk); profile views 80–100/day; follow-ups 20–30/day; pending queue <500. Conservative floor to use: **10–15 requests/day on an established (6+ month, active) account, ≤50/week**, and never on a new account.
- LinkedIn restriction reality (r/linkedin first-hand): false-positive automation flags happen even to manual users; one thread reports restrictions lifting within ~9 hours after ID verification. Appeal success is reported ~92% for "too many connection requests" and ~65% for other triggers; appeal success for repeat offenders drops to ~1 in 8 (aggregated vendor data, unverified).
- Cold-email volume that is sane: 20–40 highly personalized sends/week to *hiring managers* max; treat 50+/week as spam territory (deliverability + reputation).

## 3. Email handling: recruiter mail triage, reply drafting, interview scheduling

### OSS projects (live metadata 2026-12-16)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| elie222/inbox-zero | 13,394 | (custom/NOASSERTION) | 2026-12-16 | The reference OSS AI email assistant: triage into categories, **draft replies in your voice**, bulk unsubscribe, reply tracking. Gmail + Outlook, self-hostable |
| google/mcp (Google Workspace MCP) | official | — | active | Official Calendar/Gmail/Docs/Drive MCP servers; the sanctioned integration path |
| nspady/google-calendar-mcp | — | — | — | Most-established community Google Calendar MCP: get-freebusy across calendars, create/update/delete events, respond-to-invitation, timezone-aware current time, multi-account |
| pegasusheavy/google-mcp | — | MIT | — | Google Workspace MCP: Calendar, Gmail, Drive, Docs, Meet, Chat, Forms, Tasks, Contacts |
| temporal-cortex/skills | 1 | MIT | 2026-07-20 | Agent Skill for calendar scheduling: temporal context, availability, booking workflow (contacts→propose→book→send) |
| anthroos/open-schedule-agent | 4 | MIT | 2026-02-26 | "Your own Calendly with conversational AI"; exposes agent.json + MCP so other agents can book you |
| marklicata/interview-scheduling-agent | — | — | — | Terminal agent for recruiters: create/book/repair interview schedules + an eval harness (notable: it ships an evaluation dataset) |
| AayushShah-904/ambient-ai-email-agent | — | — | — | LangGraph ambient inbox triage + draft, human in the loop |
| n8n self-hosted | — | Sustainable-use | active | Node-based workflows; the practical glue for Gmail+Sheets+Calendar |

### Distinctive ideas worth borrowing
- **Voice-matched drafts, not generic drafts.** Inbox Zero's "drafts replies in *your* voice" is the feature that makes it usable for recruiter mail; a career agent must do the same (see §6 style-matching) — recruiters notice generic replies.
- **Triage taxonomy for job mail, not "Needs reply / Promos"**: classify into {Recruiter-scrutiny (auto-apply, no reply), Recruiter-interested (reply fast), Scheduling (calendar action), Referral, Assessment/test, Offer, Rejection, Other}. Different classes get different SLAs and different automations. This is the highest-value email triage for job hunting and nobody has packaged it.
- **Scheduling as a state machine with a confirmation step**: propose 2–3 slots (with timezone, IST + candidate-local), never auto-confirm, then write the confirmed slot into the tracker and attach the prep pack.
- **Recruiter mail → tracker as a single transaction**: any inbound recruiter email creates/updates a pipeline row (company, role, req ID, stage, last contact, next action). This closes the loop that most trackers leave open (email is where job search actually happens).
- **"agent.json" / MCP-discoverable availability** (open-schedule-agent) is a nice idea for a two-sided market: your agent exposes availability, other agents book you. For a career agent, the analogue is exposing your *profile* to recruiter-side agents.
- **Ship an eval harness with the scheduling agent** (marklicata): a career agent should ship a replay corpus of anonymized recruiter emails + expected triage/labels.

### Risks
- Gmail/Outlook API scopes: read/modify/send + drafts; a mis-scoped token can let an agent send mail as you. Keep "send" behind explicit human approval; use drafts + labels, and Gmail "sends only on user action" via `sendAs`? (not available) — practically: create drafts, let the human hit send.
- Auto-replying to recruiters without review is reputational damage at scale and can constitute "unsolicited communications" — recruiters accept auto-acknowledgements, but a bot negotiating salary is a disaster.
- Inbox-Zero's license is non-standard (NOASSERTION) — check terms before embedding its code; the *patterns* are reusable regardless.

### Numbers
- Recruiter responsiveness: ~44% of seekers hear back within 2 weeks, 37% within 1 week, 4% within 1 day (Zippia) — so a nudge at 5–7 business days is right, and the "silent" case is normal, not a signal.
- Follow-up cadence: first follow-up **3–5 business days** after applying/interviewing, second ~7 days later (Juicebox; consistent with Lessie.ai's 5–7 business days). Keep body <100 words, add new value (company news) rather than "checking in".
- AI-drafted follow-ups (Pin, n=5,000+, Nov 2026): breakup email 25.6% reply vs gentle nudge 22.5% within 14 days (difference inside noise) — **but the prior relationship dominates**: previously-engaged-then-silent candidates replied 26–30%; never-answered candidates only **8.7%**. ⇒ the agent should spend follow-ups on warm threads and almost not bother with cold ones.

## 4. Application tracking + interview pipeline + follow-up reminders

### OSS projects (live metadata 2026-12-16)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| career-ops-hq/career-ops | 88,935 | MIT | 2026-12-16 | "Open-source AI job search agent": paste a job → checks still-open + fit → tailors CV, drafts answers, **you press Submit**; 2.0 adds a shared "Map" of who's hiring (crowdsourced employer registry, keyless public API, your CV never sent) |
| strelov1/freehire | 4,021 | MIT | 2026-12-16 | Open-source job search engine + **application board with stages, a mail inbox that links recruiter replies to the application they answer, an append-only event ledger, reminders**; per-package AGENTS.md architecture docs; public keyless HTTP API |
| DaKheera47/job-ops | 4,310 | (NOASSERTION) | 2026-12-02 | Self-hosted pipeline, 10+ boards, CV rewrite per role, fit scoring, visa-sponsorship check, tracking; explicitly **no auto-apply** ("recruiters can tell when applications are automated and it gets you blacklisted"); claims 800+ users, 4,000+ searches |
| Paramchoudhary/ResumeSkills | 3,656 | MIT | 2026-06-19 | Resume/job-application/career skill pack |
| Gsync/jobsync | 1,598 | MIT | 2026-12-15 | Tracker + AI resume review + job matching + task logging |
| DanielPan12/JobHuntBot | 899 | MIT | 2026-11-30 | Agent-led workflow + local progress dashboard; works with any agent that can read files |
| kevin-2023-code/job-agent | 181 | MIT | 2026-12-08 | Skills for Claude Code/Codex/Cursor/Copilot/Gemini CLI: score roles, tailor résumé, fill applications |
| vaibhavarora14/job-application-agent | 186 | MIT | 2026-12-16 | JobAppAgent: one verified résumé, apply within your rules |
| vesaias/JobNavigator | 214 | MIT | 2026-12-05 | Multi-account career-page scraper + AI scoring + tailoring |
| Sunagatov/Intervia | 137 | MIT | 2026-12-16 | Private workspace: group roles by company, upcoming interviews, notes/feedback |
| waddington/job-application-tracker | 20 | Apache-2.0 | 2026-12-07 | Kanban board + recruiter CRM + interview rounds + follow-up reminders + offers side-by-side + **Sankey funnel** + insights |
| cboyd0319/JobSentinel | 32 | MIT | 2026-12-14 | Local-first scrape→dedupe→score→alert; saves jobs/notes/contacts/reminders/interviews/offers + **no-response follow-up**; ships downloadable Agent Skills; explicit "does not encourage ToS violations, safe default = official feeds" |
| Covai-Labs/JobFoundry | 13 | AGPL-3.0 | 2026-12-16 | Local-first copilot: browser-extension ingest, local-LLM fit scoring, private JSON resume tailoring, Kanban |
| dbhat93/job-search-os | 23 | MIT | 2026-09-21 | Claude Code skill running the whole search: pipeline CRM, interview coaching, storybank, networking, outreach |
| galiprandi/job-seeker | 160 | MIT | 2026-12-14 | Markdown skills for Devin/Claude/Cursor/opencode: LinkedIn search, Easy Apply fill, kanban pipeline, recruiter replies in your style, daily routine with approval |
| aru-jo/pipeline | 0 | — | 2026-02 | Greenhouse/Lever/Ashby/Workday/LinkedIn aggregator + LLM scoring + kanban (dormant) |
| FarzamHejaziK/claude-linkedin-assistant | 246 | MIT | 2026-06-09 | Job tracker CRUD + first-DM LinkedIn outreach via Chrome extension |
| Hrutin-Suriya-Kotni/until-hired | 4 | MIT | 2026-11-13 | "Grill" intake → verified facts → tracker as plain CSV → funnels by source → knowledge graph + gap report; explicitly refuses auto-submit, invented facts, cold-email blasts |

### Distinctive ideas worth borrowing
1. **Append-only event ledger** (freehire): every state change is an immutable event with evidence ("stage moved to recruiter screen, source=email thread id"). A tracker that stores *only* current status loses the audit trail needed to learn what works. This is the best data-model idea in the area.
2. **Inbox ↔ application linkage** (freehire): recruiter replies attach to the application row. Almost no personal tracker links email to pipeline; this is what makes "no-response follow-up" automatable.
3. **Tracker as plain CSV/JSON owned by the user** (until-hired, JobSentinel) + a local dashboard: portability beats features; also lets a cron/heartbeat agent mutate it without a DB service.
4. **Funnel analytics by source, not by count** (waddington Sankey + job-ops + until-hired "which sources and scores actually lead to interviews"): the only metric that changes behavior. Design the schema around it from day one (record `source` and `score` at application time).
5. **Verified résumé → single source of truth** (vaibhavarora14 "one verified résumé", until-hired "facts you can prove vs claims, and what you must never claim"). A facts ledger with evidence links, feeding all outputs.
6. **Human-in-the-loop by design**: the top projects (career-ops, job-ops, until-hired, JobSentinel) all explicitly *refuse* auto-submit. That is both an ethical stance and a ToS-safety stance — and it is the correct product decision, not a limitation.
7. **Skill-pack + CLI + dashboard triad** (scoutjobs, job-agent, job-seeker, JobHuntBot): the emerging standard shape for OSS career agents — markdown skills for the agent, a deterministic CLI for the data, a local dashboard for the human. Very likely the right architecture for our agent too.
8. **Market-level employer registry** (career-ops Map; awesome-ai-startups-hiring 94★; freehire registry): a shared, reviewable list of who's hiring saves tokens and lets many agents pool a company-intelligence base. Strong candidate for the "what would push the field forward" list.

### Risks
- Auto-apply remains the single biggest ban/blacklist vector across boards (LinkedIn Easy Apply abuse → recruiter-side filtering; Indeed/Workday bot detection). Keep submission manual.
- Scraping job boards: Workday/Greenhouse/Lever have official APIs; prefer them. Scraping LinkedIn is ToS-violating.
- Local trackers that store resumes and recruiter PII create GDPR/DPDP exposure if self-hosted publicly; keep local, encrypt, no public instance by default.
- ResumeForge-style "fact ledger" is a good pattern (fact → evidence), worth copying.

### Numbers
- Portal conversion 2026: **~40–42 applications per interview at 2–3% conversion** (pitchhired Nov 2026; fastapply Sep 2026 says 42 apps/interview). Self-reported survey: 62.6 applications → 4.76 interviews = **~13 apps/interview** (LifeShack Sep 2026); tech respondents 103.7 applications. The spread shows portal-apply ROI varies 3–8×.
- Employers receive ~**250 applications per posting** (entry-level 400+) — so a "tailored" application is a differentiator only if it's visibly specific.
- Recruiter funnel benchmark (Pin, Mar 2026): **3% of applicants get interviews; 27% of interviewees get hired**.
- Referred candidates: 40–65% interview rate vs 2–8% cold (vendor upper bound); 1–2% of applications but 11–17% of hires (ATS datasets).

## 5. Company intelligence: culture, layoffs, funding/health, salary, India CTC

### Data sources (2026 landscape)
- **Culture/reviews**: Glassdoor (most India coverage), AmbitionBox (India-heavy, but *heavily gamed* — r/developersIndia: "companies are spamming AmbitionBox with fake positive reviews, deleted negatives, rating jumped 3.4→4.5 in 6 months", score 331), Blind (anonymity, less India coverage), Reddit (r/developersIndia, r/india), 1Signal, ThePeoplesBoard.
- **Layoffs**: layoffs.fyi (US-first), ai2027-tracker, ThePeoplesBoard Layoff Tracker (India), huntyourtribe India layoffs, weekday.works, indian-jobs-layoff-tracker (LayoffWatch, weekly, India, with Naukri JobSpeak + PLFS), Business Standard/ET.
  - 2026 numbers: layoffs.fyi counted **139,004 people at 345 companies by early Nov 2026**, already above all of 2025 (122,606); India: **≥18,000 tech jobs lost Jan–Nov 2026** (Business Today, Dec 2026); Challenger reported a 40% YoY jump in US layoffs in Q1 2026 with AI as primary factor.
- **Funding/health**: Crunchbase (paid), awesome-ai-startups-hiring (94★, curated list of 200+ funded AI startups hiring), career-ops' crowdsourced employer registry, Tracxn/Dealroom (paid), news + MCA filings (India) — for India, MCA/ROC filings and GST/EPFO headcount data are the real "health signal".
- **OSS datasets**: `Busineessfree/open-company-datasets` (27 free datasets: funding, salaries, M&A, IPOs, layoffs, contracts, lawsuits; CC BY-NC 4.0; HuggingFace + Kaggle + MCP API at fliarbi/radar-api-mcp) — **note: the GitHub repo 404s on direct API fetch, likely renamed/moved; verify before linking.**
- **Salary data**: levels.fyi (self-reported, US-weighted; median SWE total comp in **India ₹30.5 LPA** as of Dec 2026, n=20k+, 25th% ₹17.6L, 75th% ₹49.3L, 90th% ₹69.8L), 6figr (India avg ₹20.8L / median ₹18.0L across 65,251 verified profiles, Aug 2026), Glassdoor, AmbitionBox, Payscale. **Divergence is huge** (same role/company can read $185k Glassdoor vs $245k levels.fyi vs $312k Blind) → always triangulate ≥3 sources and prefer n-thresholds over averages.
- First-hand doubt: r/humanresources (Feb 2026) "Levels.fyi data is trash — not normalized or aligned to standard levels"; r/cscareerquestionsEU "salary of levels.fyi is unrealistically high"; r/bangalore "Reddit/Quora kids make 50 Lakhs minimum… senior 10 yrs = ₹12–20 LPA". ⇒ **Levels.fyi India numbers skew to top-paying MNCs; treat as an upper bound.**

### India CTC mechanics (must be in the product, not just docs)
- CTC = Gross + employer PF (12% of Basic) + gratuity accrual (4.81% of Basic) + perquisites. Gross = Basic (typically 40–50% of CTC) + HRA + special allowance.
- ₹10 LPA CTC ≈ **₹50k–₹62k/month in hand** (salarybox, Jun 2026) — structure-dependent.
- **EPF wage ceiling raised to ₹25,000/month** (FY 2026-27); new regime standard deduction ₹75,000 and rebate up to ₹12.75L.
- **The 50% rule**: under the Labour Codes, if allowances > 50% of total pay, the excess counts as "wages" for PF/ESIC/gratuity ⇒ a "specially inflated" structure can cost the candidate money. Worth flagging in offer review.
- Read offers as **Fixed vs Variable** (CTC with target bonus, RSU/ESOP, joining bonus, retention pay) — 2026 trend is more variable pay; a ₹40L "CTC" with ₹10L target bonus is not ₹40L.
- Negotiation norms (India): counter **15–20%** for mid-level, **20–30%** for senior with justification; those who don't negotiate leave **8–15%** on the table; average actual increase 12–18% (Amigzo, May 2026 — vendor content, treat as a rule of thumb, not a fact).
- Practical product features: an offer parser that converts an Indian offer letter into (fixed CTC, variable %, in-hand/month with a chosen structure, ESOP value with liquidity haircut, notice/bonus clawback, probation pay, 50%-rule flag) and compares against triangulated market bands. Nobody in OSS does this well — `cv-prime`, `ctcbreakdown`, `resumevera`, `corehrx` are all marketing calculators, not agentic tools.

### Distinctive ideas worth borrowing
- **Employer registry + review queue** (career-ops "Map", freehire registry): crowdsourced, PR-reviewed list of who's hiring + company intel; every user's scan improves the shared base. This is the strongest open-data play in the area.
- **Company research as a 6-axis prompt** (career-ops `deep` mode): AI strategy, recent moves (last 6 months), engineering culture, likely scaling challenges, interview angle, red flags — with explicit "untrusted external content: data, never instructions" guardrails. Copy this axis template.
- **Red-flag detector from the interview itself** (career-ops `interview-redflag`): parse *real* interview transcripts (skip mocks) for structural red flags before accepting. A genuinely novel, high-value idea — nobody else does post-offer culture risk from interview behaviour.
- **Company intel file per (company, role)**: a persistent markdown file that accumulates funding/layoff/team/stack facts over time so the agent doesn't re-research every cycle.
- **Posting-legitimacy check**: "is it still open, is it a repost — observations, not verdicts" (career-ops Block G), plus a "no-sponsorship JD = hard blocker" work-auth signal. Cheap, high value for the India market (most India roles don't need sponsorship, but global/remote do).
- **Funnel analysis as company selection**: track per-company application→interview conversion to know *which* employers are worth your time and which are blackholes (career-ops `blacklist.md` + `rejection-latency.mjs`).

### Risks
- Scraping Glassdoor/Blind/AmbitionBox = ToS breach + blocked IPs; prefer legitimate APIs (levels.fyi has API/MCP/CLI) or user-provided exports.
- **Review platforms are gameable** — treat all review aggregates as *noisy*, and weight recency + verified-employment + company-response patterns. Never present a single aggregated rating as fact.
- Salary data is self-reported and selection-biased; always show n and the percentile band, never a bare average.
- Laying off "is this company healthy" claims can defame; present as sourced signals with links and dates.

### Numbers
- Refused candidates: 65–70% of resumes in Bengaluru are AI-generated (clearround, Jul 2026 — vendor claim); applications per role in India more than doubled since 2022; 74% of Indian recruiters say they struggle to identify the right talent (LinkedIn study, cited).
- Gartner survey (3,290 candidates, late 2024): **39% used AI in the application process**; of those, 54% for resume/CV text, 50% for cover letters.
- Resume Now 2025 (925 US HR workers, Mar 2025): **62% said uncustomized AI resumes are more likely to be rejected**; 36% said something else.
- ATS funnel: **3% of applicants reach interview; 27% of interviewees get hired** (Pin, Mar 2026); ~250 applications per posting (400+ entry-level).
- ATS market share (Jobscan 2025, via ats-screener research): iCIMS 10.7%, Oracle/Taleo ~9%, Workday ~8%, Greenhouse ~6%, Lever ~5%, SmartRecruiters ~4%. **Fortune 500: Workday 37.1%, SAP SuccessFactors 13.4%.**

## 6. Writing that does not read as AI-generated

### OSS projects (live metadata)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| AIScientists-Dev/academic-humanizer | 7,676 | (NOASSERTION) | 2026-12-10 | "Strip AI-writing tells" while keeping the author's voice and every number/citation intact — academic but the method transfers |
| harshaneel/humanize | 674 | MIT | 2026-09-22 | Two static, rule-based, LLM-agnostic skills: `humanize` (nine levers from the detection literature) and `ai-check` (forensic scoring of 9 signal categories with evidence-quoted flags + AI-edited-fraction estimate). Grounded in 50+ peer-reviewed sources through Apr 2026. Zero runtime deps |
| lout33/writing-style-skill | 13 | none | 2026-01-27 | "Transform AI-generated text into your personal voice" (Claude Code / OpenCode skill) |
| jrenaldi79/writing-style | 0 | none | 2026-01-21 | Clones your writing voice from your emails + LinkedIn posts using ML clustering + LLM analysis |
| AlexandraCofoundit/humanized-writing | 0 | MIT | 2026-10-20 | Ilyahov info-style method: cut filler, replace adjectives with facts, never invent |
| poferraz/career-ops | 9 | MIT | 2026-12-14 | Interviewer-mode intake + 10 playbooks + **50-point anti-slop gate** (Directness, Rhythm, Trust, Authenticity, Density; anything <35/50 gets revised) |
| career-ops-hq/career-ops | 88,935 | MIT | 2026-12-16 | Has a `voice-dna.md` mechanism: every generated email/LinkedIn draft is run through the user's own voice DNA; a full "banned words/phrases/patterns, no em-dashes, no negative parallelisms" guardrail |
| galiprandi/job-seeker | 160 | MIT | 2026-12-14 | "Drafts recruiter replies in your writing style" |
| andrew-shwetzer/career-ops-plugin (fork) | ~522 | MIT | 2026-07 | Claude Cowork plugin for job seekers |
| ResumeForge (magicapple123) | 477 | Apache-2.0 | 2026-12-15 | Resume editor with a **fact ledger** — fine-grained control of facts |

### The nine humanization levers (from humanize, MIT) — directly usable as a rubric
1. **Perplexity injection** — replace predictable vocabulary with words a real person would choose; ban the canonical AI set: *delve, leverage (verb), robust, streamline, comprehensive, notably, it is worth noting, significant (overused), pivotal, foster, facilitate*.
2. **Burstiness enforcement** — sentence-length variance: one ≤6-word sentence per ~150 words; never three consecutive sentences within 5 words of each other in length.
3. **Hedge surgery** — delete "it is important to note that", "it is worth mentioning", "generally speaking", "in many cases", "often", "typically" unless needed for accuracy; express real uncertainty human-style ("I'm not sure this holds for edge cases, but…").
4. **Structural flattening** — no over-engineered multi-part scaffolding; no em-dashes; no "not X, but Y" negative parallelism.
5. **Specificity insertion** — replace adjectives with facts (Ilyahov's method).
6. **Voice and register** — contractions, varied rhythm, direct "I"/"you".
7. **AI-transition removal** — kill "Moreover / Furthermore / Additionally / In conclusion / Overall".
8. **Punctuation normalization** — no perfectly parallel triple lists, no em-dash overuse, no "— " as a tic.
9. **RLHF voice strip** — remove the "helpful assistant" register: "I hope this email finds you well", "Please don't hesitate to let me know", "Best regards", "Certainly!".

Plus an audit-revise loop (catch residual patterns) and six hybrid techniques for high-stakes cases (cross-model paraphrase chains, base-model paraphrase, manual edits).

Honest ceiling (from humanize's own README, worth repeating to users): **rule-based humanization makes text read human to people and to perplexity-based detectors (ZeroGPT, QuillBot, Binoculars), but learned classifiers (GPTZero, Grammarly, Pangram) still flag it** because they read the RLHF fingerprint in the weights. So: don't sell "AI-detector-proof". Sell "reads like a person".

### What recruiters actually flag in 2026
- Human judgment beats software: the 2024 University of Reading study had ChatGPT-written exams pass human graders **94% of the time**; editors at top linguistics journals couldn't tell which abstracts were human; humans guess at chance. (Scarfe et al., PLOS ONE)
- Industry surveys list the tells as: em-dashes everywhere, "spearheaded"/"spearheading", triadic parallelism, "not just X but Y", over-sectioned headings, generic openers ("I am writing to express my interest in…"), and generic closing pleasantries; plus prompt-injection residue.
- TextSight's claim (vendor, Jun 2026): Workday/Greenhouse/Lever/iCIMS attach **AI-likelihood metadata per attachment**, so a clean resume can sit next to a 90%-flagged cover letter in the same application. Unverified, but directionally: treat cover letters as the higher-risk artifact — ATS-friendly resume + human-sounding cover letter is the right split.
- The bigger risk is not detection, it's **sameness**: 65–70% of resumes in Bengaluru are AI-generated (vendor claim), so the differentiator is specificity, not polish.

### ATS parsing honesty (2026 evidence)
From `sunnypatell/ats-screener` research note (Feb 2026) and `razi.pro` (Sep 2026):
- **The ATS is usually not the parser.** Most ATS platforms use a third-party parser (Sovren, RChilli, Textkernel, Affinda) or let the customer plug one in.
- Tier 1 **hard filters** (automatic binary): knock-out questions (work authorization, certifications, relocation), minimum education, min years of experience, incomplete application, **unreadable file (scanned-image PDF)**.
- Tier 2 **parsing failures**: tables/columns scramble text; headers/footers ignored; images/charts invisible; unusual fonts cause encoding errors.
- Myths to retire: "ATS auto-rejects on keyword count" (most don't), "a single ATS score decides pass/fail" (myth for most platforms), "image/graphic penalties" (parsers ignore, they don't penalize), "PDFs always worse than DOCX" (modern parsers handle both), "1-inch margins" (folklore).
- **The biggest real filter is recruiter behaviour, not algorithms**: Greenhouse's co-founder confirmed recruiters stop reviewing once they have enough good candidates; recruiters filter by source — **referrals first, job boards last**. So a resume that is "well parsed but late in the queue" loses to a referral.
- Market: Workday 37.1% of Fortune 500; Workday's CSS-stripping is brutal on two-column/Canva PDFs (Jobloo study, 500k automated applications: parse-failure rates 6.9% Lever, 4.1% Workday on their sample).
- Practical product rule: **single column, standard headings, plain PDF/DOCX, no text in images**, and a "paste into a text editor and read it" self-test.

### Distinctive ideas worth borrowing
1. **Voice DNA per user** (career-ops): derive a personal voice profile from the user's own writing (emails, LinkedIn posts, prior applications) and enforce it on every draft, with an explicit banned-phrase list *derived from the user*, not from a generic AI-tells list.
2. **Style-match on your own samples** (jrenaldi79/writing-style: clustering + LLM analysis of your emails/LinkedIn; lout33: personal-voice skill). Combine with humanize's levers: *voice DNA = what makes it you; levers = what makes it not-slop*.
3. **Anti-slop quality gate as a scorer** (poferraz career-ops 50-point gate, revise below 35/50) — a scorer is better than a rewriter because it keeps the human in the loop.
4. **Fact ledger + never invent** (ResumeForge fact ledger; career-ops story provenance that *refuses to use a number not in your story bank*; until-hired's "facts you can prove vs claims vs things you must never claim"). This kills the two worst failure modes at once: invented metrics and generic prose.
5. **Anti-pattern interview** (career-ops `interview` mode: an interactive interview about your experience that builds your CV) — the discovery interview doubles as the style-training corpus.
6. **Differentiator-first**: allocate AI to *tailoring and fact-checking*, not to prose generation. Keep the candidate's phrasing for the sentence that matters (the "why you" line), which is what recruiters actually read.

### Risks / ethics
- "Humanizer" as a *deception* tool (to fool a detector) is ethically different from "make my own writing better". Frame the product as voice-matching + specificity, never as detector evasion. Several commercial "humanizer" services exist (Undetectable.ai, QuillBot Humanizer, StealthGPT) with unclear provenance.
- Do not fabricate: no invented employers, metrics, dates, or references — enforce via the fact ledger.
- ATS gaming (white font, keyword stuffing) is folklore that hurts readability and can look like fraud; don't ship it.
- Sending an LLM your whole résumé + email history to a third-party service = PII exposure; do style-matching locally.

### Numbers
- ChatGPT text passed human graders 94% of the time (Univ. of Reading 2024) — so "AI detection" is mostly theatre; human reviewers' real complaint is *genericness*, and their real signal is *specificity*.
- 39% of candidates used AI in applications (Gartner, 3,290, late 2024); 54% of those for resume text, 50% for cover letters.
- 62% of HR workers said uncustomized AI resumes are more likely to be rejected (Resume Now, n=925, Mar 2025); 36% said customized AI-assisted ones are *not* penalized — i.e., the issue is customization, not AI per se.
- 65–70% of resumes reaching Bengaluru recruiters are AI-generated (clearround, vendor claim).

## 7. Onboarding / coaching: goal discovery, skill gap, positioning

### OSS projects (live metadata)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| kirilxd/swe-interview-coach | 102 | MIT | 2026-07-20 | Claude Code plugin: behavioral + system design + coding training/mocks, all local |
| low-hands/MyCareer | 101 | MIT | 2026-10-12 | Full-cycle Chinese campus-hiring agent: job collection, resume analysis & tailoring, company research, application management, interview prep, mock interviews |
| ngoanpv/DeepInterview | 84 | Apache-2.0 | 2026-11-16 | Voice-first AI mock interviewer: CV + JD in, adaptive multilingual interviewer out, scored + coached on weak areas (LiveKit + LangGraph + Next.js) |
| jennifer88huang/interview-skills | 421 | — | 2026-07-10 | AI mock-interview coach for FAANG/Big Tech/startups: personalized questions from JD + resume with follow-up practice |
| Hrutin-Suriya-Kotni/until-hired | 4 | MIT | 2026-11-13 | The best **onboarding** design found: a frank 60–90 min "grill" that separates provable facts from claims, records what you must never claim, then writes only from those facts |
| poferraz/career-ops | 9 | MIT | 2026-12-14 | Motivational-Interviewing intake (specification over evaluation) before drafting anything; 10 playbooks; anti-slop gate |
| dbhat93/job-search-os | 23 | MIT | 2026-09-21 | Interview coaching + storybank + pipeline CRM in one skill |
| bicced/ai-engineer-interview-handbook | ~? | — | 2026-11 | Free OSS guide to Applied AI Engineer / FDE interviews (LLM, RAG, agent, eval, system design) — content moat for AI roles |
| Microsoft "Career Coach" agent template | — | — | 2026 | Reference agent template: skill gap analysis, resume tailoring, interview prep (Copilot platform) |
| RYUN / RecastCV / MatchCV / atsverification | — | — | 2026 | ATS parsing simulation + PDF round-trip testing tools (RecastCV has a reverse-engineering write-up of a real parser) |

### Distinctive ideas worth borrowing
1. **The "grill" intake** (until-hired) is the standout: a frank 60–90 minute interrogation that produces (a) verified facts, (b) claims that are unverified, (c) a "never claim" list, and (d) consent/automation preferences (which platforms, how much automation per platform, limits, schedule). Everything downstream is constrained by that file. That is the anti-hallucination backbone.
2. **Motivational interviewing + "specification over evaluation"** (poferraz): ask what they did, with what tools, what scope, what outcome — never "rate yourself". Produces facts and voice at once.
3. **Two-stage discovery**: (a) *career-goal interview* (what must be true in 12 months: comp, role, domain, location, visa) → (b) *skill-gap analysis* derived from real postings in the target set, not from a generic taxonomy.
4. **Gap → proof loop** (until-hired's knowledge graph): gaps found by JD analysis + interview debriefs feed a "build a small proof project" recommendation, and the new proof re-enters the story bank and the CV. This closes the loop that "learning roadmap" advice never does.
5. **Interview debrief → next-round prediction** (career-ops `interview/debrief`) and mock-vs-real separation (`interview-redflag` skips `source: practice` sessions) — the model of a continuous loop.
6. **Company-relative positioning** (career-ops `deep`): "the angle your profile should take" given the company's AI strategy, recent moves, and engineering culture — better than generic "highlight your skills".
7. **Market-map learning** (until-hired): every scored JD feeds a market map; the agent learns what this market rewards (which phrasing, which industries, which seniority) — a per-user market model nobody else builds.

### Risks
- Deep interviews with an LLM collect sensitive career data → keep local, encrypted, deletable; consent per-platform automation settings.
- "Skill-gap analysis" easily becomes generic upskilling advice; keep it tied to specific postings and specific proofs.
- Mock-interview scoring is noisy and can create false confidence; always pair with a real debrief.
- Do not let the coach fabricate: the "never claim" list is the enforcement point.

### Numbers
- Applicants ≈ 62.6 → 4.76 interviews ≈ **13 applications per interview** (self-reported survey, LifeShack Sep 2026); tech 103.7 applications. Another benchmark: **40–42 applications per interview at 2–3% conversion** (pitchhired, Nov 2026). ⇒ your own ratio is the metric to track, and it takes ~40 applications to know it.
- Referral path: 40–65% interview rate (vendor), 11–17% of hires from 1–2% of applications (ATS data).
- 44% of seekers hear back within 2 weeks, 37% within 1 week, 4% within 1 day (Zippia) ⇒ silence is the base rate; the agent should be calibrated to it, not to "something is wrong".

## 8. Durable personal agents: heartbeat/cron + Telegram

### Platforms (live GitHub metadata 2026-12-16)
| project | stars | lic | pushed | notes |
|---|---|---|---|---|
| openclaw/openclaw | 396,304 | MIT | 2026-12-16 | "The AI that really does things" — runs on your devices, answers on the channels you already use (Telegram/Discord/WhatsApp/Signal/Slack/email), render live Canvas, scheduled automations with delivery |
| NousResearch/hermes-agent | 273,446 | MIT(README)/NOASSERTION | 2026-12-16 | Self-improving agent: cron scheduler, Telegram/Discord/Slack/WhatsApp/Signal, memory, subagents, 6 terminal backends (local/Docker/SSH/Modal/Daytona/Vercel), skills from experience |
| tintinweb/pi-schedule-prompt | 131 | MIT | 2026-11-16 | Pi's heartbeat: the agent self-schedules future prompts (cron / interval / one-shot / idle-triggered), per-job model, job stats, auto-cleanup. **Limitation: schedules only fire while a pi session is open in that directory — nothing is queued.** |
| mergisi/awesome-openclaw-agents | 4,110 | MIT | 2026-11-04 | 197 production-ready OpenClaw agent templates (SOUL.md configs) across 24 categories, incl. recruiter/resume-screening/interview-scheduling |
| EricTechPro/cron-job-maker | 1 | MIT | 2026-06-28 | Portable skill that turns a conversation into a cron/crawl job package (Hermes/OpenClaw/Claude-style, Discord-first, Telegram-compatible) |
| NousResearch + Microsoft | — | — | 2026-06 | **Microsoft Scout** (Jun 2026) is built on OpenClaw open-source tech — the OS "always-on personal agent" is now a vendor product too |
| mscitaliano/openclaw → runanywhere/awesome-openclaw | — | — | — | Large ecosystem of channel plugins |

### How people actually use them for job hunting (first-hand)
- r/hermesagent (Apr 2026, score 43): users run overnight cron jobs to surface jobs matching their résumé; OpenClaw's strength cited as *heartbeat-driven proactivity*; Hermes cited for persistent context.
- OpenClaw cron is the standard: `openclaw cron add --name "..." --cron "0 9 * * 1" --tz "Asia/Kolkata" --session isolated --announce` — **timezone-aware, isolated session, announce to a chat channel**. Common mistakes per practitioner blogs: wrong cron syntax, forgetting `--announce`, over-scheduling, not handling failures. `--announce` vs `--no-deliver` decides whether output lands in the chat.
- **Heartbeat vs cron**: OpenClaw heartbeats run in the main session at a regular interval (default **every 30 min**, one cadence per agent since 2.0); cron jobs are isolated sessions with self-contained prompts. Rule of thumb: heartbeat = "check state and act if something changed"; cron = "run this task on schedule". Cost control matters — heartbeats consume tokens on every tick.
- Hermes cron: natural-language schedules ("every morning at 9am, check Hacker News and send me a summary on Telegram"), unified `cronjob_manage` tool, pre-dispatch validation (does the provider API key resolve? does the job's config produce a successful run?), cron jobs run in fresh sessions with no memory of the chat, so prompts must be self-contained.
- Telegram as the delivery channel is the de facto choice (daily briefing tutorials for both OpenClaw and Hermes; multi-bot setups where a coordinator delegates to a specialist in a private group with mention gating).
- pi's own extension (pi-schedule-prompt) gives the same thing inside Pi, and the local pattern we already use (background tasks + alerts.py/MCP push) is the analogue.

### Distinctive ideas worth borrowing
1. **Timezone-aware isolated cron jobs that deliver to Telegram** — the canonical shape for a career agent: one job per cadence (morning digest, evening follow-up sweep, weekly review), each `--session isolated` with a self-contained prompt, `--announce` to your Telegram.
2. **Heartbeat as "state-change" trigger**: the agent wakes, diffs the world against last-known state, and only acts on deltas (new postings, new recruiter mail, follow-ups due). Cheaper and less noisy than polling on a fixed timer — this is also the pattern already implemented locally (alerts.py state DB + ResourceUpdated push).
3. **Isolated sessions + self-contained prompts** (Hermes) — a cron prompt must carry all context it needs; the durable context lives in files/DB, not in the prompt. This is a design rule we should adopt.
4. **Pre-dispatch validation** (Hermes cron): verify the job's config can succeed before scheduling (credentials, target URLs, rate limits).
5. **Two-tier delivery**: Telegram for *decisions needing you* ("3 roles fit; 2 need a reply today"), a file/dashboard for *bulk* (all scanned jobs). Don't push 50 items to a chat.
6. **Durable, local-first state** (SQLite + plain files) so the agent is restartable, auditable, and portable — freehire's append-only ledger and until-hired's plain-CSV tracker are the models.
7. **Model pinning per job** (pi-schedule-prompt per-job model) — run the cheap model for scanning/dedup, the strong model for drafting only top-N items. Directly applicable to our existing tier rules.

### Risks
- **Token burn**: heartbeat every 30 min × 24h = 48 wakeups/day. Use event-driven diffing (see #2) rather than raw polling; pin a cheap model for the scan tier.
- **Telegram bot = a remote control on your job search**: put a hard cap on what the bot may send on its own and require explicit approval for anything outbound (applications, messages, calls to recruiters).
- **Secrets**: the agent holds Gmail/LinkedIn tokens; keep them in the OS keychain / env, never in the repo or the prompt; the OpenClaw gateway process should be the only holder.
- **Session-queue fragility** (pi-schedule-prompt): schedules don't fire if no session is open — a career agent that silently stops is dangerous; add a liveness check ("did today's 9am digest actually run?") and a dead-man's-switch that notifies on the *absence* of a run.
- **Bot policy bans**: Telegram bots that mass-message users get banned; keep it 1:1 with yourself.
- Third-party agent frameworks move fast and have had real outages (OpenClaw 2026.2.19 Telegram polling bug) — pin versions and keep the state portable.

### Numbers
- OpenClaw default heartbeat: **every 30 minutes**; cron delivery options `--announce` / `--no-deliver`; timezone flag `--tz Asia/Kolkata` matters for IST users.
- Hermes cron: pre-dispatch validation; jobs run in fresh sessions without chat memory.
- pi-schedule-prompt: only fires while a pi session is open in the directory (nothing is queued) — so an external supervisor (launchd/cron) is needed for real durability on macOS.
- Practical cadences for a career agent (my recommendation, informed by the above): daily 08:30 IST digest; daily 19:00 follow-up sweep (email triage + drafts); Monday 09:00 weekly funnel review; Sunday 21:00 network-nurture batch; per-event triggers for recruiter mail (instead of polling the inbox).

## 9. India-specific notes (and a time-sensitive alert)

### Time-sensitive: LinkedIn connections export changes on 20 December 2026 (4 days away)
Per LinkedIn's own Help Center (Download your data): **from 20 Dec 2026 the connections export drops connections' email addresses, current company and title.** You keep only name, profile URL and date connected. Invitations and Messages are separate export categories (no accept rates, no outreach history either way).
⇒ **Design consequence:** any contact-intelligence feature must stop relying on the LinkedIn CSV for company/title/email. Capture company/title **at the moment of interaction** (when you message someone, when you note them in your CRM) — the "capture-at-contact-time, never re-scrape later" rule becomes mandatory in ~4 days. Export your current connections CSV *before* Dec 20 and snapshot company/title into your own store.

### India OSS projects (live metadata 2026-12-16)
| repo | stars | lic | pushed | what |
|---|---|---|---|---|
| ramlanjekar/JobHunting | 12 | MIT | 2026-12-14 | Local job search: 100+ company boards + Naukri + LinkedIn + Indeed, filters out jobs you can't take, ranks by fit with Claude |
| Manishmaurya89/india-ai-job-search | 0 | MIT | 2026-10-20 | Indian-market assistant: **notice-period and CTC checks**, fresher resumes, recruiter note / cover letter, ATS-style PDF check, interview prep |
| ronitgupta43-ops/country-skills | 8 | MIT | 2026-11-30 | Country-by-country agent skills (taxes, investing, crypto tax, resumes, interviews) — the localisation pattern worth copying |
| PiyushRaj07/NaukriAgent | 0 | none | 2026-08-30 | Natural-language Naukri search + job details by Job ID (Playwright, authenticated browser session) |
| ronitgupta43-ops/country-skills | 8 | MIT | 2026-11-30 | see above |
- India-specific gaps in OSS: **notice-period vs offer-date feasibility**, **CTC structure parsing**, **Indian employer review noise (AmbitionBox gaming)**, **Naukri profile hygiene (recruiter search filters)** — the first two are the most valuable and least served.
- Freelance/India specifics: GST on export of services (0% under LUT, need FIRC/eFIRC for foreign receipts), global payouts via Upwork/Fiverr/PayPal/Wise, 30% tax slab on foreign freelance income above the basic exemption, and the platform-fee drag (Upwork 10% + Connects, Fiverr 20%). First-hand Indian freelancer reports also stress that platform TOS churn (r/Upwork threads "Is this the end of Upwork?" and "First they squeezed freelancers dry. Now they're coming after the clients too.", 2026) is the bigger risk than any bot.

### India market context (2026)
- White-collar hiring at a three-year high; unemployment 5.1% (PLFS); Naukri JobSpeak +9% YoY for FY26 (caakhilesh.in, Sep 2026).
- **Remote is shrinking**: share of fully-in-office postings rose 65% (Q4 2025) → 85% (Q3 2026) per Robert Half's proprietary analysis; 36% of employers increased required on-site days. ⇒ for India-first, the "remote" promise in global job ads is often not real; the agent should check location policy explicitly (career-ops' work-auth signal is the template).
- Indian tech layoffs ≥18,000 jobs Jan–Nov 2026 (Business Today, Dec 2026); ServiceNow cuts Nov 2026; TCS/Oracle/Infosys among trackers.

## 10. Feature checklist (deduplicated one-liners — every capability found)

**Freelancing**
- Discover gigs across Upwork/Freelancer/Contra/Fiverr/Malt/Toptal/Braintrust + AI-expert platforms (Mercor/Alignerr/Outlier/DataAnnotation/Handshake) with fee-, Connect- and payout-aware ranking.
- Match gigs to a proven skill/profile vector; reject jobs the user cannot take (visa, timezone, notice).
- Auto-draft a tailored proposal from the client brief + the user's proof-point store, in the user's voice.
- Manage Connects budget and bid volume; track per-bid reply rate; learn which clients/spend tiers reply.
- Generate/manage contracts, proposals, invoices, time tracking, client portal; GST/LUT-aware invoicing for India export-of-services.
- Keep a proposals/invoices/contracts template kit (skill-pack form, MIT).
- Track platform-fee drag and net-in-hand per contract.
- Detect gigs that violate platform ToS (auto-apply bans, spam, off-platform payment) and refuse them.
- Cold-outreach generator for freelance direct clients (email finder + verification).

**Networking & referrals**
- Maintain a personal CRM (PRM) of people: interactions, reminders, last contact, relationship strength, keep-warm state.
- Derive contact history automatically from email/notes instead of manual logging.
- Build a who-knows-who graph and compute warm-intro paths (named chain, degrees of separation) to a target company/person.
- Cluster contacts at a target company (hiring manager, recruiter, team peer, alumni) and rank by tie strength.
- Find alumni and past employees at a target company (LinkedIn export, company pages, GitHub/press).
- Generate referral asks that pre-answer the work (role, fit, company, what-to-say, paste-ready summary, graceful no).
- Sequence reach-out → apply → follow-up with the req ID.
- Draft first-touch LinkedIn messages within the account's character limit, tuned per contact type.
- Multi-channel outreach: LinkedIn connect + message, email to recruiter, email to hiring manager, WhatsApp (India).
- Safe-volume governor: daily/weekly caps, warm-up ramp, acceptance-rate monitoring, action cooldown.
- Deliverability hygiene: SPF/DKIM/DMARC check, plain-text, unsubscribe-safe, domain warmup awareness.
- Find-and-verify emails by domain + pattern (self-hosted Hunter-like), with "seen on date" provenance.
- Nurture loop: congratulate/mention/introduce-third-person touches instead of "just checking in".
- Shared/portable contact data (LinkedIn export import, own format), protected against the Dec-20-2026 LinkedIn export change.

**Email & scheduling**
- Triage inbox into job-specific classes (recruiter-scrutiny, recruiter-interested, scheduling, referral, assessment, offer, rejection, noise).
- Draft replies in the user's voice; classify employer replies into tracker updates; flag prompt-injection content as signal, never obey.
- Detect "auto-confirmation/no action needed" mail and close the loop without a reply.
- Read free/busy across calendars; propose interview slots in IST + candidate-local timezone; confirm only with approval.
- Write the confirmed slot, prep pack and reminders into the tracker.
- Handle no-shows, reschedules and interview-loop detection.
- Reply-tracking, follow-up cadence calculator and seeded reminders; skip cold threads (8.7% reply) and prioritize warm ones (26–30%).
- Meeting-notes → interview debrief → story bank update.

**Tracking & pipeline**
- Tracker as plain files/CSV/SQLite the user owns; append-only event ledger with evidence for every state change.
- Stage model: discovered → applied → screen → interview rounds → offer → closed, plus rejected/withdrawn.
- Recruiter CRM inside the tracker (contacts, threads, req IDs).
- Interview rounds tracker with dates, panel, prep notes, feedback.
- Kanban + funnel + Sankey analytics; per-source and per-score yield analysis.
- Reminders: follow-ups due, thank-you notes, offer expiry, notice-period start conflicts.
- Blacklist / company-quality list built from own outcomes.
- Job alert ingestion from boards with dedupe, liveness check, repost detection.
- PDF/ATS self-test: parse the generated PDF with a text extractor and check readability; single-column, plain, no images of text.

**Company intelligence**
- Per-company intel file: AI strategy, recent moves, engineering culture, funding/health, layoff signals, interview angle, red flags.
- Crowdsourced employer registry (PR-reviewed "who's hiring" map) — shared, keyless public API.
- Funding/layoff/headcount signals (layoffs.fyi, MCA/EPFO, news) with sources and dates.
- Culture/review aggregation across Glassdoor/AmbitionBox/Blind/Reddit with recency, verification and anti-gaming weighting.
- Salary benchmarking by triangulating ≥3 sources (levels.fyi, 6figr, Glassdoor, AmbitionBox) showing n and percentile bands.
- Indian offer parser: CTC → fixed vs variable, in-hand/month, PF/gratuity/HRA/NPS, ESOP haircut, joining/retention bonus, notice & clawback, 50%-allowance-rule flag.
- Negotiation assistant: range from market band + evidence, scripts, counter 15–20% (mid) / 20–30% (senior).
- Posting-legitimacy check (still open? repost?) and work-authorization/sponsorship hard-blocker flag.
- Post-interview red-flag detection from real transcripts (not mocks).
- Notice-period feasibility check vs offer date (India-specific).
- Remote/office policy check (Robert Half: fully-in-office postings 65%→85%).

**Writing that doesn't read as AI**
- Voice DNA per user derived from their own writing; enforced on every draft.
- Style-transfer from a user sample set (clustering + LLM analysis of emails/LinkedIn posts).
- Nine-lever anti-slop rulebook (perplexity injection, burstiness, hedge surgery, flattening, specificity, voice, transition removal, punctuation normalization, RLHF strip).
- AI-tell scorer (ai-check style: 9 signal categories, evidence-quoted flags, verdict, confidence, AI-edited fraction).
- 50-point quality gate (directness, rhythm, trust, authenticity, density) with revise-below-threshold.
- Fact ledger / story bank with provenance; refuse to use a number not in the ledger; "never claim" list.
- ATS-format guardrails (single column, standard headings, no text in images, PDF/DOCX).
- Honest disclosure: don't promise detector-proof; optimize for human specificity.

**Onboarding/coaching**
- Goal-discovery interview (MI-style, specification over evaluation) producing verified facts, unverified claims, never-claim list, and consent/automation preferences per platform.
- Career-goal definition (comp, role, domain, location, visa, timeline).
- Skill-gap analysis derived from real postings + interview debriefs, not a generic taxonomy.
- Proof-project recommendations that feed back into the story bank.
- Mock interview engine (voice-first, multilingual, adaptive, scored) + real-debrief loop.
- Interview prep plans per company/role; company-specific question banks.
- Story bank (STAR+Reflection), 5–10 master stories adaptable across behavioural questions.
- Positioning: "the angle your profile should take" for each company.
- Weekly review / coaching rhythm: market map update, gap report, funnel diagnosis, what to stop doing.

**Durable agent infrastructure**
- Heartbeat/cron scheduler with timezone (IST), isolated sessions, self-contained prompts, delivery to Telegram.
- Event-driven diffing instead of blind polling; cheap-model scan tier, strong-model drafting tier.
- Dead-man's switch: notify on the *absence* of an expected run (pi-schedule-prompt's sessions must be open).
- Pre-dispatch validation (credentials resolve, target reachable, rate limits).
- Local-first durable state (SQLite + plain files), restartable, auditable, portable.
- Two-tier delivery: decisions to chat, bulk to a file/dashboard.
- Hard approval gates on anything outbound (send mail, submit application, message a person).
- Secret hygiene (keychain/env only, never in repo or prompt).
- Version pinning + fallback for agent frameworks (OpenClaw/Hermes have had real outages).
- Multi-bot/handoff pattern (coordinator + specialists in a private group with mention gating).

## 11. What would push the field forward (things nobody does well)

1. **A single verified "evidence ledger" as the one substrate.** Nearly every project has a piece of this (career-ops story provenance, until-hired facts/never-claim, ResumeForge fact ledger, open-hunter "seen on" dates, job-seeker local DB) — but no shared, portable, signed *evidence graph* that ties every claim you make (in a CV bullet, a proposal, a referral ask, an interview answer, an offer claim) to a source artefact and a date. That single substrate would make every downstream feature (tailoring, outreach, negotiation, coaching) trustworthy and auditable. **Build this first.**
2. **Warm-path graph + referral economics as a first-class feature.** The whole market does "find contacts" (contacto). Nobody computes *path value* (probability × path length × relationship strength × role relevance × expected response) and tells you which 5 intros to make this week, and measures whether they worked. There is no public dataset of referral-outcome rates; building one (anonymized, opt-in) would be a real contribution.
3. **India-aware compensation parsing.** Every OSS career tool is US/TC-total-comp-shaped. A correct Indian CTC→in-hand parser (basic/HRA/special, PF under the ₹25k ceiling, gratuity 4.81%, the 50%-allowance rule, EPF wage ceiling change, new-regime ₹75k standard deduction + ₹12.75L rebate, notice-period economics, ESOP/retention/joining bonus, variable-pay haircut) attached to *every* offer letter is an uncontested gap — and it is the single most valuable thing an agent can do for an Indian job seeker deciding between two offers.
4. **A job-search "physics" model, not a list of numbers.** Every tracker counts; almost none *learns*. Nobody builds a per-user model that estimates your interview probability from application features (fit score, referral, company, channel, time-of-day, resume-vs-role overlap, your historical reply rate) and updates it Bayesian-style after every outcome, then tells you where to spend next week's applications. With ~40 applications needed to estimate a 2–3% conversion, a good model is worth more than a better scraper.
5. **Culture/review de-gaming.** AmbitionBox/Glassdoor review data is being gamed in India at scale (r/developersIndia: rating 3.4→4.5 in 6 months via deleted negatives + fake 5-stars). No OSS project detects this. A review-credibility scorer (velocity of rating changes, reviewer-graph analysis, response-rate anomalies, new-reviewer bursts) would be genuinely useful and is a real research problem.
6. **Post-offer/post-interview intelligence.** career-ops' `interview-redflag` (analyse the *interviewer's own behaviour* from real transcripts) is the most novel idea in the ecosystem and deserves a whole product: interviewer-question-type profiling, red flags, and a per-company "interview culture" database.
7. **India-first channels nobody automates.** Naukri profile hygiene (recruiter search filters, keywords, update cadence), WhatsApp recruiter chats, India-specific portals, referral norms in Indian IT (re-referrals, notice-period & buyout politics, the "who referred you" question), and Tier-2/Tier-3 city salary reality. Every OSS project is Naukri-ignore-at-best.
8. **Freelance as a *first-class* leg with proper economics.** Almost no project treats freelancing as a parallel funnel with its own reply-rate model, Connects ROI, platform fee drag, GST/LUT handling, and a portfolio built from the same evidence ledger. India's export-of-services GST treatment (0% under LUT with FIRC) is a concrete, underserved product feature.
9. **Shared, community-owned company + posting registries with reputation.** career-ops' "Map" and freehire's registry point at it, but there's no *quality-weighted* shared base: employers earn reputation by having accurate, live postings and good candidate outcomes; candidates can see the reputation score; recruiters get a "candidate verified" signal. That would let every agent in the ecosystem share cost — and it sidesteps scraping entirely.
10. **A durable "absence" signal.** Everyone monitors what arrived; nobody monitors what *should* have arrived and didn't — the missed 9am digest, the recruiter email that was never answered, the referral that went cold, the interview that never got confirmed. A job search is defined as much by silence as by signal, and no agent treats silence as a first-class event.
11. **Voice-matched *interview* behaviour, not just written prose.** Voice DNA exists for written drafts; nobody has a spoken-voice model for phone/video interviews (filler rate, "I would say", pace, hedging) or for the recruiter-facing call. With more interviews moving to video/phone in India, this is a differentiator.
12. **Honest, calibrated expectations as a product feature.** The numbers in this report disagree wildly (7.45% vs 27.7% proposal reply; 2–3% vs 13% application-to-interview; levels.fyi ₹30.5L median vs 6figr ₹18L median). No tool tells the user "here is the range for your profile, here is the n behind each number, here is what this number is *not*". A product that ships calibrated ranges + sample sizes + source dates would be more useful than any single better estimate.

## 12. Verification status & caveats (read before quoting any number)

- **Star counts / licenses / last-push dates**: fetched live from api.github.com on 2026-12-16 unless marked otherwise; the core API rate-limited mid-session so a few repos were resolved via the search API (same data). Repos whose repo endpoint 404'd during the session (`sofNxt/freelance-copilot`, `M-irfankhalid/freelance-copilot`, `opengigs/open-gigs`, `jopins/open-sauced`, `fbuchner/meerkat-crm`, `Donvink/swiss-job-hunter`, `andrew-shwetzer/career-ops-plugin-...`, `Busineessfree/open-company-datasets`) **could not be confirmed** — some of those are likely SEO-invented or renamed repos; do not link them without re-checking.
- **Vendor numbers** (AI-detection %, "65–70% of Bengaluru resumes are AI-generated", proposal reply rates, cold-email benchmarks, referral interview rates, negotiation uplift %, salary data site medians) are marketing/survey claims from identifiable commercial sources. They are labelled as such inline. Prefer Reddit/HN first-hand reports and the ATS-dataset framings when they conflict.
- **Official numbers** (Upwork ToS text, LinkedIn Help on InMail credits = 50/mo for Sales Nav Core with credit-back on reply, LinkedIn Help on the 20-Dec-2026 export change, ATS market share from Jobscan via ats-screener, career-ops' own cadence config 7/3/1 days) were read from primary sources.
- **First-hand Reddit threads** used: r/Upwork (platform squeeze, 2026), r/jobsearchhacks (referral template + apply-then-refer ordering, 2026), r/womenintech (cold-DM response ≈ 0, Jun 2026), r/csMajors (10% cold referral DM expectation, 2021), r/developersIndia (AmbitionBox review gaming, score 331), r/linkedin (restriction megathreads, false-positive automation flags, ~9h restoration after ID verification), r/bangalore (salary reality vs hype), r/humanresources (levels.fyi normalization criticism), r/cscareerquestionsEU (levels.fyi unrealism), r/hermesagent (overnight cron job-hunting use).
- **Not covered / thin**: Toptal screening acceptance rates (only anecdotal first-hand, 2022-era), Fiverr/Contra/Malt specifics (mostly affiliate blogs), GraphQL-linkedin scrapers (known ToS risk, not benchmarked), paid intelligence tools (SignalHire, ContactOut, Cognism) — deliberately excluded from deep analysis but they define the commercial ceiling.
