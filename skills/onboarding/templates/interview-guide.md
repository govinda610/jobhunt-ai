# Interview guide (one item at a time)

Use with `profile/onboarding.md`. For each item: read its section, check the files, ask one question (or one short
thread), wait, save the answer to the file named, reflect it back in one line, then update the checklist. Skip any
question the files already answer, and say what you found instead. Never send these questions as a list.

## How to counsel (items 3, 4, 5, 10, 17)
Adapted from Eklavya's onboarding (the goals and competency-map stages). When the person knows what they want, take it
as given: capture it, do not over-counsel.
- Grill vague answers: what do they do now, what do they want to be doing, which roles, which tier of employer.
- Ask the outcome they want (pay, field, title, mastery, a move abroad) and the constraints (money, time, family, a
  deadline).
- Offer 2-3 concrete options. Each gets its reason and one clear recommendation: "Given X, I would start with Y because
  Z; W matters too but can wait." Show a path they have not considered: an adjacent title, a stepping stone, freelance
  on the side, another city or country.
- Research before you advise. `ws jobs "ROLE" --days 30 -n 50` shows what employers post; `ws jobs --url URL` on two or
  three postings shows what the role requires. Ground the options in that, not in memory.
- Help them rank what to do first. Let them choose. Recommend; do not impose.
- Claims are claims. "I use X at work" is not proof of depth: ask for one concrete example and follow up once (the
  pipeline, the decision, the number).
- Do not push when there is no target yet. Say you will revisit it once they have one.
- Dates: never invent a deadline. Work every date out from today's date in the session context, write it as YYYY-MM-DD
  and say the full date back to them.

