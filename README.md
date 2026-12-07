# vserver_config

Ansible fuer den vServer (WireGuard-Server) und die Raspberry Pis
(Home Assistant in Docker + WireGuard-Client zum vServer).

| Host        | Inventory                 | Playbook      | Ausfuehrung        | Tunnel-IP | LAN hinter dem Host            |
|-------------|---------------------------|---------------|--------------------|-----------|--------------------------------|
| vServer     | `inventories/vserver`     | `vserver.yml` | per SSH            | 10.8.0.1  | –                              |
| MacBook     | –                         | –             | `clients/macbook.conf.example` | 10.8.0.2 | –                   |
| stall_pi_4  | `inventories/stall_pi_4`  | `raspi.yml`   | lokal auf dem Pi   | 10.8.0.5  | 192.168.170.0/24 (weitergeleitet) |
| home_pi_5   | `inventories/home_pi_5`   | `raspi.yml`   | lokal auf dem Pi   | 10.8.0.6  | 192.168.178.0/24 (nicht weitergeleitet) |

## Struktur

```
ansible.cfg
requirements.yml
vserver.yml                 # Rolle wireguard_server
raspi.yml                   # Rollen raspi_base, homeassistant, wireguard_client (connection: local)
inventories/
  vserver/                  # hosts.yml, group_vars/vserver/peers.yml(.example), peers.yml gitignored
  stall_pi_4/               # hosts.yml (localhost), group_vars/raspi.yml
  home_pi_5/                # hosts.yml (localhost), group_vars/raspi.yml
roles/
  wireguard_server/  raspi_base/  homeassistant/  wireguard_client/
clients/macbook.conf.example
```

Gemeinsame Werte stehen in `roles/*/defaults/main.yml`, alles Pi-spezifische
(Tunnel-IP, LAN, Benutzer) in `inventories/<pi>/group_vars/raspi.yml`.

## Raspberry Pi (lokal)

Auf dem Pi (Raspberry Pi OS Lite) das Repo klonen und im Repo-Verzeichnis:

```bash
sudo apt install -y ansible git
ansible-galaxy collection install -r requirements.yml
ansible-playbook -i inventories/stall_pi_4 raspi.yml --ask-become-pass   # bzw. inventories/home_pi_5
```

Nur einzelne Teile: `--tags system`, `--tags homeassistant`, `--tags wireguard`.

Das Playbook gibt am Ende den Public Key des Pi und die passenden `allowed_ips`
fuer den vServer aus. Home Assistant: `http://<pi-ip>:8123`.

## vServer (per SSH)

```bash
cp inventories/vserver/group_vars/vserver/peers.yml.example inventories/vserver/group_vars/vserver/peers.yml
# Public Keys eintragen
ansible-playbook -i inventories/vserver vserver.yml
```

Das Playbook bricht ab, wenn `wg_peers` leer ist (sonst wuerden alle Peers entfernt).

## Neuen Pi hinzufuegen

1. `inventories/stall_pi_4` nach `inventories/<name>` kopieren, `pi_name`, `wg_address` und LAN anpassen.
2. Auf dem Pi `raspi.yml` mit dem neuen Inventory ausfuehren.
3. Public Key als Peer in `peers.yml` eintragen und `vserver.yml` ausfuehren.

Private Schluessel nie ins Repo committen.
