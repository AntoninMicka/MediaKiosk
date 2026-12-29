#!/usr/bin/python3
"""Explicit host provisioning for AppSteward; never installs a legacy application copy."""
import argparse
import grp
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

DEPLOY = Path(__file__).resolve().parent
sys.path.insert(0, str(DEPLOY))
sys.path.insert(0, str(DEPLOY.parent))
from installer import PACKAGES, TV_PACKAGES


def helper(name, *arguments):
    return ['/bin/sh' if name.endswith('.sh') else '/usr/bin/python3',
            str(DEPLOY / name), *arguments]


def plan(args):
    """Keep ordering explicit: packages, capabilities, then existing system state."""
    if args.operation == 'restore':
        return [helper(*{
            'power': ('setup-power.py', '--remove'),
            'cursor': ('setup-cursor.py', 'restore'),
            'boot-splash': ('boot-splash.py', 'restore'),
        }[args.component])]
    if args.operation == 'refresh':
        return [helper('setup-power.py', '--refresh'), helper('boot-splash.py', 'refresh')]
    selected = any((args.dependencies, args.with_drm, args.input_controls,
                    args.power_controls, args.boot_splash, args.show_cursor, args.with_tv, args.with_tvheadend, args.tv_hat, args.tvheadend_permissions, args.display_layout, args.display_power))
    if not selected:
        raise ValueError('Vyber alespoň jeden systémový krok; --help vypíše možnosti.')
    commands = []
    # Optional features need only their own packages unless base dependencies
    # were requested. Do not copy/manage the application with installer.main().
    packages = list(PACKAGES) if args.dependencies else []
    if args.with_tv or args.with_tvheadend:
        packages += TV_PACKAGES
    if args.with_tvheadend:
        packages.append('tvheadend')
    if args.with_drm:
        packages.append('libwidevinecdm0')
    if args.display_power:
        packages += ['python3-evdev', 'libxss1', 'systemd']
    if args.power_controls:
        packages.append('sudo')
    if args.boot_splash:
        packages += ['plymouth', 'plymouth-themes', 'initramfs-tools']
    if packages:
        commands += [['sudo', 'apt-get', 'update'],
                     ['sudo', 'apt-get', 'install', '-y', *dict.fromkeys(packages)]]
    if args.with_drm:
        commands.append(['/usr/bin/python3', '-c',
                         'from mediakiosk.drm import find_widevine; '
                         'p=find_widevine(); print("Widevine CDM:", p or "nenalezen"); '
                         'raise SystemExit(0 if p else 2)'])
    if args.display_layout:
        commands.append(helper('setup-display.py'))
    if args.display_power:
        commands.append(helper('setup-display-power.py'))
    if args.tv_hat or args.with_tvheadend or args.tvheadend_permissions:
        commands.append(helper('setup-tv.py', *(['--tv-hat'] if args.tv_hat else []), *(['--permissions'] if args.with_tvheadend or args.tvheadend_permissions else [])))
    if args.input_controls:
        commands.append(helper('setup-input.sh'))
    if args.power_controls:
        commands.append(helper('setup-power.py'))
    if args.show_cursor:
        commands.append(helper('setup-cursor.py', 'enable'))
    if args.boot_splash:
        commands.append(helper('boot-splash.py', 'install'))
    return commands


def file_status(path):
    try:
        path.stat()
        return 'present'
    except FileNotFoundError:
        return 'absent'
    except OSError:
        return 'unknown'


def backup_status(path):
    """Inspect managed fingerprints, without printing backup/configuration contents."""
    result = {'path': str(path), 'state': file_status(path)}
    if result['state'] != 'present':
        return result
    try:
        saved = json.loads(path.read_text())
        if not isinstance(saved, dict):
            raise ValueError('Invalid backup')
        fingerprints = saved.get('installed')
        if not isinstance(fingerprints, dict) or not fingerprints:
            raise ValueError('Missing fingerprints')
        result['files'] = {}
        for filename, digest in fingerprints.items():
            if not isinstance(filename, str) or not Path(filename).is_absolute():
                raise ValueError('Invalid backup path')
            if digest is not None and (not isinstance(digest, str) or len(digest) != 64):
                raise ValueError('Invalid fingerprint')
            target = Path(filename)
            try:
                matches = not target.exists() if digest is None else hashlib.sha256(target.read_bytes()).hexdigest() == digest
                result['files'][filename] = 'matches' if matches else 'changed'
            except FileNotFoundError:
                result['files'][filename] = 'missing'
            except OSError:
                result['files'][filename] = 'unknown'
    except (OSError, ValueError, TypeError):
        result['state'] = 'unknown'
    return result


