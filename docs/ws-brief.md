# Brief for web-search-mcp (ws): what the career agent needs

The career agent (`jh` + skills, in this repo) uses `ws` for every web action. It runs on the Linux server, one bot per
person, each reached from a phone. These are the changes it needs in ws, in priority order. ws's own rules
(`.agent-brief.md` in the ws repo) apply: edit only the listed files, no new dependencies without vetting, live-test
every adapter, no restarts or commits by subagents.

## W1. Anonymous LinkedIn search for scheduled scans
`jobs_search` reads LinkedIn signed-in first, guest second (`jobs._layered`). Scheduled scans run many searches a day;
doing that on the person's account risks a restriction. Add a source name `linkedin_guest` that uses only
`jobs_stable.linkedin_guest_jobs` (the signed-in reader stays the default for `linkedin` when a person asks). Also
include `linkedin_guest` instead of `linkedin` in any group meant for unattended use if one exists. Files: `jobs.py`
(source map). Test: `ws jobs "machine learning engineer" --in Bangalore --sources linkedin_guest -n 5`.

## W2. One ws per person on one server (deployment only)
ws already reads `MCP_PORT`, `WEB_MCP_STATE_DIR`, `CHROME_CDP_URL`, `CHROME_PROFILE_DIR`, `DISPLAY`, and the `ws` CLI
reads `MCP_URL`. Add systemd template units `web-search-mcp@.service`, `wsm-chrome@.service`, `wsm-xvfb@.service`,
`wsm-vnc@.service` (x11vnc on that display, for the Pots desktop page) reading `/etc/web-search-mcp/%i.env`, so `systemctl enable --now web-search-mcp@<person>` gives a
person their own server port, state, Chrome profile, CDP port and display, from the same checkout (one code version,
one update timer). Each person's bot sets `MCP_URL` to their instance. Files: `deploy/linux/*`, `deploy/linux/README.md`.

## W3. Handing the browser to a person on a phone
Pots already gives each bot a **desktop page**: a one-time link that shows the bot's screen (noVNC, touch-friendly) on
the person's phone, through a Cloudflare tunnel or Tailscale. So no viewer of our own: each person's ws Chrome runs on
the display their bot's `screen` uses (x11vnc on that display). What ws needs: with `HANDOFF_MODE=return`,
`browser(action="handoff")` does not wait on the local approval page; it returns at once with the message, so the
calling agent sends its person the desktop page link on their chat and continues after they press Done. Default
behaviour unchanged. Files: `browser_actions.py`, `hostenv.py` (only what this needs).

## W4. Instahyre and Cutshort search
Both are gaps (only listed as aggregators in `jobs_company.py`). Use the same pattern as Naukri in
`jobs_stable.py`: open the signed-out search page in a disposable context and capture the JSON its own frontend
requests; parse rows into `jobs._job`. Add `instahyre` and `cutshort` to the `india` group. Files: `jobs_stable.py` or
a new `jobs_india4.py`, the source map in `jobs.py`.

## W5. freehire (github.com/strelov1/freehire) as a source, if it fits
Jobs crawled from company career pages, with an API/MCP. Check: keyless public API? India coverage (count of India
jobs for "machine learning")? Licence MIT. If keyless and useful, add source `freehire`; if it needs self-hosting, report
the footprint instead of adding it. Review its install scripts before running anything from it.

## W6. More company boards for well-paying employers in India
`jobs_companies.json` lacks many top payers in India (e.g. Google, Microsoft, Amazon, Meta, Apple, Uber, Atlassian,
Walmart Global Tech, Goldman Sachs, JPMorgan, Morgan Stanley, D. E. Shaw, Tower Research, Flipkart, PhonePe, Swiggy,
Zomato, Rippling, Intuit, LinkedIn, ServiceNow, Oracle, Qualcomm, Arista, Nutanix, Rubrik, Sprinklr, Postman, Zepto,
Dream11, Juspay, American Express, Visa, Media.net, Glean). Add the ones whose board ws can read (ATS + slug), verified
by `ws jobs --company NAME -n 3`.

## Later (not now)
- Replayable procedures (the FreeComputerUse pattern): after a browser task succeeds, save its steps per site and task;
  next time replay without the model and fall back to the agent only on a changed step.
- The learned-internal-API pattern (as done for Naukri) for further boards when a page-scrape is slow or brittle.

## W7. LinkedIn posts: hiring posts and the person's feed (signed-in, read-only)
Many jobs appear first as posts ("we're hiring an ML engineer, DM me / apply at <link> / send CV to <email>").
Add to `social_fetch` (file `social.py`, the `linkedin` reader, plus a helper module if it grows) two targets read in
the signed-in agent Chrome at human pace (scroll in steps with pauses of a few seconds; at most `num_results` posts;
open your own tab and close it; never click, react, comment or connect):
- a content search: `https://www.linkedin.com/search/results/content/?keywords=<words>&sortBy="date_posted"` with
  optional `datePosted="past-24h"|"past-week"` (the `window` argument: day -> past-24h, week -> past-week);
