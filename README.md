# vserver_config

Ansible fuer den vServer (WireGuard-Server, Monitoring, Webserver fuer tvitt.de) und die Raspberry Pis
(Home Assistant in Docker, WireGuard-Client zum vServer, Export der Messwerte).

| Host        | Inventory                 | Playbook      | Ausfuehrung        | Tunnel-IP | LAN hinter dem Host            |
|-------------|---------------------------|---------------|--------------------|-----------|--------------------------------|
| vServer     | `inventories/vserver`     | `vserver.yml` | lokal (root)       | 10.8.0.1  | –                              |
| MacBook     | –                         | –             | `clients/macbook.conf.example` | 10.8.0.2 | –                   |
| stall_pi_4  | `inventories/stall_pi_4`  | `raspi.yml`   | lokal auf dem Pi   | 10.8.0.5  | 192.168.170.0/24 (weitergeleitet) |
| home_pi_5   | `inventories/home_pi_5`   | `raspi.yml`   | lokal auf dem Pi   | 10.8.0.6  | 192.168.178.0/24 (nicht weitergeleitet) |

## Struktur

```
ansible.cfg                 # fragt vor jedem Lauf das Vault-Passwort ab
requirements.yml
vserver.yml                 # wireguard_server, docker_host, mosquitto_server, influxdb,
                            # telegraf_server, grafana, webserver (connection: local)
raspi.yml                   # raspi_base, wireguard_client, monitoring_client, homeassistant (connection: local)
ha_update.yml               # nur Home Assistant aktualisieren (Image ziehen, bei neuer Version neu erstellen)
renovate.json               # Renovate: neue Image-Versionen (Minor automatisch, Major als PR)
inventories/
  vserver/                  # hosts.yml (localhost), group_vars/vserver/{main.yml, vault.yml}
  stall_pi_4/               # hosts.yml (localhost), group_vars/raspi/{main.yml, vault.yml}
  home_pi_5/                # hosts.yml (localhost), group_vars/raspi/{main.yml, vault.yml}
roles/
clients/macbook.conf.example
```

Gemeinsame Werte stehen in `roles/*/defaults/main.yml`, alles Host-spezifische in
`inventories/<host>/group_vars/.../main.yml`, alle Zugangsdaten in `vault.yml`
(Ansible Vault, verschluesselt, wird committet). Die WireGuard-Peers (`wg_peers`,
nur Public Keys) stehen in `inventories/vserver/group_vars/vserver/main.yml`.

## Zugangsdaten (Ansible Vault)

`ansible.cfg` setzt `ask_vault_pass = True`: jedes `ansible-playbook` fragt zuerst
nach dem Vault-Passwort. Ein gemeinsames Passwort fuer alle Vault-Dateien verwenden.
Welche Variablen in einen Vault gehoeren, zeigen die Vorlagen
`inventories/vserver/group_vars/vserver/vault.yml.example` und
`inventories/stall_pi_4/group_vars/raspi/vault.yml.example` (gilt fuer jeden Pi).

```bash
ansible-vault create inventories/vserver/group_vars/vserver/vault.yml
ansible-vault create inventories/home_pi_5/group_vars/raspi/vault.yml
ansible-vault edit   inventories/vserver/group_vars/vserver/vault.yml
```

Zufallswerte z. B. mit `openssl rand -hex 32`. `vault_mqtt_password` eines Pi muss
gleich `vault_mqtt_password_<pi>` im Vault des vServers sein. Der Pi bekommt nur
sein eigenes MQTT-Passwort, keine Server-Zugangsdaten.

## Raspberry Pi (lokal)

Auf dem Pi (Raspberry Pi OS Lite) das Repo klonen und im Repo-Verzeichnis:

```bash
sudo apt install -y ansible git
ansible-galaxy collection install -r requirements.yml
ansible-playbook -i inventories/stall_pi_4 raspi.yml   # bzw. inventories/home_pi_5
```

Nur einzelne Teile: `--tags system`, `--tags wireguard`, `--tags monitoring`,
`--tags homeassistant`. Das Playbook gibt am Ende den Public Key des Pi und die
passenden `allowed_ips` fuer den vServer aus. Home Assistant: `http://<pi-ip>:8123`.

Home Assistant aktualisieren (zieht `ha_image`, Standard `:stable`; nur bei
neuem Image wird der Container mit dem neuen Image neu erstellt, sonst bleibt er
unangetastet):

