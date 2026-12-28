---
name: weekly-review
description: "Run the weekly review of the search. Read the funnel, reply rates by channel, source and resume variant, pay-band drift, source yield, companies worth adding and career-layer gaps from the database and the pay and source files, then propose any change for approval. Use on the Sunday weekly-review routine, or when the person asks how the search is going, what is working, or what to change."
---
# Weekly review: what is working, what to change

## When
- The Sunday 10:00 routine (a child), always.
- The person asks how the search is going, what converts, or what to change.

The review reads everything and changes nothing on its own. Searches, scoring weights and the watchlist change after the person
says yes in the chat; nothing outward happens, so it is not an approval request (never `jh act propose` for a setting). What you may do without
asking, and how many a day, only they change, in the app.

## Steps
1. **Set the bar from the person's preferences.** Work from the workspace folder.
   `grep -E '^(fit_bar|ghost_ceiling)' profile/preferences.toml`. A missing one has its default (60 and 70): that is fine, nothing to ask.
2. **Run the queries.** `SKILL_DIR` is the folder that holds this SKILL.md: `.pi/skills/weekly-review` in the workspace.
   ```
   BAR=$(grep -E '^fit_bar' profile/preferences.toml | grep -oE '[0-9]+' || echo 60)
   GHOST=$(grep -E '^ghost_ceiling' profile/preferences.toml | grep -oE '[0-9]+' || echo 70)
   mkdir -p out/weekly
   sed -e "s/@fit_bar 60/@fit_bar $BAR/" -e "s/@ghost_ceiling 70/@ghost_ceiling $GHOST/" SKILL_DIR/queries.sql \
     | sqlite3 -header -column jh.db > out/weekly/$(date +%F).txt
   ```
   The queries are read-only (`PRAGMA query_only` is set in the file). Do not use `sqlite3 -readonly`: it fails on this
   WAL database when nothing else has it open. Check the output file for `Error`; a block that errors is reported, not skipped.
3. **Read the blocks** in `out/weekly/DATE.txt`. Block 1-2 funnel, 3 reply rates, 4 pay drift, 5 source yield, 6 weekly
   volume, 7 freshness of live jobs, 8 companies to add, 9 career layer, 10 approvals, 11 freelance, 12 labels.
   Any group with fewer than 5 sent applications is "too few to judge". Never rank it.
4. **Sources.** Block 5 shows each source's last run. `jh source health --json` only reads the recorded state; do not add
   `--run`, which re-runs every source. Failing sources are the sources routine's job. For the registry, `jh source list --json` is read-only.
5. **Companies to add.** Block 8 gives up to five companies with two or more jobs above the bar in 30 days. Pick three to five
   with a reason each (role fit, pay band from `pay/`, hiring pattern, reviews from `ws reviews employer "NAME"` if the
   company card lacks them). Propose them to the person in the review; add with `jh company add "NAME" --tier watching --type TYPE --notes "why"`
   only after the person says yes. Then `jh company suggest-groups --json`: link the obvious pairs
   (`jh company link CHILD PARENT`) and list the rest in the review.
6. **Career layer.** Block 9 shows which parts of fit cost points on jobs above the bar that are not being pursued. For a
   part that is weak across many jobs (skills, experience), propose one public artifact that closes it (a project with a
   write-up, a portfolio page, a certification the person picks) and name the target roles it unlocks. Ask; do not plan it yourself.
7. **Labels.** Block 12 counts the person's +1 and -1 labels by employer type and first source. When a pattern is clear
   (about ten labels or more on one side), propose one change: a role or skill for `[search]`, a synonym group, or a weight.
   Ask as in step 8. Never change a weight silently.
7b. **Lessons.** Read this week's lines in `profile/lessons.md` (AGENTS rule 17). A lesson that recurs, or one fixed
   only by hand each time, needs a lasting fix: a rule in preferences.toml, a skill step, or a jh change (AGENTS rule
   18). Put it in the summary as a proposal.
8. **Changes are asked in the chat.** For a change to searches or weights: say in one line what it is now, what you would make it and why (the block and its
   numbers), and ask. On a yes, edit `profile/preferences.toml`, read the line back, and say it is done.
   The person sees the week's numbers (`jh week --json`, the page `#/week`), not your tables. Section 8 of the review is what the page
   adds: one or two proposals, each `1. QUESTION? Why: NUMBERS` on one line. Their Yes or No comes in the chat; act on it as above.
9. **Write the review** from `templates/review-outline.md` to `out/weekly/review-DATE.md`, then send the decision-first summary to the person.

## Approvals
- The review itself: no approval (read-only queries, files in `out/`).
- Search, weight or watchlist changes: a yes in the chat, always.
- Adding a company the person has agreed to: no approval needed once they say yes.

## Output
Decision first, under 8 lines:
`Week 51: 4 applications, 2 replies (50%), both from the portal channel with the data-science variant. Too few to judge the
other variants. Pay: data-science median INR 24 L CTC (last 90 days), 2 observations. Naukri source kept 7% of its last run.
Consider adding GLOBEX (3 jobs above the bar). Approve a change to the analytics search?`

## Pitfalls
- Three applications are not a rate. Say "too few" and show the counts.
- Pay: compare only the same basis (ctc, in_hand, net). A single listing is not a band.
- Our own stage moves are not replies. The query already excludes them; do not add them back.
- Do not tune weights or searches from one week. Propose, and let the person decide.
- Labels show taste, not truth: a +1 on a job the person then skips for a reason is still a signal. Propose; do not tune.
- A ghosted application is set by the person after an agreed wait (`jh app stage ID ghosted`), not by the review.
- The review is a record for the person: the file in `out/weekly/` is the source of truth; the chat message is the summary.
