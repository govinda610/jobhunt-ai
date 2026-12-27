#!/bin/sh
# Weekly health check for the career agent. Exits non-zero (which wakes the bot once) when something is wrong:
#  - fewer than 9 in 10 promoted jobs are still open at the employer (a source is feeding stale jobs)
#  - Google sign-in (gws) is no longer valid
set -u

status=0

if ! jh verify --sample 10 --json >/dev/null 2>&1; then
    echo "health: fewer than 9 of 10 sampled promoted jobs are still open; check the sources" >&2
    status=1
fi

if ! gws auth status 2>/dev/null | grep -q '"token_valid": true'; then
    echo "health: Google sign-in has ended. Ask the person to open the app, tap the person icon, then Connect next to Google" >&2
    status=1
fi

exit $status
