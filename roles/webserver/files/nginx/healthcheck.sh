#!/bin/sh
# Healthcheck des nginx-Containers (Rolle webserver → docker_container healthcheck).
# Prüft HTTP und, sobald HTTPS aktiv ist, auch HTTPS samt TLS-Handshake.
# Schlägt er dreimal hintereinander fehl, gilt der Container als "unhealthy"
# und der Watchdog auf dem Host (tvitt-watchdog.timer) startet ihn neu.
set -eu
curl -fsS -m 5 -o /dev/null -H 'Host: tvitt.de' http://127.0.0.1/healthz
if [ -f /etc/nginx/aktiv/https.conf ]; then
    curl -fsS -m 5 -o /dev/null -k --resolve tvitt.de:443:127.0.0.1 https://tvitt.de/healthz
fi
