#!/bin/sh
# Explicitly invoked provisioning only; GUI always runs as an ordinary user.
set -eu
if [ "$(id -u)" = 0 ]; then
    echo 'Spusť jako běžný uživatel (skript použije sudo).' >&2
    exit 1
fi
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
if [ "${1:-}" != '' ]; then
    echo 'Použití: setup-input.sh' >&2
    exit 2
fi
kiosk_user=$(id -un)
service_user=$(systemctl show localdisplay.service --property=User --value 2>/dev/null || true)
if [ -n "$service_user" ] && [ "$service_user" != "$kiosk_user" ]; then
    echo "Chyba: localdisplay.service běží jako $service_user, ale instalaci spouští $kiosk_user." >&2
    exit 1
fi
sudo groupadd -f mediakiosk-input
sudo install -m 0644 "$script_dir/70-mediakiosk-uinput.rules" /etc/udev/rules.d/70-mediakiosk-uinput.rules
sudo usermod -aG mediakiosk-input "$kiosk_user"
module_config=$(mktemp)
trap 'rm -f -- "$module_config"' EXIT HUP INT TERM
printf 'uinput\n' > "$module_config"
sudo install -m 0644 "$module_config" /etc/modules-load.d/mediakiosk-uinput.conf
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput
sudo udevadm settle --timeout=10
if [ ! -c /dev/uinput ]; then
    echo 'Chyba: po načtení modulu nevzniklo /dev/uinput.' >&2
    exit 1
fi
# sudo starts a fresh process with the user's current supplementary groups.
# Opening the write-only node emits no keys and creates no virtual device.
sudo -u "$kiosk_user" /usr/bin/python3 -c 'import os; fd=os.open("/dev/uinput", os.O_WRONLY|os.O_NONBLOCK); os.close(fd); print("Ověřeno: kiosk účet může zapisovat do /dev/uinput (žádné vstupy nebyly odeslány).")'
printf 'uinput připraven a nastaven pro další boot. Pro načtení nové skupiny restartuj localdisplay.service nebo zařízení; samotný restart aplikace nemusí stačit. GUI nespouštěj přes sudo.\n'
