#!/bin/sh
# One round of the job search, one part after the other so the machine stays free for the person: search every board that is due,
# read what was found, judge it. Ends non-zero when a part failed, which wakes the bot.
# Usage: scripts/search.sh WORKSPACE MINUTES_TO_SEARCH MINUTES_TO_READ JOBS_TO_JUDGE
set -u
workspace=$1 search=$2 reading=$3 judge=$4
scripts=$(cd "$(dirname "$0")" && pwd)
cd "$workspace" || exit 1
failed=0
part() { nice -n 15 "$@" || { failed=$?; echo "search: $* ended with $failed" >&2; }; }
part jh sweep --minutes "$search"
part jh scan --no-verify
part jh vet --due 400 --minutes "$reading"
part python3 "$scripts/judge.py" "$workspace" --limit "$judge" --tell 82
exit $failed
