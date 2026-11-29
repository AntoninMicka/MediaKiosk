#!/bin/sh
# Explicitly invoked provisioning only; GUI always runs as an ordinary user.
set -eu
if [ "$(id -u)" = 0 ]; then
    echo 'Spusť jako běžný uživatel (skript použije sudo).' >&2
    exit 1
fi
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
sudo groupadd -f mediakiosk-input
sudo install -m 0644 "$script_dir/70-mediakiosk-uinput.rules" /etc/udev/rules.d/70-mediakiosk-uinput.rules
sudo usermod -aG mediakiosk-input "$(id -un)"
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput
printf 'Odhlas se a znovu přihlas. GUI nespouštěj přes sudo. Modul uinput po restartu případně načti znovu.\n'
