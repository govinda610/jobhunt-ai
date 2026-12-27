#!/bin/bash
# Make a place for everyone who took up an invite: /var/lib/kabootar/requests/ID holds their name. Runs as root, started by
# kabootar-people.path. What went wrong is shown to them in the app.
set -u
app() { sudo -u kabootar env $(grep -v '^#' /etc/kabootar/env | xargs) sh -c 'cd /opt/kabootar/app && python3 -m kabootar "$@"' app "$@"; }
for request in /var/lib/kabootar/requests/*; do
    [ -f "$request" ] || continue
    id=$(basename "$request")
    if [[ ! $id =~ ^[a-z][a-z0-9]{1,20}$ ]]; then rm -f "$request"; continue; fi
    name=$(head -c 60 "$request" | tr -d '\n"\\')
    rm -f "$request"
    if /opt/kabootar/app/deploy/person.sh "$id" "$name" > "/var/log/kabootar-$id.log" 2>&1; then
        app made "$id"
    else
        app made "$id" "see /var/log/kabootar-$id.log"
    fi
done
