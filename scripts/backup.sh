#!/bin/sh
# Back up a JobHunt AI workspace into DEST_DIR.
# Usage: scripts/backup.sh JH_HOME DEST_DIR
# Writes jh-<UTC stamp>.db (SQLite snapshot) and jh-<UTC stamp>.tar.gz (workspace files,
# without jh.db and vault/), then keeps only the newest 14 of each kind.
set -eu
umask 077  # backups hold resumes and contacts: readable by the owner only

KEEP=14

if [ "$#" -ne 2 ]; then
    echo "usage: $0 JH_HOME DEST_DIR" >&2
    exit 1
fi
jh_home=$1
dest_dir=$2

if [ ! -f "$jh_home/jh.db" ]; then
    echo "backup: no database at $jh_home/jh.db" >&2
    exit 1
fi

# Keep the newest $KEEP files matching jh-*$2 in $dest_dir. Stamps sort chronologically.
prune_old() {
    ls -1 "$dest_dir"/jh-*"$1" 2>/dev/null | sort -r | tail -n +"$((KEEP + 1))" | while IFS= read -r old; do
        rm -f -- "$old"
    done
}

stamp=$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$dest_dir"

# SQLite's backup API takes a consistent snapshot of a WAL database; never cp the live file.
sqlite3 "$jh_home/jh.db" ".backup '$dest_dir/jh-$stamp.db'"

(cd "$jh_home" && tar -czf "$dest_dir/jh-$stamp.tar.gz" --exclude='./jh.db*' --exclude='./vault' .)

prune_old .db
prune_old .tar.gz
