#!/bin/sh
# Keep each bot's account off every browser but its own. The browsers of web-search-mcp listen on 9333 (the owner's) and 9450
# up (one per profile); whoever reaches such a port owns that browser's logins. /etc/kabootar/chrome-ports: "ACCOUNT PORT" lines.
set -eu
list=/etc/kabootar/chrome-ports
iptables -N BROWSERS 2>/dev/null || iptables -F BROWSERS
iptables -C OUTPUT -o lo -p tcp -m multiport --dports 9333,9450:9499 -j BROWSERS 2>/dev/null || iptables -I OUTPUT 1 -o lo -p tcp -m multiport --dports 9333,9450:9499 -j BROWSERS
while read -r account port; do
    [ -n "$account" ] || continue
    iptables -A BROWSERS -p tcp --dport "$port" -m owner --uid-owner "$account" -j ACCEPT
    iptables -A BROWSERS -m owner --uid-owner "$account" -j REJECT --reject-with icmp-port-unreachable
done < "$list"
iptables -A BROWSERS -m owner --uid-owner kabootar -j REJECT --reject-with icmp-port-unreachable
