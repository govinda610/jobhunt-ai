#!/bin/sh
# Back up a JobHunt AI workspace into DEST_DIR.
# Usage: scripts/backup.sh JH_HOME DEST_DIR [BOT_DIR]
# Writes jh-<UTC stamp>.db (SQLite snapshot) and jh-<UTC stamp>.tar.gz (workspace files,
# without jh.db and vault/), then keeps only the newest 14 of each kind.
# With BOT_DIR (a Pots bot folder): also bot-<stamp>.sqlite (the bot's conversations, memory index, routines) and
# bot-<stamp>.tar.gz (its memory/, AGENTS.md, notes.md, bot.json and pages/; not the workspace, which is above).
set -eu
umask 077  # backups hold resumes and contacts: readable by the owner only

KEEP=14

if [ "$#" -ne 2 ] && [ "$#" -ne 3 ]; then
    echo "usage: $0 JH_HOME DEST_DIR [BOT_DIR]" >&2
    exit 1
fi
jh_home=$1
dest_dir=$2
bot_dir=${3:-}

if [ ! -f "$jh_home/jh.db" ]; then
    echo "backup: no database at $jh_home/jh.db" >&2
    exit 1
fi

# Keep the newest $KEEP files matching $1 (e.g. jh-*.db) in $dest_dir. Stamps sort chronologically.
prune_old() {
    ls -1 "$dest_dir"/$1 2>/dev/null | sort -r | tail -n +"$((KEEP + 1))" | while IFS= read -r old; do
        rm -f -- "$old"
    done
}

stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$dest_dir"

# SQLite's backup API takes a consistent snapshot of a WAL database; never cp the live file.
sqlite3 "$jh_home/jh.db" ".backup '$dest_dir/jh-$stamp.db'"

(cd "$jh_home" && tar -czf "$dest_dir/jh-$stamp.tar.gz" --exclude='./jh.db*' --exclude='./vault' .)

prune_old 'jh-*.db'
prune_old 'jh-*.tar.gz'

if [ -n "$bot_dir" ]; then
    sqlite3 "$bot_dir/bot.sqlite" ".backup '$dest_dir/bot-$stamp.sqlite'"
    (cd "$bot_dir" && tar -czf "$dest_dir/bot-$stamp.tar.gz" --exclude='./workspace' --exclude='./bot.sqlite*' \
        --exclude='./files' .)
    prune_old 'bot-*.sqlite'
    prune_old 'bot-*.tar.gz'
fi
