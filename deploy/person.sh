#!/bin/bash
# One new person: an account, a browser profile, a safe, a bot and a desk. Safe to run again after a failure.
#   person.sh ID NAME [ACCOUNT]      ACCOUNT: a Unix account that exists already; default kb-ID
# Shared by everyone and read only: the programs in /opt/career-tools and the model logins in /etc/kabootar/models.
set -euo pipefail
id=$1 name=$2 account=${3:-kb-$1} bot=kabootar
tools=/opt/career-tools app=/opt/kabootar/app
home=/home/$account workspace=$home/.pots/bots/$bot/workspace
repo=$(sed -n 's/^CAREER_REPO=//p' /etc/kabootar/env)
websearch=$(sed -n 's/^WEB_SEARCH=//p' /etc/kabootar/env)
as() { sudo -u "$account" env HOME="$home" PATH="$tools/bin:$tools/node/bin:/usr/local/bin:/usr/bin:/bin" XDG_RUNTIME_DIR="/run/user/$(id -u "$account")" "$@"; }

echo "== account"
id "$account" 2>/dev/null || useradd --create-home --shell /bin/bash --comment "$name" "$account"
chmod 750 "$home"
loginctl enable-linger "$account"
as mkdir -p -m 700 "$home/.config/systemd/user/pots.service.d" "$home/.config/systemd/user/default.target.wants" "$home/.pi/agent" "$home/.pots/bots/$bot/terminal" "$home/.pots/secrets"

echo "== browser and safe"
port=$(sed -n "s/^$account //p" /etc/kabootar/chrome-ports)
if [ -z "$port" ]; then
    owner=$(stat -c %U "$websearch")
    profile() { sudo -u "$owner" sh -c "cd '$websearch' && .venv/bin/python -c \"import json, sys, profiles; $1\" '$id'"; }
    token=$(profile "print(profiles.new_token(sys.argv[1]) if sys.argv[1] in profiles.registry() else profiles.add(sys.argv[1]))" | tail -1)
    port=$(profile "print(profiles.registry()[sys.argv[1]]['chrome_port'])" | tail -1)
    printf %s "$token" | "$app/deploy/safe.sh" "$account" "$port"
    token=$(sudo -u "$owner" sh -c "cd '$websearch' && .venv/bin/python -c 'import sys, profiles; print(profiles.agent_token(sys.argv[1]))' '$id'" | tail -1)  # the bot's own: the same browser, but it can't act as the person
    umask 077
    cat > "$home/.config/career.env" <<ENV
PATH=$tools/bin:$tools/node/bin:/usr/local/bin:/usr/bin:/bin
WS_SESSION=career
WS_MAX_CHARS=30000
JH_SAFE=/run/kabootar-safe/$account/safe.sock
JH_HOME=$workspace
JH_GATE=/run/kabootar/gate.sock
JH_GATE_HOME=$workspace
MCP_AUTH_TOKEN=$token
NODE_OPTIONS=--import=$app/deploy/telegram-here.mjs
ENV
    chown "$account:$account" "$home/.config/career.env"
    unset token
fi

echo "== models, rules and skills"
install -o "$account" -g "$account" -m 600 /etc/kabootar/models/*.json "$home/.pi/agent/"
[ -d "$home/jobhuntai" ] || as git clone --quiet --filter=blob:none --sparse "$repo" "$home/jobhuntai"
as git -C "$home/jobhuntai" sparse-checkout set --no-cone '/*' '!/kabootar/web/img/'

echo "== bot"
pages=$((54800 + $(id -u "$account") % 1000))
as tee "$home/.pots/settings.json" > /dev/null <<JSON
{ "pagePort": $pages }
JSON
as tee "$home/.pots/bots/$bot/first-wake.md" > /dev/null <<TEXT
This is your first start. You are Kabootar, the career bot of $name. Your setup is already done: there is no screen, no chat app and no judge to set up, so never mention those. $name talks with you in the Kabootar app; what is written there reaches you in your terminal channel, and you answer there: its address is terminal:@$account. They are answering a few questions in the app now. Say nothing yet: you are woken when they are done.
TEXT
as touch "$home/.pots/bots/$bot/responsibilities.md" "$home/.pots/bots/$bot/notes.md"
model=$(sed -n 's/^CAREER_MODEL=//p' /etc/kabootar/env)
[ -f "$home/.pots/bots/$bot/bot.json" ] || as tee "$home/.pots/bots/$bot/bot.json" > /dev/null <<JSON
{ "name": "Kabootar", "model": "$model", "thinking": "medium", "judge": "off", "channels": [{ "id": "terminal", "type": "terminal" }] }
JSON
as sh -c "cd '$home/jobhuntai' && sh bot/install.sh '$bot'"
as tee "$home/.config/systemd/user/pots.service" > /dev/null <<UNIT
[Unit]
Description=Pots gateway (pi-durable-bot)
After=network-online.target
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$home/.pots
EnvironmentFile=$home/.config/career.env
ExecStart=$tools/node/bin/node $tools/lib/node_modules/pi-durable-bot/dist/cli/pots.js start
Restart=always
RestartSec=5
TimeoutStopSec=30
OOMPolicy=continue

[Install]
WantedBy=default.target
UNIT
for _ in $(seq 20); do [ -S "/run/user/$(id -u "$account")/bus" ] && break; sleep 1; done
as systemctl --user daemon-reload
as systemctl --user enable --now pots.service

echo "== desk"
systemctl enable --now "kabootar-desk@$account.service"
for _ in $(seq 30); do [ -S "/run/kabootar-desk/$account/desk.sock" ] && [ -S "$home/.pots/bots/$bot/control.sock" ] && break; sleep 1; done
[ -S "/run/kabootar-desk/$account/desk.sock" ]
echo "ready"
