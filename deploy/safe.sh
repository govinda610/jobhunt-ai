#!/bin/bash
# The safe of one bot's account: an account of its own that holds what the bot may not have. Safe to run again.
#   printf %s "$THEIR_BROWSER_TOKEN" | safe.sh ACCOUNT PORT      (without a token on stdin, the one it has stays)
set -euo pipefail
account=$1 port=$2
list=/etc/kabootar/chrome-ports settings=/etc/kabootar/safes/$account.env
id "$account-safe" 2>/dev/null >&2 || useradd --system --no-create-home --home-dir "/var/lib/kabootar-safe/$account" --shell /usr/sbin/nologin "$account-safe"
install -d -m 700 /etc/kabootar/safes
token=$([ -t 0 ] || cat)
umask 077
[ -z "$token" ] || printf 'JH_CHROME_CDP=http://127.0.0.1:%s\nMCP_AUTH_TOKEN=%s\n' "$port" "$token" > "$settings"
[ -s "$settings" ]
umask 022
sed -i "/^$account /d" "$list"
echo "$account $port" >> "$list"
/opt/kabootar/app/deploy/chrome-ports.sh
systemctl enable --quiet "kabootar-safe@$account.service"
systemctl restart "kabootar-safe@$account.service"
for _ in $(seq 30); do [ -S "/run/kabootar-safe/$account/safe.sock" ] && break; sleep 1; done
[ -S "/run/kabootar-safe/$account/safe.sock" ]
