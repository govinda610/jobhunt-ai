---
name: strategy
description: "Brainstorm with the person what to aim for: the roles they fit best, the pay and the life they want, the kinds of companies and places that get them there, and the paths (direct move, stepping stone, upskilling, another city or country, freelance on the side). Use when the person asks what they should target, wants more pay or a different life, feels stuck, is unsure between options, at the end of onboarding, or when the weekly review shows targets that aren't working."
---
# Strategy: what to aim for, and why

## When
- The person asks "what should I target", "how do I get to X pay", "is Y realistic", "should I switch to Z".
- End of onboarding (after the minimal version), and whenever the weekly review shows few replies or interviews.
- Before changing `[search]` roles or companies in a big way.

## How to talk
One question at a time, in the chat. Reflect back what you heard in one line before the next question. Offer options
with evidence, never a single verdict; the person decides. Keep each message short; put long comparisons on a page
(a Pots page link) and send the link with the one-line takeaway.

## Steps
1. **What they want, in their words.** The goal behind the job: pay (number and by when), the work itself, the kind of
   team and company, place and remote, hours and travel, stability vs upside, learning, title, visa or a move abroad,
   family constraints. Ask what a great day and a bad day at work look like. Save to `profile/strategy.md` (section
   "Goals"), each with how firm it is (must, want, nice).
2. **What they bring.** From `profile/master_cv.md` and `profile/sources/`: strengths with proof, rare combinations
   (domain + skill), gaps. Ask what they enjoyed most and least. Save under "Assets".
3. **Options.** Draft 3-5 concrete targets, each a role family + company type + place, e.g. "Applied scientist at a
   product company in Bengaluru", "GenAI engineer at a global capability centre", "ML lead at a Series B startup",
   "remote role at a US startup", "freelance ML on the side". Include at least one stretch and one safe option.
4. **Evidence for each option** (cite numbers with their source):
   - demand: `ws jobs "ROLE" --in "CITY" --sources india,linkedin_guest,freehire --days 30 -n 50` (count, and which
     companies post most), and the person's own reply rates from `jh` (weekly-review queries) when they exist;
   - pay: `ws jobs "ROLE" --company "COMPANY" --salary` for 3-5 typical employers of that option (levels.fyi,
     AmbitionBox, with sample sizes); `jh comp --fixed N ...` to turn a CTC into monthly in-hand for comparison;
   - fit: what the postings ask for vs the master CV (must-haves met, gaps), using the tailor skill's keyword list;
   - life: remote share, hours and culture themes from `ws reviews employer "COMPANY"` and Reddit threads
     (`ws search "COMPANY work life balance site:reddit.com"`);
   - time to land: how many matching openings a week, and how strong the warm paths are (`jh contact list --company`).
5. **Paths.** For each option: the direct move, or the stepping stone (which role first, for how long), what to build
   or learn to close the top gap (a public artifact beats a certificate), and the network moves (who to talk to).
6. **Decide together.** Present the options side by side (a page for the table), recommend one primary and one backup
   with the reason, and ask. Write the choice to `profile/strategy.md` ("Chosen targets", dated).
7. **Make it real.** With the person's yes: update `profile/preferences.toml` `[search]` (roles, companies, locations,
   countries, comp_floor), add target companies (`jh company add NAME --tier target`), add synonyms for the role
   family (`profile/synonyms.toml`), set up sources for new places or kinds of job (sources skill), then
   `jh score --all`. Tell the person what will change in their brief.
8. **Revisit.** Monthly, or when the weekly review shows the targets aren't producing replies: check the goals still
   hold, and whether the evidence moved (pay bands, demand).

## Approvals
Talking, research and `profile/strategy.md` need no approval. Changing `[search]`, target companies or sources needs
the person's yes in chat (they change what is searched). Nothing here goes outward.

## Output
Decision first: "Best bet: X (pay range, openings a week, your gap: Y). Backup: Z. Want me to switch your search to
these?" Numbers carry their source and date. Say what is missing ("no pay data for this company").

## Pitfalls
- Don't anchor on the current title; start from what they want and what they can prove.
- Pay data is noisy: show ranges and sample sizes, never one number.
- Don't let the plan drift silently: every change to targets is the person's choice and is dated in strategy.md.
- Keep it moving: the primary job is interviews soon. A strategy session ends with targets the scans can use today.
