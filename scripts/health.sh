#!/bin/sh
# Weekly health check for the career agent. Exits non-zero (which wakes the bot once) when something is wrong:
#  - fewer than 9 in 10 promoted jobs are still open at the employer (a source is feeding stale jobs)
#  - Google sign-in (gws) is no longer valid
#  - this week's exchange rates, or this month's prices of cities, can't be fetched
#  - the newest backup can't be read back (BACKUP_DIR given)
# Usage: scripts/health.sh [BACKUP_DIR]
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

if ! jh worth --refresh --json >/dev/null 2>&1; then
    echo "health: exchange rates or prices of cities could not be fetched (jh worth --refresh); the old ones are still used" >&2
    status=1
fi

if [ -n "${1:-}" ]; then
    newest=$(ls -1 "$1"/jh-2*.db 2>/dev/null | sort | tail -n 1)
    if [ -z "$newest" ] || [ -z "$(find "$newest" -mtime -3)" ]; then
        echo "health: no backup younger than three days in $1; look at the backup routine" >&2
        status=1
    elif [ "$(sqlite3 "$newest" 'PRAGMA quick_check; SELECT COUNT(*) > 0 FROM jobs' 2>&1 | tr '\n' ' ')" != "ok 1 " ] || ! tar -tzf "${newest%.db}.tar.gz" >/dev/null 2>&1; then
        echo "health: the newest backup, $newest, can't be read back; look at the backup routine and the disk" >&2
        status=1
    fi
fi

exit $status
