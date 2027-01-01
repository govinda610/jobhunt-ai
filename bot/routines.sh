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

r() { pots routine add "$@" --bot "$bot"; }
# Children default to the bot's model at "xhigh" thinking, which is costly for routine work: pin them. Within a minute the app
# puts the model the person picked for this work in its place (kabootar/models.py, follow_routines).
child_model=${JH_CHILD_MODEL:-zai/glm-5.3-flash}

# The search, three rounds a day at the hours the person uses the app least: a long one at night, two short ones. A round searches every role in
# every place on every board and every target company's career site (jh/searches.py; each search has its own rhythm, 6 to 24 hours, and a round does what
# is due), then their own extra sources (profile/sources.toml), reads the whole postings, checks them open, rates companies, and judges
# them with a small model. Wakes the bot only for a strong new job, or when a part failed.
r search --cron "0 4 * * *" --run "sh $repo/scripts/search.sh $workspace 90 60 300" --timeout 200m
r search-day --cron "30 11,18 * * *" --run "sh $repo/scripts/search.sh $workspace 25 20 80" --timeout 75m
for old in sweep scan vet judge; do pots routine remove "$old" --bot "$bot" >/dev/null 2>&1 || true; done  # the hourly parts of before 31 Dec 2026
# Is any of this broken, dried up, stuck or missing? Wakes the bot with what to repair (sources skill, Repair).
r doctor --cron "15 7,19 * * *" --run "jh doctor --wake" --timeout 5m
# Jobs the person already follows: did any close? Then the jobs still on the list that nobody has checked in 72 hours.
r recheck --cron "45 2 * * *" --run "jh verify --due" --timeout 60m
# Delete the jobs nobody needs any more (closed, or unseen for 30 days; see jh prune).
r prune --cron "30 3 * * *" --run "jh prune" --timeout 5m
# Mail about applications, interviews and from recruiters, each looked at once. Wakes the bot (inbox skill) when there is any.
r inbox --every 30m --run "jh mail --wake" --timeout 5m
# Every other mail that offers work (promotions, agencies, companies, friends): its openings join the list. A small model call a mail.
r mail-jobs --every 2h --run "python3 $repo/scripts/mailjobs.py $workspace --wake" --timeout 30m
# Follow-ups, assessments, offer deadlines.
r due --cron "30 9 * * *" --run "jh due --wake"
# The evening before an interview (and the morning of one booked late): is its brief written? Wakes the bot only when it isn't.
r interview-brief --cron "0 7,18 * * *" --run "jh due --briefs --wake"
# A source broke? Judged from what the scans recorded (no test runs); exits 2 (and wakes the bot once) when any fails.
r sources --cron "0 6 * * *" --run "jh source health" --timeout 15m
# Weekly: are the jobs we promote still open, is Google sign-in alive, can the newest backup be read back?
r health --cron "0 9 * * 0" --run "sh $repo/scripts/health.sh $backups" --timeout 15m
# Backups and a monthly restore check.
r backup --cron "0 2 * * *" --run "sh $repo/scripts/backup.sh $workspace $backups $pots_home/bots/$bot" --timeout 15m
# Weekly off-server copy of the newest backup to Google Drive (keeps 8 weekly snapshots).
r backup-drive --cron "30 3 * * 0" --run "sh $repo/scripts/backup_drive.sh $backups kabootar-backups-$bot 8" --timeout 15m
# The bot's recent steps (thinking, commands, results) as a page: pots page link activity. No model call.
r activity --every 2m --run "python3 $repo/scripts/activity_page.py $pots_home/bots/$bot/bot.sqlite $pots_home/bots/$bot/pages/activity"

