#!/bin/bash
# Install or update Kabootar on an Ubuntu server that already runs web-search-mcp. Run as root; safe to run again.
#   deploy/install.sh HOSTNAME        first time (the name must point at this server)
#   deploy/install.sh                 update to the newest version
# Before the first time: /opt/career-tools (node, pots, pi, gws, tectonic, rendercv) and /etc/kabootar/models/{auth,models}.json,
# the model logins everyone here shares. See deploy/README.md.
set -euo pipefail
app=/opt/kabootar/app
repo=${CAREER_REPO:-https://github.com/govinda610/jobhunt-ai}
mkdir -p /opt/kabootar /etc/kabootar/models
id kabootar 2>/dev/null >&2 || useradd --system --home-dir /var/lib/kabootar --shell /usr/sbin/nologin kabootar
[ -d "$app" ] || git clone --quiet "$repo" "$app"
git -C "$app" pull --quiet --ff-only
# everybody's `ws` is the one of the search server that runs here
search=$(sed -n 's|^WEB_SEARCH=||p' /etc/kabootar/env 2>/dev/null || true)
[ ! -f "${search:-/home/websearch/web-search-mcp}/ws" ] || install -m 755 "${search:-/home/websearch/web-search-mcp}/ws" /opt/career-tools/bin/ws
ln -sfn "$app/deploy/gws" /opt/career-tools/bin/gws  # the real one is run by the safes alone
if [ ! -f /etc/kabootar/env ]; then
    host=${1:?the first time needs the hostname}
    cat > /etc/kabootar/env <<ENV
KABOOTAR_HOME=/var/lib/kabootar
KABOOTAR_URL=https://$host
KABOOTAR_GATE=/run/kabootar/gate.sock
CAREER_REPO=$repo
CAREER_MODEL=zai/glm-5.3-flash
WEB_SEARCH=/home/websearch/web-search-mcp
ENV
fi
touch /etc/kabootar/chrome-ports
host=$(sed -n 's|^KABOOTAR_URL=https://||p' /etc/kabootar/env)
if [ ! -d "/etc/letsencrypt/live/$host" ]; then
    printf 'server { listen 80; server_name %s; location /.well-known/acme-challenge/ { root /var/www/html; } }\n' "$host" > /etc/nginx/sites-available/kabootar
    ln -sf ../sites-available/kabootar /etc/nginx/sites-enabled/kabootar
    nginx -t && systemctl reload nginx
    certbot certonly --webroot -w /var/www/html -d "$host" --non-interactive --agree-tos
fi
sed "s/HOSTNAME/$host/g" "$app/deploy/nginx.conf" > /etc/nginx/sites-available/kabootar
ln -sf ../sites-available/kabootar /etc/nginx/sites-enabled/kabootar
nginx -t
systemctl reload nginx
cp "$app"/deploy/kabootar*.service "$app"/deploy/kabootar*.path "$app"/deploy/kabootar*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --quiet kabootar.service kabootar-people.path kabootar-backup.timer kabootar-chrome-ports.service
systemctl restart kabootar.service kabootar-chrome-ports.service
systemctl start kabootar-people.path kabootar-backup.timer
for desk in $(systemctl list-units --plain --no-legend 'kabootar-desk@*' | awk '{print $1}'); do systemctl restart "$desk"; done
for safe in $(systemctl list-units --plain --no-legend 'kabootar-safe@*' | awk '{print $1}'); do systemctl restart "$safe"; done
sleep 2
curl -fsS -o /dev/null "http://127.0.0.1:8790/about" && echo "Kabootar runs at https://$host"
