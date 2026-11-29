#!/bin/sh
set -eu
# Run from user account, not as root. No moOde files are modified.
sudo apt-get update
sudo apt-get install -y python3 python3-pyside6.qtwidgets python3-pyside6.qtwebenginewidgets alsa-utils qt6-wayland python3-evdev xdotool wmctrl v4l-utils
/usr/bin/python3 -c 'from PySide6.QtWebEngineWidgets import QWebEngineView; print("Qt WebEngine OK")'
printf '\nSpuštění: cd do adresáře MediaKiosk a /usr/bin/python3 main.py\n'
