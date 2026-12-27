#!/bin/sh
# Every database of the service, copied while it runs, plus its keys. Root only; 14 days are kept.
set -eu
umask 077
to=/var/backups/kabootar/$(date +%F)
mkdir -p "$to"
cd /var/lib/kabootar
find . -name '*.db' | while read -r db; do
    mkdir -p "$to/$(dirname "$db")"
    python3 -c 'import sqlite3, sys
with sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True) as here, sqlite3.connect(sys.argv[2]) as there: here.backup(there)' "$db" "$to/$db"
done
for file in telegram.env google.json push.pem; do [ ! -f "$file" ] || cp "$file" "$to/"; done
find /var/backups/kabootar -mindepth 1 -maxdepth 1 -type d -mtime +14 -exec rm -rf {} +