# Briefs and reviews: these wake the bot (it writes them).
r morning-brief --cron "30 8 * * *" --note "Morning brief. If profile/onboarding.md has a todo item, onboarding is not finished: load the onboarding skill and send one line that names the next todo item and asks its question (never a list). If the roles in the [search] table of profile/preferences.toml are empty, send no jobs and stop there. If the run says it is Late by hours, say in one line that it is late (the computer was off), then carry on. Otherwise load the discover skill. Show the person the best vetted jobs (the count is brief_jobs in preferences.toml, default 5): \`jh list --ready --limit <brief_jobs> --json\` only, never unvetted ones; each line as in the discover skill's Output (fit, rating, where it was checked open, your note, best person to ask via \`jh contact path <id>\`). If none are ready, say how many are being vetted. Look in their mail first for anything that came overnight (inbox skill). Add people actions (follow-ups from \`jh due\`, recruiters to answer), approvals waiting (\`jh act list --state proposed\`) and today's interviews (Calendar). One short message, decision first; if nothing is worth their time, say so in one line."
r digest --cron "0 19 * * *" --note "Evening digest: look in their mail first (inbox skill), then five lines at most. What you did today for them (prepared, sent, repaired), what moved (applications, replies, new contacts), what is waiting on the person (\`jh act list --state proposed\`), and tomorrow's one most useful action."
# LinkedIn posts: the feed, a few role and city searches, a few connections' own posts, at human pace. Only reads and records.
r linkedin-posts --cron "40 7,20 * * *" --run "python3 $repo/scripts/posts.py $workspace" --timeout 40m
# The network: connections at companies that are hiring, people who posted an opening, new people where nobody is known.
r network --cron "30 9,16 * * *" --model "$child_model" --thinking medium --child "The network routine. Load the people skill and do its section 'The network routine': run jh network --json, see who accepted a connection request, read the profiles, have one message or connection note per person written by scripts/write.py from the facts you gathered, and propose each through the approvals flow with the reason and the job. Wake the main agent only when something needs the person beyond their yes in the app."
# The best few jobs, prepared to the last step, waiting for a yes: resume, letter where it matters, every form field.
r prepare --cron "0 10,14,18 * * *" --model "$child_model" --thinking medium --child "The prepare routine. Load the apply skill and do its section 'The prepare routine'. Wake the main agent only when something only the person knows keeps a strong job from being prepared."
r people --cron "0 10 * * 1" --model "$child_model" --thinking low --child "Weekly network upkeep. Load the people skill and do its weekly routine: who changed company or got promoted among the contacts, who has gone quiet in the inner circle, recruiters worth reactivating, three new relevant people at target companies. Draft the notes and propose them through the approvals flow; wake the main agent with a summary only if there is something to approve."
# Freelance gigs: twice a day; the child stops at once unless profile/profile.md says the freelance appetite is above none.
r gigs --cron "0 9,18 * * *" --model "$child_model" --thinking low --child "Freelance gigs. Read profile/profile.md. If its freelance appetite is none, or the line is missing, stop without a word. Otherwise load the freelance skill and run its steps 1 and 2 (discover and record) for the freelance profile: the skills and the day-rate floor in the [freelance] table of profile/preferences.toml, on the freelance, aitraining, experts and bounties groups with --days 3. Record only gigs you have read. Wake the main agent only with a gig worth a proposal, in one short message with the decision first."
r weekly-review --cron "0 10 * * 0" --model "$child_model" --thinking low --child "Weekly review. Load the weekly-review skill and run it. Wake the main agent with the one-page summary and your proposed changes."

# In place of Pots' built-in `look` (five times a day, and it wakes the person's dearer model each time): twice, in the hours people look at their phone, and only for what matters today.
r look --cron "0 12,18 * * *" --model "$child_model" --thinking low --child "Nobody asked for this look. Is there something the person would want to know or have done today that no other routine covers (a deadline, an answer they wait for, a promise you made, a task that got stuck)? Look in notes.md, the message log, jh due and jh act list. If there is, wake the main agent once with it and where you found it (pots wake --note). If not, which is usual, end without waking anybody. Change no code and no rules here: repairs belong to the doctor."

echo "routines for $bot:"; pots routine list --bot "$bot" | grep -E "^- " | cut -d: -f1
