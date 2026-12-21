#!/bin/sh
# Create the career agent's routines in Pots. Safe to run again (a routine with the same name is replaced).
# Usage: bot/routines.sh [BOT_NAME]
# Cron times are in this computer's time zone. `--run` commands cost no model call unless they wake the bot.
set -eu

repo=$(cd "$(dirname "$0")/.." && pwd)
bot=${1:-career}
pots_home=${POTS_HOME:-$HOME/.pots}
workspace=$pots_home/bots/$bot/workspace
backups=${JH_BACKUP_DIR:-$HOME/jobhuntai-backups/$bot}
# Models tried in order by the fallback routine (pots_name|pi_name when the names differ).
chain=${JH_MODEL_CHAIN:-zai/glm-5.3-flash,kimi-coding/kimi-for-coding,minimax/MiniMax-M3.1-Flash,agy/gemini-4-hydrogen|antigravity/gemini-4-hydrogen}

r() { pots routine add "$@" --bot "$bot"; }
# Children default to the bot's model at "xhigh" thinking, which is costly for routine work: pin them.
child_model=${JH_CHILD_MODEL:-zai/glm-5.3-flash}

# Heartbeat: discover -> verify -> score in one pass. No wake: a scored card is a guess, not a suggestion.
r scan --every 4h --run "jh scan" --timeout 20m
# Vetting: read whole postings, check them open (at the employer when possible), rate companies; wakes the bot to
# judge once 3 jobs wait for it (discover skill, step 2). Only judged jobs reach the person (jh list --ready).
# About 2.5 min a job when the company is new (the own-posting search ~2 min, reviews ~40 s; ratings cache 90 days).
r vet --every 2h --run "jh vet --due 10 --wake-if 3" --timeout 40m
# Jobs the person already follows: did any close? Then the jobs still on the list that nobody has checked in 72 hours.
r recheck --cron "0 7 * * *" --run "jh verify --due && jh verify --stale" --timeout 30m
# Delete the jobs nobody needs any more (closed, or unseen for 30 days; see jh prune).
r prune --cron "30 3 * * *" --run "jh prune" --timeout 5m
# Follow-ups, assessments, offer deadlines.
r due --cron "30 9 * * *" --run "jh due --wake"
# A source broke? Judged from what the scans recorded (no test runs); exits 2 (and wakes the bot once) when any fails.
r sources --cron "0 6 * * *" --run "jh source health" --timeout 15m
# Weekly: are the jobs we promote still open, is Google sign-in alive?
r health --cron "0 9 * * 0" --run "sh $repo/scripts/health.sh" --timeout 15m
# Backups and a monthly restore check.
r backup --cron "0 2 * * *" --run "sh $repo/scripts/backup.sh $workspace $backups $pots_home/bots/$bot" --timeout 15m
# Weekly off-server copy of the newest backup to Google Drive (keeps 8 weekly snapshots).
r backup-drive --cron "30 3 * * 0" --run "sh $repo/scripts/backup_drive.sh $backups jobhuntai-backups-$bot 8" --timeout 15m
# The bot's recent steps (thinking, commands, results) as a page: pots page link activity. No model call.
r activity --every 2m --run "python3 $repo/scripts/activity_page.py $pots_home/bots/$bot/bot.sqlite $pots_home/bots/$bot/pages/activity"
# Approvals audit: an outward browser action (send, submit, post, pay, connect) with no approval behind it messages the
# person and wakes the bot. Reads only new lines of the browser's action log; silent when nothing happened. Off with
# [audit] action_log = "" in profile/preferences.toml, or: pots routine remove audit --bot BOT.
r audit --every 15m --run "jh act audit --wake" --timeout 2m
# Keep the bot on a model that answers.
r model-fallback --every 30m --run "python3 $repo/scripts/model_fallback.py --bot-json $pots_home/bots/$bot/bot.json --chain '$chain'" --timeout 10m

# Briefs and reviews: these wake the bot (it writes them).
r morning-brief --cron "30 8 * * *" --note "Morning brief. If profile/onboarding.md has a todo item, onboarding is not finished: load the onboarding skill and send one line that names the next todo item and asks its question (never a list). If the roles in the [search] table of profile/preferences.toml are empty, send no jobs and stop there. If the run says it is Late by hours, say in one line that it is late (the computer was off), then carry on. Otherwise load the discover skill. Judge what waits (\`jh list --todo\`, discover step 2), then show the person the best vetted jobs (the count is brief_jobs in preferences.toml, default 5): \`jh list --ready --limit <brief_jobs> --json\` only, never unvetted ones; each line as in the discover skill's Output (fit, rating, where it was checked open, your note, best person to ask via \`jh contact path <id>\`). If none are ready, say how many are being vetted. Add people actions (follow-ups from \`jh due\`, recruiters to answer), approvals waiting (\`jh act list --state proposed\`) and today's interviews (Calendar). One short Telegram message, decision first; if nothing is worth their time, say so in one line."
r digest --cron "0 19 * * *" --note "Evening digest: five lines at most. What moved today (applications, replies, new contacts), what is waiting on the person (\`jh act list --state proposed\`), and tomorrow's one most useful action."
r people --cron "0 10 * * 1" --model "$child_model" --thinking low --child "Weekly network upkeep. Load the people skill and do its weekly routine: who changed company or got promoted among the contacts, who has gone quiet in the inner circle, recruiters worth reactivating, three new relevant people at target companies. Draft the notes and propose them through the approvals flow; wake the main agent with a summary only if there is something to approve."
r linkedin-posts --cron "0 10,17 * * *" --model "$child_model" --thinking low --child "LinkedIn hiring posts. Load the discover skill and do its LinkedIn hiring posts step for the person's target roles and cities (profile/preferences.toml [search]). Record jobs and posters; propose the routes and connections through the approvals flow. Wake the main agent only with what needs the person."
# Freelance gigs: twice a day; the child stops at once unless profile/profile.md says the freelance appetite is above none.
r gigs --cron "0 9,18 * * *" --model "$child_model" --thinking low --child "Freelance gigs. Read profile/profile.md. If its freelance appetite is none, or the line is missing, stop without a word. Otherwise load the freelance skill and run its steps 1 and 2 (discover and record) for the freelance profile: the skills and the day-rate floor in the [freelance] table of profile/preferences.toml, on the freelance, aitraining, experts and bounties groups with --days 3. Record only gigs you have read. Wake the main agent only with a gig worth a proposal, in one short message with the decision first."
r weekly-review --cron "0 10 * * 0" --model "$child_model" --thinking low --child "Weekly review. Load the weekly-review skill and run it. Wake the main agent with the one-page summary and your proposed changes."

# Pots' built-in `look` routine (it checks every few hours for what the person would want to know) also defaults to
# xhigh thinking: keep it, but cheap.
brief=$(pots routine list --bot "$bot" | sed -n 's/^- look: .*starts a child with the brief "\(.*\)"$/\1/p')
if [ -n "$brief" ]; then
    r look --cron "0 8-22/3 * * *" --model "$child_model" --thinking low --child "$brief"
fi

echo "routines for $bot:"; pots routine list --bot "$bot" | grep -E "^- " | cut -d: -f1