## 1. Sources in hand
Inventory first: `ls profile/sources people/linkedin-export vault` and `jh status --json`. Say what exists in one line.
Ask only for what is missing:
- A resume or CV that is not in `profile/sources/` (search Drive as the onboarding skill's step 1 shows).
- The LinkedIn data export (Settings > Data privacy > Get a copy of your data), only if none exists. Since 20 Dec 2026
  the Connections export lacks company, title and email, so messages, applications and saved jobs matter more.
- A portfolio or public project link, and two or three pieces of their writing.
Build the master CV only from these files. Ask about each conflict, one at a time.

## 2. Sign-ins
Which of these do you use: LinkedIn, Naukri, Indeed, Instahyre, Wellfound, Hirist, Glassdoor? Then check each one (skill
step 2). Never ask for a password in chat.

## 3. Where they are and where they are going
- Current role, years in the field, what they are strongest at (with proof), what they want to stop doing.
- What a great day at work looks like, and a bad one.
- Vision in 1, 3, 5 and 10 years, one sentence each. Save to `profile/profile.md` under "Vision".
- Which outcome matters most: pay, field, title, mastery, a move abroad. Then counsel (above). Goals go to
  `profile/strategy.md` (strategy skill, step 1), each marked must, want or nice.

## 4. Target roles and dream roles
- Which roles are you going for? Which would be a dream, even if out of reach?
- Propose adjacent titles that employers use for the same work, for example for an ML scientist: ML or AI architect,
  applied scientist, research engineer, forward-deployed engineer, AI solutions architect. Ask which to keep. Never
  add a title silently.
- Save to `[search].roles` in `profile/preferences.toml`. Save each family's words to `profile/synonyms.toml` as
  `groups = [["canonical", "alias"], ...]`, then run `jh score --all`.

## 5. Companies
- Which companies do you want to work at, including dream ones? Which do you admire, for any reason?
- Which tiers interest you: frontier labs, big tech, AI startups, GCCs, quant? For a tier, propose named companies and
  take a yes or no on each.
- For each company: `jh company add "NAME" --tier target --type TYPE --careers-url URL --ats ATS --slug SLUG --notes "why"`
  (TYPE: product, GCC, services, consultancy or startup). Then check its own board now:
  `ws jobs "ROLE" --company "NAME"` (add `--in "CITY"` when a city is named). Show the count and the three closest titles.
  Register the board: `jh source add NAME-board --kind company --company "NAME" --query "ROLE"`, then
  `jh source test NAME-board`.
- Read two or three of their postings in full (`ws jobs --url URL`) and list what they ask for against the master CV.
  The gaps go to the tailor skill.

## 6. Industries and employer types
Which industries and employer types do you want? Which do you avoid? Save to `profile/profile.md` under "Industries and
employer types". Avoided types that should exclude a job also go to `dealbreakers` (item 9).

## 7. Places, relocation, visa, time zone
Which cities and countries? Would you work remote? Would you relocate, and on what conditions? What is your visa or
work-authorisation status? Which time zone are you in?
Save `locations`, `countries`, `remote_ok` and `timezone` in `profile/preferences.toml`. Relocation and visa answers go to
`answers.toml`. Do not research visa or relocation rules before they answer. Then run the sources skill's coverage step
for the countries they named.

## 8. Pay, notice, timeline
- Current pay: read `vault/employment/` and `pay/history.md` and say the figures back: "Your last CTC was X in Y; is that
  right?" If `pay/history.md` is missing, build it first (onboarding skill, step 5a). Confirm; never ask what a document
  already shows.
- Floor and target. In India, annual CTC; abroad, in the local currency, net or gross as they say.
- Notice period, and whether a buyout is possible.
- Timeline and urgency: weeks, months, or not looking yet.
Save `comp_floor` and `comp_currency` in preferences, the notice period in `answers.toml`, the timeline in `profile/profile.md`.
For a take-home comparison: `jh comp --fixed N --json` (annual INR, including employer PF and gratuity).

## 9. Dealbreakers, enjoyment, dislikes
What would rule a job out, whatever its pay? Save those words to `[search].dealbreakers`. What do you enjoy at work, and
what do you avoid? Save to `profile/profile.md`.

## 10. Freelance
- Do you want freelance work: none, side work, or a full practice? How many hours a week?
- Which skills would you sell? What is the lowest day rate you would accept? Which platforms do you have, or want?
Save `Freelance appetite:` and `Hours per week:` in `profile/profile.md`, and the `[freelance]` table in preferences. If the
answer is none, the item is done. Otherwise run the freelance skill's Setup steps.

## 11. Standing answers for forms
If `profile/answers.linkedin.toml` exists, show the differences from `answers.toml` and merge on a yes. Otherwise start from
the template. Read each line back and confirm it. Self-identification answers only if the person writes them.

## 12. Voice
Read 15-20 real replies from sent mail (onboarding skill, step 9). Show three sentences written in the draft voice and ask:
"Do these sound like you?" Save patterns only to `profile/voice.md`.

## 13. Resume layout
Ask for the source of the resume design they like (HTML, or LaTeX: Overleaf, Menu, Download, Source). Turn it into
a template the way the tailor skill says ("A design the person sends"), with their content in `profile/resume/`.
With no source, show the gallery (`jh resume templates`, tailor skill "Gallery") and render their content into the
two or three they like. Save the choice in `[resume]` of `profile/preferences.toml`; the original files go to
`profile/sources/`.

## 14. People
Who in your network would you ask for a referral, and for what? Which recruiters would you like to hear from again?
Load the people skill. Use `jh contact path JOB_ID` once there are jobs to show.

## 15. Presence
Shall I review your LinkedIn and Naukri profiles and propose changes? Each change needs your yes (presence skill). Add the
daily Naukri refresh only on a yes.

## 16. Modes, caps and buttons
- Your Telegram approver id: ask for it; never guess it. Save as `approvers = ["telegram:ID"]`.
- Each kind of action (apply, email, message, connect, proposal, follow-up, profile edit) stays on `ask` unless they say
  `auto`. Keep the default caps in `[caps]`?
- Test: one proposal (`jh act propose --kind profile_edit --target "test:buttons" --summary "Button test: nothing is changed
  or sent"`), the inline buttons from AGENTS rule 2, and a tap. Then `jh act approve ID --by WHO`, `jh act start ID` and `jh act done ID`.

## 17. Strategy
Want a strategy session now, to choose the targets? If yes, the strategy skill. If no, `skipped: reason`.

## 18. Calibration
Only after the first scan has run (`jh list --json` shows new jobs). Ask them to label 15-20 jobs: "good fit", "not for
me", or "not sure" (`jh label ID +1`, `jh label ID -1`, `jh label ID 0`). Then `jh score --all`, and tell them what changed in
the ranking. Until a scan has run, this item stays `todo`.
