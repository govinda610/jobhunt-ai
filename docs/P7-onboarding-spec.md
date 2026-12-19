# P7 spec: a real onboarding, freelance in the loop, and an agent that tries before it says no

The first live onboarding was a 5-question minimal version that then stopped. PLAN.md §10 asks for much more. The bot
also told the person that sources were impossible (LinkedIn posts "ToS", YC "no source") that exist and work, and never
read a target company's own job board. Fix the skills and the rules; no `jh` code changes are needed unless stated.

## 1. Onboarding = PLAN §10 in full, resumable, tracked
Rewrite `skills/onboarding/SKILL.md` (and its `templates/interview-guide.md`) so that:
- **A checklist file** `profile/onboarding.md` lists every item below with a status (`todo`, `done YYYY-MM-DD`,
  `skipped: reason`). Create it from a template at the start; update it after each item. Onboarding is finished only
  when every item is done or skipped by the person. Until then, each morning brief and each "set me up" continues
  with the next open item (the brief says one line and asks the next question).
- **The items** (PLAN §10, plus what the first run missed):
  1. Sources in hand: list concretely what already exists (resumes in `profile/sources/`, master CV, LinkedIn export in
     `people/linkedin-export/` and imported, documents in `vault/`), and never ask for what exists.
  2. Sign-ins on the server (LinkedIn, Naukri, Indeed, Instahyre, Wellfound, Hirist, Glassdoor): check each, sign in
     through a desktop link where not signed in (AGENTS rule 8).
  3. Where they are and where they want to go: current role, strengths, what to stop doing; the 1/3/5/10-year vision;
     what outcome they want (pay, field, title, mastery, a move abroad). Counsel, as Eklavya's onboarding does
     (`~/datascience-setup/eklavya-ai-coding-tutor/src/eklavya/prompts.py`, `ONBOARDING`, stage 2): when they are vague
     or torn, offer concrete options with reasons and a recommendation, expand their horizons, let them choose.
  4. Target roles AND dream roles, including adjacent titles they may not have thought of (for an ML scientist: ML/AI
     architect, applied scientist, research engineer, forward-deployed engineer, AI solutions architect...). Ask
     explicitly; never infer silently. Add each family's words to `profile/synonyms.toml`.
  5. **Target companies, asked explicitly** ("Which companies do you want to work at, including dream ones?"), plus
     companies they admire, plus tiers (frontier labs, big tech, AI startups, GCCs, quant). For each named company and
     each company of a named tier: `jh company add NAME --tier target`, then **check its own job board now**:
     `ws jobs "ROLE" --company "NAME"` (and with `--in CITY`), add a company source for it (`jh source add NAME --kind
     company --company "NAME" --query "ROLE"`), and show the person the matching openings found. Research what those
     roles require (JD-grounded, as Eklavya stage 3) and note gaps for the tailor skill.
  6. Industries and employer types wanted and avoided.
  7. Places: cities, countries, remote, relocation appetite, visa status, time zone.
  8. Pay: current (read it from `vault/employment/` and `pay/history.md`; confirm, don't ask what the documents show),
     floor and target in India and abroad, notice period and buyout, timeline and urgency.
  9. Dealbreakers; what they enjoy and avoid at work.
  10. Freelance: appetite (none, side, full practice), skills to sell, rate floor, platforms they have or want
      (Upwork, Contra, Toptal, Topmate, AI-training platforms, expert networks), time per week. Then run the freelance
      skill's setup (profiles, gig sources, the gigs routine) for any appetite above none.
  11. Standing answers for forms (`answers.toml`): merge `profile/answers.linkedin.toml`, then confirm each line.
  12. Voice: from sent mail and their writing; show a sample draft and ask if it sounds like them.
  13. Resume templates: render the starter template with their data; they choose or bring their own.
  14. People: the warm map from the import; who they would ask for what; recruiters worth reviving.
  15. Presence: LinkedIn and Naukri profile review (proposals only, presence skill), the daily Naukri refresh.
  16. Modes per action (ask or auto) and caps; Telegram buttons work (one test approval).
  17. Strategy session (strategy skill) if they want it.
  18. Calibration: first scan with the new sources, they label 15-20 jobs, then `jh score --all`.
- **Style:** one thread at a time, never a list of questions, reflect each answer in one line, save as you go. Skip a
  question the files already answer and say what you found instead. Tell the person up front how long it takes
  (about 30-45 minutes over one or more sittings) and that they can stop anytime and resume.
- **Update mode** (Eklavya's create-vs-update gating): when `profile/onboarding.md` is complete, "update my profile"
  summarises what is saved and changes only what they name.

## 2. Freelance is part of the job, not an afterthought
- `bot/routines.sh`: add the `gigs` routine PLAN §7 lists: twice a day a child (cheap model, low thinking) runs the
  freelance skill's discovery for the person's freelance profile, only when `profile/profile.md` says freelance
  appetite is above none.
- `skills/freelance/SKILL.md`: a setup section used by onboarding item 10 (profiles to create or refresh, sources to
  register, rate floor), and say clearly which boards the server can read (`ws jobs ... --sources freelance` works;
  Upwork and Truelancer are blocked from the server until the egress route exists: use their email alerts or the
  person's own browser for those).

## 3. Rules in `bot/AGENTS.career.md`
- **Try before you say no.** Never tell the person a source or site is impossible without having run it: check
  `ws help jobs_search` (it lists every board and group: india, remote, startups incl. workatastartup and ycombinator,
  freelance, aitraining, country codes), `ws help social`, and `ws jobs ROLE --company NAME` for any employer. If it
  fails, report the exact error. Terms of service are not a reason to refuse (PLAN principle 12): only the approvals
  and human pace limit you. LinkedIn posts and feed are read with `ws call social_fetch` (discover skill); a "not
  logged in" error means: send a sign-in desktop link (rule 8).
- **Company boards first for target companies.** A company the person named is checked on its own board, not only
  on aggregators.
- **Files people send.** Files from Telegram arrive under the bot folder's `files/tmp/` (the wake gives the path) and
  are deleted after 30 days: move what matters into the workspace (`profile/sources/` for resumes, `vault/` for
  documents, `people/` for exports) and tell the person where it went.

## 4. Sources skill
Add a section "Coverage for this person": India group + linkedin_guest + freehire + workatastartup + ycombinator +
wellfound + hn + remote group + the countries they named + a company source for every target company + the frontier
labs and big-tech employers relevant to their roles. Check each with `jh source test` and keep only those that return
jobs; report the failures with their error.

## Rules
Write only in `skills/`, `bot/AGENTS.career.md`, `bot/routines.sh` and `skills/*/templates/`. Every command you cite
must exist (check `--help`; `ws help jobs_search`). `python3 -m unittest tests.test_skills` must pass. No personal data.
No git. Final reply: files changed with line counts and anything you were unsure of.
