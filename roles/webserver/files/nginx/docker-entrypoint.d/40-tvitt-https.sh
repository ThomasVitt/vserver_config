#!/bin/sh
# Läuft beim Start des nginx-Containers (vor nginx selbst).
# - Aktiviert HTTPS, sobald das Let's-Encrypt-Zertifikat existiert.
# - Lädt nginx alle 12 Stunden neu, damit erneuerte Zertifikate übernommen werden
#   und HTTPS auch ohne Neustart aktiv wird, wenn das erste Zertifikat später kommt.
set -eu

ZERT=/etc/letsencrypt/live/tvitt.de/fullchain.pem

aktivieren() {
    if [ -f "$ZERT" ] && [ ! -f /etc/nginx/aktiv/https.conf ]; then
        cp /etc/nginx/tvitt/https.conf /etc/nginx/aktiv/https.conf
        return 0
    fi
    return 1
}

if aktivieren; then
    echo "tvitt: Zertifikat gefunden, HTTPS aktiv"
elif [ -f /etc/nginx/aktiv/https.conf ]; then
    echo "tvitt: HTTPS aktiv"
else
    echo "tvitt: noch kein Zertifikat, nur HTTP aktiv (ansible-playbook -i inventories/vserver vserver.yml --tags webserver holt es)"
fi

(
    while :; do
        sleep 12h
        aktivieren || true
        # Ein fehlgeschlagener Reload darf die Schleife nicht beenden (set -e)
        nginx -s reload || echo "tvitt: Neuladen fehlgeschlagen, nächster Versuch in 12 Stunden"
    done
) &
