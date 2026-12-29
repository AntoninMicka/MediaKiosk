#!/usr/bin/python3
"""User installation or SSH deployment, with optional system boot splash."""
import argparse
import io
import os
from pathlib import Path
import shlex
import subprocess
import tarfile
from manage import ROOT, CONTENT

PACKAGES = ['python3', 'python3-pyside6.qtwidgets', 'python3-pyside6.qtwebenginewidgets',
            'alsa-utils', 'pulseaudio-utils', 'qt6-wayland', 'python3-evdev', 'xdotool', 'x11-xserver-utils', 'libxss1', 'wmctrl', 'v4l-utils', 'xinput']


TV_PACKAGES = ['libmpv2', 'python3-pyside6.qtopenglwidgets', 'python3-pyside6.qtnetwork']

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--defer-boot-refresh', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--show-cursor', action='store_true', help='Povolit kurzor v existujícím spravovaném moOde xinit profilu')
    parser.add_argument('--input-controls', action='store_true', help='Připravit uinput a oprávnění virtuální klávesnice/touchpadu')
    parser.add_argument('--display-power', action='store_true', help='Připravit samostatné uspávání podsvitu DSI a fyzické PWR na Pi 5')
    parser.add_argument('--power-controls', action='store_true', help='Povolit restart/vypnutí z GUI pro kiosk účet pomocí omezeného sudoers pravidla')
    parser.add_argument('--boot-splash', action='store_true', help='Zapnout systémový Plymouth splash na Raspberry Pi s initramfs')
    parser.add_argument('--reboot', action='store_true', help='Po úspěšné instalaci naplánovat restart cíle za 1 minutu (sudo)')
    parser.add_argument('--with-tv', action='store_true', help='Doplnit vložený libmpv přehrávač DVB-T2')
    parser.add_argument('--with-tvheadend', action='store_true', help='Instalovat balíček Tvheadend z repozitáře OS a ověřit účet služby')
    parser.add_argument('--tv-hat', action='store_true', help='Doplnit dtoverlay=rpi-tv se zálohou (RPi 5, vyžaduje restart)')
    parser.add_argument('--with-drm', action='store_true', help='Doplnit systémový Widevine (libwidevinecdm0 z repozitáře cíle)')
    parser.add_argument('--remote', help='SSH cíl, například tonda@raspberrypi.local')
    parser.add_argument('--port', type=int, default=22)
    parser.add_argument('--prefix', help='Absolutní instalační prefix na cíli (výchozí ~/.local)')
    parser.add_argument('--skip-deps', action='store_true', help='Závislosti jsou již nainstalované')
    parser.add_argument('--autostart', action='store_true', help='Zapnout XDG autostart pro desktop')
    args = parser.parse_args(argv)
    if args.prefix and not Path(args.prefix).is_absolute(): parser.error('--prefix musí být absolutní cesta na cíli')
    if not 1 <= args.port <= 65535: parser.error('Neplatný SSH port')
    packages = PACKAGES + (['libwidevinecdm0'] if args.with_drm else [])
    if args.with_tv or args.with_tvheadend: packages += TV_PACKAGES
    if args.with_tvheadend: packages += ['tvheadend']
    if args.display_power: packages += ['systemd']
    if args.power_controls: packages += ['sudo']
    if args.boot_splash: packages += ['plymouth','plymouth-themes','initramfs-tools']
    options = []
    if args.with_drm: options += ['--with-drm']
    if args.with_tv or args.with_tvheadend: options += ['--with-tv']
    if args.prefix: options += ['--prefix', args.prefix]
    if args.skip_deps: options += ['--skip-deps']
    if args.autostart: options += ['--autostart']
    if args.remote:
        if args.remote.startswith('-') or any(c.isspace() for c in args.remote): parser.error('Neplatný SSH cíl')
        ssh = ['ssh', '-p', str(args.port), args.remote]
        # Authenticate sudo on a terminal before streaming the archive over stdin.
        if not args.skip_deps:
            subprocess.run(ssh[:1]+['-t']+ssh[1:]+['sudo apt-get update && sudo apt-get install -y '+shlex.join(packages)], check=True)
        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode='w:gz') as archive:
            for name in CONTENT:
                archive.add(ROOT/name, arcname=name, filter=lambda info: None if '__pycache__' in Path(info.name).parts or Path(info.name).parts[-2:] == ('deploy','appsteward.json') else info)
        command = ('set -eu; work=$(mktemp -d); trap \'rm -rf -- "$work"\' EXIT HUP INT TERM; '
                   'tar -xzf - -C "$work"; /usr/bin/python3 "$work/deploy/installer.py" --skip-deps --defer-boot-refresh '+shlex.join([o for o in options if o != '--skip-deps']))
        subprocess.run(ssh+[command], input=data.getvalue(), check=True)
        if args.tv_hat or args.with_tvheadend:
            helper = shlex.quote(args.prefix+'/lib/mediakiosk/deploy/setup-tv.py') if args.prefix else '"$HOME/.local/lib/mediakiosk/deploy/setup-tv.py"'
            flags = (['--tv-hat'] if args.tv_hat else []) + (['--permissions'] if args.with_tvheadend else [])
            subprocess.run(ssh[:1]+['-t']+ssh[1:]+['/usr/bin/python3 '+helper+' '+shlex.join(flags)],check=True)
        if args.display_power:
            helper = shlex.quote(args.prefix+'/lib/mediakiosk/deploy/setup-display-power.py') if args.prefix else '"$HOME/.local/lib/mediakiosk/deploy/setup-display-power.py"'
            subprocess.run(ssh[:1]+['-t']+ssh[1:]+['/usr/bin/python3 '+helper],check=True)
        if args.show_cursor:
            helper = shlex.quote(args.prefix+'/lib/mediakiosk/deploy/setup-cursor.py') if args.prefix else '"$HOME/.local/lib/mediakiosk/deploy/setup-cursor.py"'
            subprocess.run(ssh[:1]+['-t']+ssh[1:]+['/usr/bin/python3 '+helper],check=True)
        if args.input_controls:
            helper = shlex.quote(args.prefix+'/lib/mediakiosk/deploy/setup-input.sh') if args.prefix else '"$HOME/.local/lib/mediakiosk/deploy/setup-input.sh"'
            subprocess.run(ssh[:1]+['-t']+ssh[1:]+['/bin/sh '+helper],check=True)
        helper = shlex.quote(args.prefix+'/lib/mediakiosk/deploy/setup-power.py') if args.prefix else '"$HOME/.local/lib/mediakiosk/deploy/setup-power.py"'
        subprocess.run(ssh[:1]+['-t']+ssh[1:]+['/usr/bin/python3 '+helper+('' if args.power_controls else ' --refresh')], check=True)
        # Refresh existing boot theme even when an update omits --boot-splash.
        helper = shlex.quote(args.prefix+'/lib/mediakiosk/deploy/boot-splash.py') if args.prefix else '"$HOME/.local/lib/mediakiosk/deploy/boot-splash.py"'
        subprocess.run(ssh[:1]+['-t']+ssh[1:]+['/usr/bin/python3 '+helper+(' install' if args.boot_splash else ' refresh')], check=True)
        if args.reboot:
            subprocess.run(ssh[:1]+['-t']+ssh[1:]+['sudo shutdown -r +1'], check=True)
            print('Instalace dokončena. Restart vzdáleného cíle naplánován za 1 minutu; zrušení na cíli: sudo shutdown -c', flush=True)
        return
    if os.getuid() == 0: parser.error('Spusť jako běžný uživatel, ne root.')
    if not args.skip_deps:
        subprocess.run(['sudo', 'apt-get', 'update'], check=True)
        subprocess.run(['sudo', 'apt-get', 'install', '-y', *packages], check=True)
    subprocess.run(['/usr/bin/python3', '-c', 'from PySide6.QtWebEngineWidgets import QWebEngineView'], check=True)
    if args.with_drm:
        subprocess.run(['/usr/bin/python3', '-c',
                        'from mediakiosk.drm import find_widevine; p=find_widevine(); '
                        'print("Widevine CDM:", p or "nenalezen pro tuto architekturu"); '
                        'raise SystemExit(0 if p else 2)'], cwd=ROOT, check=True)
        print('Widevine nalezen. Po restartu ověř tlačítkem DRM kodeky a CDM, potom přehraj obsah své služby.')
    prefix = ['--prefix' , args.prefix] if args.prefix else []
    subprocess.run(['/usr/bin/python3', str(ROOT/'deploy/manage.py'), 'install', *prefix], check=True)
    if args.autostart:
        subprocess.run(['/usr/bin/python3', str(ROOT/'deploy/manage.py'), 'enable-autostart', *prefix], check=True)
    if (args.tv_hat or args.with_tvheadend) and not args.defer_boot_refresh:
        subprocess.run(['/usr/bin/python3',str(ROOT/'deploy/setup-tv.py'),*(['--tv-hat'] if args.tv_hat else []),*(['--permissions'] if args.with_tvheadend else [])],check=True)
    if args.show_cursor and not args.defer_boot_refresh:
        subprocess.run(['/usr/bin/python3',str(ROOT/'deploy/setup-cursor.py')],check=True)
    if args.display_power and not args.defer_boot_refresh:
        subprocess.run(['/usr/bin/python3',str(ROOT/'deploy/setup-display-power.py')],check=True)
    if args.input_controls and not args.defer_boot_refresh:
        subprocess.run(['/bin/sh',str(ROOT/'deploy/setup-input.sh')],check=True)
    if not args.defer_boot_refresh:
        subprocess.run(['/usr/bin/python3',str(ROOT/'deploy/setup-power.py'),*([] if args.power_controls else ['--refresh'])],check=True)
    if not args.defer_boot_refresh:
        subprocess.run(['/usr/bin/python3',str(ROOT/'deploy/boot-splash.py'),'install' if args.boot_splash else 'refresh'],check=True)
    if args.reboot:
        subprocess.run(['sudo', 'shutdown', '-r', '+1'], check=True)
        print('Instalace dokončena. Restart naplánován za 1 minutu; zrušení: sudo shutdown -c', flush=True)
        return
    print('Aplikace připravena. Spuštění: '+str(Path(args.prefix or Path.home()/'.local')/'bin/mediakiosk')+' --windowed')


if __name__ == '__main__':
    try: main()
    except (OSError, subprocess.SubprocessError) as exc:
        raise SystemExit('Instalační krok selhal: '+str(exc)+'\nPodrobnosti příčiny jsou ve výpisu tohoto kroku výše. Již nainstalovaná aplikace zůstává zachována; po chybě se restart neplánuje.')