- the person's feed: `https://www.linkedin.com/feed/`.
One post per item, in this text shape (the agent reads it; no parsing contract beyond it):
```
- <post url> · <author name> · <author headline> · <author profile url> · <age, as shown> 
  <post text, whole, up to 1500 chars>
  links: <every outbound link in the post, de-tracked (lnkd.in links resolved when cheap, else kept)>
  emails: <every email address in the text>
```
Read the post's own permalink (`urn:li:activity:<id>` -> `https://www.linkedin.com/feed/update/urn:li:activity:<id>/`).
"...see more" text: expand by reading the full text from the DOM, not by clicking when avoidable. A checkpoint or
"unusual activity" page stops the read and returns that fact. Test live (read-only) with a search such as
`hiring machine learning engineer bangalore`, window day, 10 posts; report count and one sample (no personal data).

## W8. Replayable procedures (record once, replay without the model)
The agent repeats the same browser flows (applying on a site's form, Naukri's daily profile re-save, sending a
connection note). Pattern (as in FreeComputerUse, github.com/OthmaneBlial/FreeComputerUse: read its README and
procedure format with `ws fetch`; do not install it): save the steps of a flow that worked, replay them next time, and
hand back to the agent at the first step that no longer matches.
- **Recording.** Every action the agent runs through `browser` (open, click, type, select, press, upload, form,
  scroll-to-text, wait) is appended, per tab, to a short in-memory log with a **descriptor** of its element taken from
  the snapshot the ref came from: role, accessible name, the frame, and the index among elements with the same role and
  name; plus the page URL's host and path pattern. Typed text and chosen values are kept as values.
- `browser(action="procedure", value="save <name>", code='{"params": {"<value as typed>": "<param name>"}}')`: saves
  the current tab's log since its last `open` (or since `procedure start`) as `state/procedures/<name>.json`: steps,
  descriptors, and values where each value listed in `params` becomes `{{param}}`. `procedure start` marks a start.
- `browser(action="procedure", value="run <name>", code='{"<param>": "<value>", ...}')`: replays step by step on the
  current tab: find the element by descriptor in a fresh snapshot (role + name + index, same frame); act; wait for the
  page to settle; continue. At the first step whose element is not found (or whose page path differs), stop and return
  what ran, the step that failed with its descriptor, and the remaining steps, so the agent finishes by hand and saves
  the procedure again. Consequential steps go through the same `gate()` as manual actions (it is off with
  `BROWSER_CONFIRM=never`, where the caller's own approvals govern).
- `procedure list` and `procedure show <name>`.
- Procedures are per ws instance (per person). No secrets in them: a password field's value is never stored (the step
  is kept with the value `{{password}}`; replay uses the saved login, as `login` does).
- Tests with a local HTML page (served from a temp dir) covering: save with a param, replay with a new value, a missing
  element stops with the rest returned, a password is not stored.

## Findings from a full sweep run on the Oracle server (2026-12-19)
Of 56 job sources, most work from the server. Broken or blocked:
- Blocked by the server's datacenter IP: indeed (Cloudflare bot check), unstop (403), upwork (403), truelancer (429),
  and **silently** remoterocketship, seek, jobstreet (they return 0 jobs from the server, 5 from the Mac, no error).
- Broken everywhere (0 jobs on the Mac too for "machine learning engineer"): remoteok, remotive, jobicy.
- Company boards: Anthropic, OpenAI, Nvidia, Databricks, Scale AI, Cohere, Glean work. Not readable: Google (and
  DeepMind), Microsoft, Amazon, Meta, Apple, Uber, Atlassian (own careers sites); "Sarvam" does not match the
  "Sarvam AI" board (company names must match loosely: case, punctuation, "AI", "Inc", "Labs", "Technologies").

## W9. Make every board work from a datacenter server, and never fail silently
1. A source that meets a bot check, a 403/429, or an empty page where the Mac gets results must say so in its result
   line (`sources: seek: failed (blocked: bot check)`), never a bare 0. Detect the usual walls (Cloudflare "Just a
   moment", "Attention Required", PerimeterX, Akamai, captcha pages, HTTP 403/429).
2. Indeed: read it in a way that does not depend on the server's IP. JobSpy (github.com/speedyapply/JobSpy, MIT; read
   its `jobspy/indeed` code with ws fetch, do not install) reads Indeed through Indeed's own mobile GraphQL API and
   reports it works without proxies. Port that approach (no new dependency) as the first Indeed reader; keep the
   current ones as fallbacks.
3. remoteok, remotive, jobicy: find why they return nothing (endpoint change, filter bug) and fix them. Live-test with
   "machine learning engineer" and with "data".
4. remoterocketship, seek, jobstreet, unstop, upwork, truelancer: look for a reader that does not hit the wall (a public
   JSON/RSS/sitemap endpoint the site's own pages call, as done for Naukri and Instahyre). Where none exists, the
   egress route (EGRESS_PROXY) is the answer: say so in the report.
Files: the jobs_*.py modules involved, jobs.py only for wiring. Live tests from this Mac; I re-run them on the server.

## W10. Big employers' own careers sites, and loose company names
Add readers for the public search APIs of: Google careers (covers DeepMind roles listed there), Microsoft careers,
Amazon jobs (amazon.jobs search JSON), Apple jobs, Meta careers, Uber, Atlassian, and any of these Indian employers
whose board ws can't read yet: Flipkart, PhonePe, Swiggy, Zomato (Eternal), Razorpay, CRED, Meesho, Zepto, Ola
(Krutrim), Sarvam AI. Each must answer `ws jobs ROLE --company NAME [--in PLACE]` with that company's postings
(title, location, posted date when available, the posting URL). Company names match loosely (W9 list). Files: a new
`jobs_bigtech.py` and the company lookup in `jobs_company.py`; wiring in `jobs.py`.
