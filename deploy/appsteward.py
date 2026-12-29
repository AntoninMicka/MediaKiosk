#!/usr/bin/python3
"""MediaKiosk contract for AppSteward; no service activation or system installation."""
import argparse
from ctypes import CDLL
from ctypes.util import find_library
import importlib
import json
import os
from pathlib import Path
import shlex
import shutil
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def system_actions():
    helper = ['/usr/bin/python3', '{release}/deploy/system.py']
    actions = {
        'system-status': {
            'description': 'Systémový inventář bez změn a bez sudo; nečitelný stav zůstává neověřený.',
            'command': [*helper, 'status'],
        },
    }
    for name, description in (
        ('setup', 'Závislosti/DRM, uinput, napájení, kurzor a splash podle výslovných přepínačů. --help / --dry-run.'),
        ('refresh', 'Obnovit již zapnuté napájení a boot splash po aktualizaci. --dry-run vypíše plán.'),
        ('restore', 'Vrátit jednu funkci: power, cursor nebo boot-splash. Nevrací kód ani aplikační data.'),
    ):
        actions['system-' + name] = {
            'description': description, 'command': [*helper, name],
            'requires_stopped': True, 'terminal': True, 'timeout': 3600,
        }
    actions['make-launcher'] = {
        'description': 'Připravit stabilní launcher pro danou instanci; vyžaduje --wrapper, --instance, --output.',
        'command': ['/usr/bin/python3', '{release}/deploy/appsteward.py', 'launcher'],
    }
    actions['moode-profile'] = {
        'description': 'Připravit nový xinit profil; --help vypíše vstupy. Nic neaktivuje.',
        'command': ['/usr/bin/python3', '{release}/deploy/moode.py'],
    }
    for name, command, description in (
        ('reboot-schedule', ['-r', '+1'], 'Výslovně naplánovat restart zařízení za minutu.'),
        ('reboot-cancel', ['-c'], 'Zrušit naplánované vypnutí/restart přes shutdown -c.'),
    ):
        actions[name] = {'description': description,
                         'command': ['sudo', 'shutdown', *command], 'terminal': True}
    return actions


def manifest(repository, branch='main'):
    registry = ROOT / 'deploy' / 'appsteward.json'
    if not registry.is_file():registry = ROOT / 'deploy' / 'appsteward.template.json'
    deployments = json.loads(registry.read_text()).get('deployments', {}) if registry.is_file() else {}
    helper = ['/usr/bin/python3', '{release}/deploy/appsteward.py']
    return {
        'schema': 1, 'id': 'mediakiosk', 'name': 'MediaKiosk',
        'description': 'Mediální kiosek pro místní displej a TV. Startuj z existující grafické relace.',
        'default_action': 'run',
        'source': {'repository': repository, 'branch': branch},
        'deployments': deployments,
        'environment': {f'XDG_{key}_HOME': '{instance}/' + value for key, value in
                        [('CONFIG', 'config'), ('DATA', 'data'), ('STATE', 'state'), ('CACHE', 'cache')]},
        'commands': {
            'help': ['/usr/bin/python3', '{release}/main.py', '--help'],
            'run': ['/usr/bin/python3', '{release}/deploy/session.py'],
            'stop': ['/usr/bin/python3', '{release}/deploy/session.py', '--stop'],
            'status': ['/usr/bin/python3', '{release}/deploy/session.py', '--status'],
            'check': [*helper, 'check'], 'idle': [*helper, 'idle'],
            'prepare': [*helper, 'prepare'],
            'activate': [*helper, 'activate'], 'deactivate': [*helper, 'deactivate'],
        },
        'actions': {
            'catalog': {'description': 'Katalog podporovaných webových a externích aplikací.',
                        'command': [*helper, 'catalog']},
            'diagnostics': {'description': 'Kontrola konfigurace, knihoven a nástrojů bez spuštění GUI.',
                            'command': [*helper, 'check']},
            'migration-plan': {'description':'Inventář převzetí konfigurace, profilu a spouštěčů bez změn.',
                               'command':[*helper,'migration-plan']},
            'activate-launchers': {'description':'Převzít stabilní spouštěče do vybrané instance; původní data zachová.',
                                   'command':[*helper,'activate'],'requires_stopped':True},
            'restore-launchers': {'description':'Obnovit původní spouštěče; nemaže data ani původní instalaci.',
                                  'command':[*helper,'deactivate'],'requires_stopped':True},
            'live-tv-demo': {'description':'Interaktivní demo Živé TV bez tuneru; ukončení přes stop.',
                             'command':['/usr/bin/python3','{release}/deploy/session.py','--demo-live-tv'],
                             'requires_stopped':True,'timeout':86400},
            **system_actions(),
        },
        'credentials': {},
        'updates': {'mode': 'manual', 'start_hour': 3, 'end_hour': 5},
    }


def tv_problems(cfg):
    """Report optional TV readiness without exposing exception/server contents."""
    problems = []
    for module, package in (('PySide6.QtNetwork', 'python3-pyside6.qtnetwork'),
                            ('PySide6.QtOpenGLWidgets', 'python3-pyside6.qtopenglwidgets')):
        try:
            importlib.import_module(module)
        except (ImportError, OSError):
            problems.append('Živá TV: nelze načíst '+module+'; balíček '+package+' (--with-tv).')
    library = find_library('mpv')
    try:
        if not library:
            raise OSError
        CDLL(library)
    except OSError:
        problems.append('Živá TV: nelze načíst libmpv2 (--with-tv).')
    from mediakiosk.tvh_config import settings, credentials
    try:
        credentials(settings(cfg.get('liveTV', {}).get('tvheadend', {})))
    except ValueError:
        problems.append('Živá TV: soukromý soubor s přihlášením nelze načíst; '
                        'ověř cestu, vlastníka, práva 600 a JSON username/password.')
    return problems


