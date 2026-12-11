# vserver_config

Ansible fuer den vServer (WireGuard-Server, Monitoring) und die Raspberry Pis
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
                            # telegraf_server, grafana (connection: local)
raspi.yml                   # raspi_base, wireguard_client, monitoring_client, homeassistant (connection: local)
ha_update.yml               # nur Home Assistant aktualisieren (ohne Inventory/Vault, fuer Cron)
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
ANSIBLE_ASK_VAULT_PASS=False ansible-playbook ha_update.yml
```

Es braucht kein Inventory und damit kein Vault-Passwort, laeuft also auch als
Cronjob von root (im Repo-Verzeichnis, damit `ansible.cfg` gilt), z. B. taeglich 04:17:

```
17 4 * * * cd /root/vserver_config && ANSIBLE_ASK_VAULT_PASS=False ansible-playbook ha_update.yml >> /var/log/ha_update.log 2>&1
```

## vServer (lokal)

Auf dem vServer als root im Repo-Verzeichnis:

```bash
ansible-galaxy collection install -r requirements.yml
ansible-playbook -i inventories/vserver vserver.yml
```

Das Playbook bricht ab, wenn `wg_peers` leer ist (sonst wuerden alle Peers entfernt).
`wg0.conf` wird komplett aus `wg_peers` erzeugt: jeder Peer muss dort stehen.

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
