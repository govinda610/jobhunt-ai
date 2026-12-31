#!/bin/bash
# Someone leaves: their account, files, bot, browser, sign-ins and requests are deleted. It cannot be undone.
#   remove-person.sh ID --yes
# Backups in /var/backups/kabootar keep their requests for up to 14 days more.
set -euo pipefail
id=$1
[ "${2:-}" = --yes ] || { echo "this deletes everything of $id for good; add --yes" >&2; exit 1; }
db=/var/lib/kabootar/kabootar.db
account=$(python3 -c 'import sqlite3, sys; row = sqlite3.connect(sys.argv[1]).execute("SELECT unix_user FROM people WHERE id = ? AND NOT owner", (sys.argv[2],)).fetchone(); print(row[0] if row else "")' "$db" "$id")
case $account in kb-*) ;; *) echo "$id is not someone who came by invite (account: ${account:-none})" >&2; exit 1 ;; esac
websearch=$(sed -n 's/^WEB_SEARCH=//p' /etc/kabootar/env)
systemctl disable --now "kabootar-desk@$account.service" "kabootar-safe@$account.service" || true
loginctl disable-linger "$account" || true
systemctl stop "user@$(id -u "$account").service" || true
pkill -9 -u "$account" || true
port=$(sed -n "s/^$account //p" /etc/kabootar/chrome-ports)
if [ -n "$port" ]; then
    pkill -f -- "--remote-debugging-port=$port" || true
    sudo -u "$(stat -c %U "$websearch")" sh -c "cd '$websearch' && .venv/bin/python -c 'import sys, profiles; profiles.remove(sys.argv[1], delete_files=True)' '$id'"
    sed -i "/^$account /d" /etc/kabootar/chrome-ports
fi
userdel --remove "$account"
! id "$account-safe" 2>/dev/null >&2 || userdel "$account-safe"
rm -rf "/var/lib/kabootar-safe/$account" "/etc/kabootar/safes/$account.env"
/opt/kabootar/app/deploy/chrome-ports.sh
sudo -u kabootar python3 -c 'import sqlite3, sys; conn = sqlite3.connect(sys.argv[1]); conn.execute("PRAGMA foreign_keys=ON")
for table in ("telegram_updates", "telegram_asks"): conn.execute(f"DELETE FROM {table} WHERE person = ?", (sys.argv[2],))
conn.execute("DELETE FROM people WHERE id = ?", (sys.argv[2],)); conn.commit()' "$db" "$id"
rm -rf "/var/lib/kabootar/ledgers/$id" "/var/log/kabootar-$id.log"
echo "$id is gone"