def check(strict_tv=False):
    """Check candidate code/dependencies without starting Qt or writing user data."""
    from mediakiosk.config import load
    cfg = load()
    problems = []
    for module in ('PySide6.QtWidgets', 'PySide6.QtWebEngineWidgets', 'evdev'):
        try:
            importlib.import_module(module)
        except (ImportError, OSError) as exc:
            problems.append(f'{module}: {exc}')
    optional_tv = tv_problems(cfg) if strict_tv or cfg.get('liveTV', {}).get('enabled') else []
    if strict_tv:
        problems.extend(optional_tv)
    required = ('amixer', 'pactl', 'xdotool', 'wmctrl', 'xinput', 'xset')
    missing = [name for name in required if shutil.which(name) is None]
    if missing:
        problems.append('Chybí systémové nástroje: ' + ', '.join(missing))
    if problems:
        raise ValueError('; '.join(problems))
    # Compile in memory: release checks must not leave bytecode in user data.
    for directory in ('mediakiosk', 'deploy'):
        for path in (ROOT / directory).glob('*.py'):
            compile(path.read_bytes(), str(path), 'exec')
    compile((ROOT / 'main.py').read_bytes(), str(ROOT / 'main.py'), 'exec')
    if optional_tv and not strict_tv:
        for problem in optional_tv:
            print('Upozornění: '+problem, file=sys.stderr)
        print('Živá TV zatím není připravená; ostatní režimy a aktualizace zůstávají dostupné.', file=sys.stderr)
    print('Konfigurace, Python moduly a systémové nástroje: OK. Živé GUI, DRM a hardware neověřeny.')
    return 0


def launcher(wrapper, instance, output):
    """Stable launcher for xinit/autostart, independent of the selected release."""
    if not wrapper.is_absolute() or not instance.is_absolute():
        raise ValueError('Wrapper i instance musí mít absolutní cestu.')
    if not wrapper.is_file() or not os.access(wrapper, os.X_OK):
        raise ValueError('Wrapper musí být nainstalovaný spustitelný soubor.')
    if any(c in str(path) for path in (wrapper, instance) for c in ('\n', '\r', '\0')):
        raise ValueError('Cesty nesmějí obsahovat řídicí znaky.')
    text = ('#!/bin/sh\n# MediaKiosk AppSteward launcher\nexec ' + shlex.join(
        [str(wrapper), '--instance', str(instance), 'run', '--']) + ' "$@"\n')
    # Refuse overwrites, including symlinks. Never activate an autostart here.
    with output.open('x') as stream:
        stream.write(text)
    output.chmod(0o700)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    generate = sub.add_parser('manifest', help='Vypsat veřejný manifest do stdout.')
    generate.add_argument('--repository', required=True, help='Git zdroj dostupný z cílového stroje.')
    generate.add_argument('--branch', default='main')
    generate.add_argument('--output', type=Path, help='Uložit manifest atomicky; zachová uložené cíle projektu.')
    make_launcher = sub.add_parser('launcher', help='Vytvořit stabilní launcher; nic neaktivuje.')
    make_launcher.add_argument('--wrapper', type=Path, required=True)
    make_launcher.add_argument('--instance', type=Path, required=True)
    make_launcher.add_argument('--output', type=Path, required=True)
    diagnostics = sub.add_parser('check')
    diagnostics.add_argument('--tv-channels', action='store_true', help='Vypsat seznam stanic z Tvheadendu bez přehrávání nebo ladění')
    diagnostics.add_argument('--tv', action='store_true', help='Vyžadovat připravenost volitelné Živé TV')
    for action in ('idle', 'catalog','prepare','activate','deactivate','migration-plan'):
        sub.add_parser(action)
    args = parser.parse_args(argv)
    try:
        if args.action == 'manifest':
            text = json.dumps(manifest(args.repository, args.branch), ensure_ascii=False, indent=2) + '\n'
            if args.output:
                fd, temporary = tempfile.mkstemp(prefix='.manifest-', dir=args.output.parent)
                try:
                    with os.fdopen(fd, 'w', encoding='utf-8') as stream:stream.write(text)
                    os.replace(temporary, args.output)
                finally:
                    Path(temporary).unlink(missing_ok=True)
            else:print(text, end='')
        elif args.action == 'launcher':
            launcher(args.wrapper, args.instance, args.output)
        elif args.action in ('activate','deactivate','migration-plan'):
            from managed import main as manage
            return manage(['plan' if args.action=='migration-plan' else args.action])
        elif args.action == 'prepare':
            from managed import settings
            settings()
        elif args.action == 'check':
            result=check(strict_tv=args.tv)
            if args.tv_channels:
                from mediakiosk.config import load
                from mediakiosk.tv_diagnostics import channel_report
                report=channel_report(load().get('liveTV',{}).get('tvheadend',{}))
                print(json.dumps(report,ensure_ascii=False,indent=2))
                return 0 if any(api['status']=='ok' for api in report['apis'].values()) else 2
            return result
        elif args.action == 'catalog':
            from mediakiosk.config import catalog
            print(json.dumps(catalog(), ensure_ascii=False, indent=2))
        elif args.action == 'idle':
            from session import control
            # Unknown or inaccessible session state must defer updates.
            return 0 if control('status', strict=True) == 'Neběží.' else 1
    except (OSError, ValueError, ImportError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