```bash
ansible-playbook -i inventories/home_pi_5 ha_update.yml   # bzw. inventories/stall_pi_4
```

## vServer (lokal)

Auf dem vServer als root im Repo-Verzeichnis:

```bash
ansible-galaxy collection install -r requirements.yml
ansible-playbook -i inventories/vserver vserver.yml
```

Das Playbook bricht ab, wenn `wg_peers` leer ist (sonst wuerden alle Peers entfernt).
`wg0.conf` wird komplett aus `wg_peers` erzeugt: jeder Peer muss dort stehen.

## Naechtliches Update (Minor-Versionen)

```
Renovate (nachts 0-3 Uhr)                       vServer (03:30, vserver-update.timer)
 neue Minor/Patch-Version eines Images  ---->   git pull --ff-only
 -> Check-Workflow gruen -> direkt in main      ansible-playbook vserver.yml
 neue Major-Version -> PR, von Hand mergen      -> nur Container mit neuem Image werden neu erstellt
```

- [Renovate](https://github.com/apps/renovate) liest die Variablen `*_image` in
  `roles/*/defaults/main.yml` (`renovate.json`). Minor- und Patch-Updates merged es selbst,
  sobald der Workflow **Check** gruen ist (Syntax aller Playbooks, alle Images existieren).
  Major-Updates kommen als PR mit Label `major`. Uebersicht: Issue "Dependency Dashboard".
- nginx bleibt auf der stabilen Linie (gerade Minor-Nummer, z. B. 1.30 -> 1.32).
- Home Assistant (`:stable`) wird nicht von Renovate verwaltet, sondern mit `ha_update.yml`.
  Die Images auf den Pis (Telegraf, Mosquitto) aktualisiert Renovate im Repo; auf dem Pi
  kommen sie erst mit dem naechsten Lauf von `raspi.yml` an.

Einmalig auf dem vServer, damit der Timer laeuft (die Datei bleibt nur auf dem Server):

```bash
install -m 600 /dev/null /root/.vault_pass
nano /root/.vault_pass          # Vault-Passwort eintragen
ansible-playbook -i inventories/vserver vserver.yml --tags auto_update
```

Ohne `/root/.vault_pass` bleibt der Timer aus (das Playbook meldet das). Wer root auf dem
vServer hat, kann damit den Vault entschluesseln.

```bash
systemctl list-timers vserver-update.timer        # naechster Lauf
journalctl -u vserver-update --since yesterday    # was der letzte Lauf getan hat
systemctl start vserver-update                    # sofort ausfuehren
systemctl disable --now vserver-update.timer      # abschalten
```

Schlaegt `git pull` fehl (z. B. lokale Aenderungen im Repo auf dem Server), bricht der Lauf
ab, ohne etwas zu aendern. Mit ansible-core 2.16 aus Ubuntu melden die Container-Tasks
bei jedem Lauf `changed`, ohne einen Container neu zu starten.

## Webserver tvitt.de

Die Rolle `webserver` betreibt nginx und certbot als Container (`network_mode: host`,
Konfiguration unter `/opt/tvitt`). Die Seite selbst baut GitHub Actions im Repo
[tvitt-de](https://github.com/ThomasVitt/tvitt-de) und laedt sie per rsync nach
`/var/www/tvitt.de`. Ports 80/443 erlaubt die Rolle `wireguard_server` (`wg_allowed_tcp_ports`).

```bash
ansible-playbook -i inventories/vserver vserver.yml --tags webserver
```

`--tags webserver` fuehrt nur `docker_host` und `webserver` aus. Beim ersten Lauf holt die
Rolle das Zertifikat bei Let's Encrypt (DNS von tvitt.de und www.tvitt.de muss auf den
vServer zeigen); danach erneuert der Container `tvitt-certbot` es selbst.

**Upload aus GitHub Actions:** Schluessel auf dem eigenen Rechner erzeugen
(`ssh-keygen -t ed25519 -N "" -C "github-deploy tvitt.de" -f tvitt-deploy`), den Inhalt von
`tvitt-deploy.pub` als `webserver_deploy_pubkey` in
`inventories/vserver/group_vars/vserver/main.yml` eintragen (oeffentlich, kein Vault noetig),
Playbook ausfuehren. Der Schluessel darf nur nach `/var/www/tvitt.de` schreiben
(`rrsync -wo`). Den privaten Schluessel als Secret in tvitt-de hinterlegen (siehe dort
`deploy/SERVER.md`). Bleibt `webserver_deploy_pubkey` leer, wird `authorized_keys` nicht angefasst.

**Automatischer Neustart:**

| Fall | Wer startet neu |
|---|---|
| nginx stuerzt ab, Docker oder der Server starten neu | Docker (`restart_policy: always`, auch wenn der Container vorher gestoppt war) |
| nginx laeuft, antwortet aber nicht mehr | Healthcheck (alle 30 s, nach 3 Fehlschlaegen "unhealthy") + Watchdog |
| Container gestoppt (`docker stop`, Paket-Update von Docker) | Watchdog (`tvitt-watchdog.timer`, jede Minute) |

```bash
docker ps --format '{{.Names}}: {{.Status}}'   # "tvitt-nginx: Up 2 hours (healthy)"
journalctl -u tvitt-watchdog --since today      # was der Watchdog getan hat
```

Absichtlich anhalten: erst `systemctl stop tvitt-watchdog.timer`, sonst startet der
Watchdog nginx nach spaetestens einer Minute wieder. Fehlt ein Container ganz, legt ihn
das Playbook neu an. Images aktualisieren: `webserver_nginx_image` /
`webserver_certbot_image` in `roles/webserver/defaults/main.yml` aendern, Playbook ausfuehren.

| Pfad | Zweck |
|---|---|
| `/opt/tvitt/nginx/nginx.conf` | Hauptkonfiguration: Log-Format, gzip, keine Versionsnummer |
| `/opt/tvitt/nginx/tvitt/default.conf` | Anfragen an die nackte IP oder fremde Namen: Verbindung schliessen |
| `/opt/tvitt/nginx/tvitt/http.conf` | Port 80: Let's-Encrypt-Pruefung, sonst Weiterleitung auf `https://tvitt.de` |
| `/opt/tvitt/nginx/tvitt/https.conf` | die Seite: HTTP/2, `www` -> `tvitt.de`, 404-Seite, Caching |
| `/opt/tvitt/nginx/tvitt/tls.conf`, `headers.conf` | TLS 1.2/1.3 (Mozilla "intermediate"), Security-Header |
| `/opt/tvitt/nginx/docker-entrypoint.d/40-tvitt-https.sh` | aktiviert HTTPS, sobald das Zertifikat da ist; laedt nginx alle 12 h neu |
| `/opt/tvitt/nginx/healthcheck.sh` | Healthcheck: fragt `/healthz` per HTTP und HTTPS ab (nur lokal erreichbar) |
| `/usr/local/sbin/tvitt-watchdog`, `/etc/systemd/system/tvitt-watchdog.*` | Watchdog, jede Minute |
| `/var/www/tvitt.de` | die Seite (von GitHub Actions befuellt), im Container nur lesbar |
| `/etc/letsencrypt` | Zertifikate (certbot schreibt, nginx liest) |
| `/var/log/nginx-tvitt` | Zugriffslog (Gruppe 101 = nginx im Container), rotiert durch `/etc/logrotate.d/nginx-tvitt` |

**Datenschutz:** nginx protokolliert vollstaendige IP, Referrer und User-Agent; die Logs
werden nach 7 Tagen geloescht. So steht es in der Datenschutzerklaerung von tvitt.de: wer
`roles/webserver/files/nginx-tvitt` aendert, muss sie anpassen.

## Monitoring (Waermepumpe -> Grafana)

```
home_pi_5                                                     vServer
 Bosch K 40 RF --lokale API--> Home Assistant (bosch_k40rf)
   -> HA-InfluxDB-Integration -> Telegraf (127.0.0.1:8086)
   -> Mosquitto (127.0.0.1, puffert)  ==Bridge ueber wg0==>  Mosquitto (10.8.0.1:1883)
                                                              -> Telegraf -> InfluxDB 2 (127.0.0.1)
                                                              -> Grafana (http://10.8.0.1:3000)
```

- Auf dem vServer laufen Mosquitto, InfluxDB, Telegraf und Grafana als
  Docker-Container mit `network_mode: host` (Daten unter `/opt/monitoring/<dienst>`).
  Docker legt so keine eigenen Portfreigaben an; die Dienste lauschen nur auf
  127.0.0.1 bzw. 10.8.0.1, Docker startet erst nach `wg-quick@wg0`.
- Messwerte werden als Line Protocol mit ihren Original-Zeitstempeln uebertragen.
- Faellt der Tunnel aus, haelt der Mosquitto auf dem Pi die Nachrichten
  (persistente Bridge-Session, auf Disk gesichert) und liefert sie nach
  (`monitoring_max_queued_messages`, Standard 100000 ~ 11 Tage).
- Auf dem vServer bestaetigt Telegraf eine Nachricht erst, wenn InfluxDB sie
  gespeichert hat; bis dahin haelt sie der Broker.
- Jeder Pi schreibt nur in seinen Prefix (`home/...`, `stall/...`), in InfluxDB
  als Tag `site`. MQTT (1883) und Grafana (3000) sind nur aus dem VPN erreichbar.
- Grafana-Dashboards (Ordner Ansible):
  - "Waermepumpe - Strom": Strom pro Tag und pro Stunde nach Verwendung
    (Heizen/Warmwasser x Verdichter/Heizstab), elektrische Leistung,
    Aussentemperatur, Arbeitszahl pro Tag, Kennzahlen fuer den Zeitraum.
    Filtert auf die Endungen der `entity_id`s der Integration bosch_k40rf.
  - "Waermepumpe - Tag": alle Werte (Temperaturen, Leistung, Energie, Schaltzustaende,
    Tabelle) fuer die Fehlersuche.
  - Die JSON-Dateien in `roles/grafana/files/dashboards/` werden von den Skripten in
    `tools/dashboards/` erzeugt: `python3 tools/dashboards/waermepumpe_strom.py
    roles/grafana/files/dashboards/waermepumpe-strom.json`. Aenderungen in der
    Grafana-Oberflaeche werden nicht gespeichert (provisioniert).

### Erstinbetriebnahme home_pi_5

1. Vaults anlegen (siehe oben), dann `vserver.yml` ausfuehren (legt MQTT-Benutzer,
   InfluxDB, Grafana an).
2. Auf home_pi_5 `raspi.yml` ausfuehren (installiert `bosch_k40rf`, Telegraf,
   Mosquitto, bindet `influxdb.yaml` in die HA-Konfiguration ein).
3. In Home Assistant einmalig von Hand:
   - **Bosch K 40 RF** hinzufuegen: IP des Gateways, "Pair with the device password",
     Login/Passwort vom Aufkleber, dann WLAN- und Funk-Taste am Gateway kurz
     gleichzeitig druecken. Gateway-Firmware muss >= 15.00.01 sein.
   - Die gewuenschten **Diagnosesignale** der Integration aktivieren (sind standardmaessig aus).
   - **InfluxDB** hinzufuegen: Version 2, Host `127.0.0.1`, Port `8086`, SSL aus,
     Token/Organisation/Bucket beliebig (z. B. `local`/`local`/`homeassistant`) –
     das ist nur der lokale Telegraf. **Ohne diesen Schritt sendet HA nichts**,
     auch wenn `influxdb.yaml` eingebunden ist.
   - Pruefen: `docker exec mosquitto mosquitto_sub -h 127.0.0.1 -t 'influx/#' -C 1 -v`
4. Grafana ueber den VPN oeffnen: `http://10.8.0.1:3000` (Ordner Ansible). Die
   Dashboards finden die Zaehler automatisch ueber die Endungen der `entity_id`s.

### access token vom K40RF holen

```bash
curl -vk -X POST "https://192.168.178.68:9442/auth/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "grant_type=password&username=username&password=PasswortOhneBindestriche&client_name=heimnetz"
```

### stall_pi_4 spaeter anbinden

`monitoring_enabled: true` in `inventories/stall_pi_4/group_vars/raspi/main.yml`,
`vault.yml` fuer stall_pi_4 anlegen, `raspi.yml` dort ausfuehren, InfluxDB-Integration
in HA wie oben einrichten. Der MQTT-Benutzer `stall_pi_4` existiert auf dem vServer bereits.

## Neuen Pi hinzufuegen

1. `inventories/stall_pi_4` nach `inventories/<name>` kopieren, `pi_name`, `wg_address`,
   LAN und `monitoring_site` anpassen, `vault.yml` anlegen.
2. Auf dem Pi `raspi.yml` mit dem neuen Inventory ausfuehren.
3. Public Key als Peer in `wg_peers` (`inventories/vserver/group_vars/vserver/main.yml`) eintragen, MQTT-Benutzer dort
   + im Vault ergaenzen, `vserver.yml` ausfuehren.

Private Schluessel und unverschluesselte Zugangsdaten nie ins Repo committen.
