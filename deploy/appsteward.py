#!/usr/bin/python3
"""MediaKiosk contract for AppSteward; no service activation or system installation."""
import argparse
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
        },
        'actions': {
            'catalog': {'description': 'Katalog podporovaných webových a externích aplikací.',
                        'command': [*helper, 'catalog']},
            'diagnostics': {'description': 'Kontrola konfigurace, knihoven a nástrojů bez spuštění GUI.',
                            'command': [*helper, 'check']},
        },
        'credentials': {},
        'updates': {'mode': 'manual', 'start_hour': 3, 'end_hour': 5},
    }


def check():
    """Check candidate code/dependencies without starting Qt or writing user data."""
    from mediakiosk.config import load
    load()
    problems = []
    for module in ('PySide6.QtWidgets', 'PySide6.QtWebEngineWidgets', 'evdev'):
        try:
            importlib.import_module(module)
        except (ImportError, OSError) as exc:
            problems.append(f'{module}: {exc}')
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
    for action in ('check', 'idle', 'catalog'):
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
        elif args.action == 'check':
            return check()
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
