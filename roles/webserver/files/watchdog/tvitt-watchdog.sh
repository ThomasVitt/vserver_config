#!/bin/sh
# Watchdog für tvitt.de, läuft auf dem Host jede Minute (tvitt-watchdog.timer).
# Verwaltet von vserver_config (Rolle webserver). Ablage: /usr/local/sbin/tvitt-watchdog
# Meldungen: journalctl -u tvitt-watchdog
#
# Docker startet abgestürzte Container selbst neu (restart: always). Nicht abgedeckt sind:
# - Container, die laufen, aber nicht mehr antworten (Healthcheck "unhealthy")
# - Container, die gestoppt wurden (docker stop, Paket-Updates von Docker)
# Absichtlich anhalten: erst "systemctl stop tvitt-watchdog.timer", sonst startet er nginx nach spätestens einer Minute wieder.
set -u

zustand() {
    z=$(docker inspect -f '{{.State.Status}}{{if .State.Health}} {{.State.Health.Status}}{{end}}' "$1" 2>/dev/null) || z=fehlt
    echo "$z"
}

pruefen() {
    name=$1
    z=$(zustand "$name")
    case "$z" in
        running | "running healthy" | "running starting") ;;
        "running unhealthy")
            echo "$name antwortet nicht mehr, starte neu"
            docker logs --tail 20 "$name" 2>&1 | sed "s/^/  $name: /"
            docker restart "$name" >/dev/null
            ;;
        restarting*)
            # Docker versucht es bereits; meist ein Fehler in der Konfiguration, den ein Neustart nicht behebt
            echo "$name startet wiederholt neu, Ursache: docker logs $name"
            ;;
        paused*)
            echo "$name ist angehalten, setze fort"
            docker unpause "$name" >/dev/null
            ;;
        fehlt)
            echo "$name fehlt. Neu anlegen: ansible-playbook -i inventories/vserver vserver.yml --tags webserver"
            return 1
            ;;
        *)
            echo "$name läuft nicht ($z), starte"
            docker start "$name" >/dev/null
            ;;
    esac
}

rc=0
pruefen tvitt-nginx || rc=1
pruefen tvitt-certbot || rc=1
exit $rc
