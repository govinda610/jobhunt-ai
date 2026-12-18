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
`wsm-novnc@.service` reading `/etc/web-search-mcp/%i.env`, so `systemctl enable --now web-search-mcp@<person>` gives a
person their own server port, state, Chrome profile, CDP port and display, from the same checkout (one code version,
one update timer). Each person's bot sets `MCP_URL` to their instance. Files: `deploy/linux/*`, `deploy/linux/README.md`.

## W3. Seeing and handing over the browser from a phone
- `wsm-novnc@.service`: noVNC (websockify) for that person's display, listening only on the server's Tailscale address
  (env `VIEW_BIND`, e.g. `100.x.y.z:6080`), VNC password per person. Never on a public interface.
- Handoff from a phone: with `HANDOFF_MODE=return`, `browser(action="handoff")` does not wait on the local approval page;
  it returns at once with the message and `HANDOFF_VIEW_URL` (the noVNC link) so the calling agent asks its person on
  its own chat (Telegram) and continues after their reply. Default behaviour unchanged. Files: `browser_actions.py`,
  `hostenv.py` (only what this needs).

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
