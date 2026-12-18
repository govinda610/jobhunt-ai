# P6 spec: skill updates after the review (wave 3)

Edit the skills in `skills/` and `bot/AGENTS.career.md` to match the new `jh` and the decisions below. Keep every skill
short and concrete (`docs/skills-brief.md` rules still hold: every command must exist, check with `jh <cmd> --help` in a
temp workspace; capability first; no personal data). Frontmatter `description` stays a double-quoted string
(`tests/test_skills.py` must pass).

## Decisions to apply everywhere
1. **Approval is the person's click; then the bot acts.** After `jh act approve`, the bot performs the action itself:
   presses Send on a LinkedIn message or connection note, submits the form, sends the email. Remove every "hand off to
   the person to press Send". A hand-off is only for what a person must do: a captcha, a 2FA code, a login.
2. **Hand-off from a phone.** When a site needs the person, send a Telegram message with what to do and the link to
   view the bot's browser (`$HANDOFF_VIEW_URL` if set, else say "on the server's browser view"), with buttons
   `jh:handoff:<site>:done` / `...:skip`. Stop, continue on the click. Then stop automating that site for the day if it
   was a checkpoint or "unusual activity" page.
3. **Anonymous for bulk, signed-in only when needed.** Searches and scans use anonymous sources (`linkedin_guest`,
   Naukri's signed-out search, company boards). The signed-in browser is for things that need the account: messages,
   connection requests, applying, profile edits, the person's own feeds. Human pace on signed-in sites.
4. **The agent keeps its own knowledge current.** Add to `bot/AGENTS.career.md` a rule: when you see a missing
   abbreviation or spelling, add it to `profile/synonyms.toml` (`groups = [[...]]`) and run `jh score --all`; when two
   names are one company or one group (Walmart / Walmart Global Tech, PwC / PwC India), run
   `jh company link CHILD PARENT` (check `jh company suggest-groups` weekly); when a source is missing or broken, fix
   it (sources skill). Different arms of a group are different companies (own reviews, pay, roles) but referrals work
   across the group (`jh contact path` already ranks the whole group).
5. **Rejections don't block a company.** `jh act propose --kind apply` returns `history` (earlier applications in the
   group): mention it to the person ("you applied to X there in March, rejected") and carry on. Set
   `jh company set NAME cooldown_until=YYYY-MM-DD` only when the company documents a real reapply policy.

## Per skill
- `onboarding`: step for the LinkedIn archive: `jh import linkedin-archive people/linkedin-export --json` (after the
  person sends the zip on Telegram or drops it in the workspace; unzip into `people/linkedin-export/`), then use its
  `suggestions` for roles/locations, merge `profile/answers.linkedin.toml` into `answers.toml` (ask before
  overwriting), and run `jh company suggest-groups`. Files from the person arrive as Telegram attachments: no
  Downloads folder on the server. Naukri daily refresh: if the person has a Naukri profile, add the routine (see
  presence) after their yes.
- `presence`: **Naukri daily refresh**: once a day, open the person's Naukri profile in the signed-in browser and re-save
  one section unchanged (headline or resume headline) so the profile shows as updated today; propose kind
  `profile_refresh` (mode `auto` by default; it changes no content); routine:
  `pots routine add naukri-refresh --cron "15 9 * * *" --note "Naukri daily refresh (presence skill)."`.
- `people`: decision 1 (bot presses Send after approval), decision 3; recruiters found by `jh import linkedin-archive`
  and `jh alerts --json` (`recruiters`) feed the recruiter list; LinkedIn people search only signed-in, human pace.
- `apply`: decision 1 and 2; **answers**: a question is answered from `answers.toml` by matching its text (regex or
  keywords: borrow the question-pattern -> answer -> field-type mapping idea from GodsScion/Auto_job_applier_linkedIn:
  read its config docs with `ws fetch`, don't install it) and unknown questions go to the person once, then are saved
  to `answers.toml`. Before submitting, a parse check: `jh pdfcheck` plus "would an ATS read this" (one column, text
  layer, standard headings; borrow the checks list from sunnypatell/ats-screener's README via `ws fetch`).
- `tailor`: keyword gap report: extract the posting's required skills and phrases, compare to the master CV
  (canonical forms: `jh/synonyms.py` groups, i.e. the same words the scorer uses), list gaps honestly; borrow the
  JD-keyword idea from srbhr/Resume-Matcher (read its docs, don't install).
- `discover`: company groups (`jh company group`, `suggest-groups`, `link`), synonyms upkeep, the `history` field,
  anonymous sources first.
- `sources`: `linkedin_guest` for scheduled LinkedIn searches; a "well-paying employers" set: add company sources for
  the person's target companies and top payers in their field and country (`jh source add NAME --kind company
  --company "NAME" --query "ROLE"`), tested with `jh source test`; email alerts are optional now (anonymous sources
  cover LinkedIn), keep `gmail-alerts` if mail arrives.
- `interview-offer`, `inbox`, `freelance`, `weekly-review`: decision 1; `weekly-review` also turns the person's job
  labels (+1/-1) into proposed changes to roles, skills, synonyms or weights (never silently).
- Borrow prompts where they are better than ours: read ai-job-search-dev/ai-job-search (its README and command
  prompts: evaluate a posting, tailor, interview prep) with `ws fetch` of the raw GitHub files; take ideas, not text
  verbatim, and keep our voice and rules.

## Output
List of skills changed with line counts, every command you were unsure of, and what you borrowed from which repo.
