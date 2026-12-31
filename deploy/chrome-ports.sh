#!/bin/sh
# Whoever reaches the port of a browser, or its screen, owns the logins in it. The browsers of web-search-mcp listen on 9333 (the owner's) and
# 9450 up (one per profile), the screen on 5900. Only the search server, root, and each person's safe (its own browser) may connect; no bot,
# no desk, not the app. /etc/kabootar/chrome-ports: "ACCOUNT PORT" lines, ACCOUNT being the bot's; its safe is ACCOUNT-safe.
set -eu
list=/etc/kabootar/chrome-ports
search=$(sed -n 's/^WEB_SEARCH=//p' /etc/kabootar/env)
for tables in iptables ip6tables; do
    $tables -N BROWSERS 2>/dev/null || $tables -F BROWSERS
    for ports in 9333,9450:9499 5900; do
        $tables -C OUTPUT -o lo -p tcp -m multiport --dports $ports -j BROWSERS 2>/dev/null || $tables -I OUTPUT 1 -o lo -p tcp -m multiport --dports $ports -j BROWSERS
    done
    for account in root "$(stat -c %U "$search")" ${SUDO_ACCOUNT:-ubuntu}; do
        ! id "$account" >/dev/null 2>&1 || $tables -A BROWSERS -m owner --uid-owner "$account" -j ACCEPT
    done
    while read -r account port; do
        [ -n "$account" ] && id "$account-safe" >/dev/null 2>&1 || continue
        $tables -A BROWSERS -p tcp --dport "$port" -m owner --uid-owner "$account-safe" -j ACCEPT
    done < "$list"
    $tables -A BROWSERS -p tcp -j REJECT --reject-with tcp-reset
done