def status():
    uid = os.getuid()
    try:
        group = grp.getgrnam('mediakiosk-input')
        input_group = group.gr_gid in [os.getgid(), *os.getgroups()]
    except KeyError:
        input_group = False
    files = [
        '/etc/udev/rules.d/70-mediakiosk-uinput.rules',
        '/etc/udev/rules.d/72-mediakiosk-display-power.rules',
        '/etc/modules-load.d/mediakiosk-uinput.conf',
        f'/etc/sudoers.d/mediakiosk-power-{uid}',
        f'/etc/polkit-1/rules.d/60-mediakiosk-power-{uid}.rules',
        '/etc/systemd/system/localdisplay.service.d/90-mediakiosk.conf',
        '/etc/systemd/system/plymouth-quit.service.d/90-mediakiosk.conf',
        '/usr/share/plymouth/themes/mediakiosk/mediakiosk.plymouth',
        '/etc/plymouth/plymouthd.conf',
        '/boot/firmware/config.txt', '/boot/firmware/cmdline.txt',
        '/boot/config.txt', '/boot/cmdline.txt',
    ]
    result = {
        'uid': uid,
        'tools': {name: shutil.which(name) for name in
                  ('amixer', 'pactl', 'xdotool', 'wmctrl', 'xinput', 'xset',
                   'cec-ctl', 'systemd-inhibit', 'sudo', 'apt-get', 'update-initramfs', 'plymouth')},
        'files': {name: file_status(Path(name)) for name in files},
        'input_group_active_in_this_process': input_group,
        'uinput': {'state': file_status(Path('/dev/uinput')),
                   'writable_by_this_process': os.access('/dev/uinput', os.W_OK)},
        'boot_splash_backup': backup_status(Path('/var/lib/mediakiosk/boot-splash/backup.json')),
        'cursor_backup': {'path': '/var/lib/mediakiosk/cursor.json',
                          'state': file_status(Path('/var/lib/mediakiosk/cursor.json'))},
        'note': 'Přítomnost souboru není ověření funkce. Nečitelný stav je unknown; '
                'skupiny SSH procesu nemusejí odpovídat grafické relaci. '
                'GUI, zvuk, DRM přehrávání, kurzor a boot nebyly ověřeny.',
    }
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    sub.add_parser('status', help='Read-only systémový inventář, bez sudo a bez změn.')
    setup = sub.add_parser('setup', help='Výslovná příprava vybraných systémových funkcí.')
    for flag in ('dependencies', 'with-drm', 'input-controls', 'power-controls', 'boot-splash', 'show-cursor', 'with-tv', 'with-tvheadend', 'tv-hat', 'tvheadend-permissions', 'display-layout', 'display-power'):
        setup.add_argument('--' + flag, action='store_true')
    refresh = sub.add_parser('refresh', help='Obnovit jen již zapnuté napájení a boot splash.')
    restore = sub.add_parser('restore', help='Vrátit jednu systémovou funkci původním helperem.')
    restore.add_argument('component', choices=('power', 'cursor', 'boot-splash'))
    for command in (setup, refresh, restore):
        command.add_argument('--dry-run', action='store_true', help='Pouze vypsat plán, nic neprovést.')
    args = parser.parse_args(argv)
    try:
        if args.operation == 'status':
            print(json.dumps(status(), ensure_ascii=False, indent=2))
            return 0
        commands = plan(args)
        if args.dry_run:
            print(json.dumps(commands, ensure_ascii=False, indent=2))
            return 0
        if os.getuid() == 0:
            raise ValueError('Spusť jako běžný kiosk uživatel, bez sudo před AppStewardem.')
        for command in commands:
            subprocess.run(command, cwd=DEPLOY.parent, check=True)
        print('Systémové kroky dokončeny. Relace ani zařízení nebyly restartovány. '
              'Nové skupiny/kurzor vyžadují nový start grafické relace; splash nový boot.')
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        print('Systémová příprava selhala: ' + str(exc) +
              '\nDalší kroky nebyly provedeny. Ověř dílčí stav; systémové změny '
              'nevrací AppSteward rollback.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
