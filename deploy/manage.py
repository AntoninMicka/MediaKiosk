#!/usr/bin/python3
"""User installation and explicit XDG autostart. Config and browser data are preserved."""
import argparse
import json
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent.parent
VERSION = '0.3.2'
CONTENT = ('main.py','mediakiosk','config','deploy','tests','README.md','OPERATIONS.md','TODO.md','requirements.txt','mediakiosk.sh','tools','demo_live_tv.py')


def desktop_quote(value):
    if any(c in value for c in ('\n','\r','=')):raise ValueError('Cesta autostartu nesmí obsahovat nový řádek ani znak =.')
    return '"'+value.replace('\\','\\\\\\\\').replace('"','\\\\"').replace('`','\\\\`').replace('$','\\\\$').replace('%','%%')+'"'


def autostart_path():
    return Path(os.environ.get('XDG_CONFIG_HOME',str(Path.home()/'.config')))/'autostart/mediakiosk.desktop'


def install(prefix):
    target = prefix/'lib/mediakiosk'; launcher = prefix/'bin/mediakiosk'
    if ROOT==target or ROOT.is_relative_to(target):raise ValueError('Instalaci spusť z rozbaleného balíčku mimo cílovou složku.')
    if target.is_symlink() or launcher.is_symlink():raise ValueError('Instalační cíl nesmí být symlink.')
    if target.exists() and not (target/'.mediakiosk-install.json').is_file():
        raise ValueError('Cíl existuje bez instalačního manifestu; nebude přepsán.')
    if launcher.exists() and 'MediaKiosk managed launcher' not in launcher.read_text():
        raise ValueError('Existující launcher nepatří MediaKiosk.')
    from session import control
    if control('status')=='Běží.':raise ValueError('Nejdříve ukonči běžící MediaKiosk pomocí --stop.')
    # Prepare beside destination, so a failed copy cannot leave a half-updated application.
    target.parent.mkdir(parents=True,exist_ok=True)
    import tempfile
    staging = Path(tempfile.mkdtemp(prefix='.mediakiosk-',dir=target.parent))
    backup = target.with_name('.mediakiosk-previous')
    try:
        for name in CONTENT:
            src = ROOT/name
            if src.is_dir():shutil.copytree(src,staging/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','appsteward.json'))
            else:shutil.copy2(src,staging/name)
        (staging/'.mediakiosk-install.json').write_text(json.dumps({'version':VERSION,'prefix':str(prefix)})+'\n')
        if backup.exists():raise ValueError('Existuje záloha nedokončené aktualizace: '+str(backup))
        if target.exists():target.rename(backup)
        try:staging.rename(target)
        except OSError:
            if backup.exists():backup.rename(target)
            raise
        launcher.parent.mkdir(parents=True,exist_ok=True)
        launcher.write_text('#!/usr/bin/python3\n# MediaKiosk managed launcher\nimport os,sys\nos.execv("/usr/bin/python3", ["/usr/bin/python3", '+repr(str(target/'deploy/session.py'))+', *sys.argv[1:]])\n')
        launcher.chmod(0o755)
        if backup.exists():shutil.rmtree(backup)
    finally:
        if staging.exists():shutil.rmtree(staging)
    print('Nainstalováno:',launcher)


def enable(prefix):
    launcher = prefix/'bin/mediakiosk'
    if not launcher.is_file():raise ValueError('Nejdříve nainstaluj aplikaci do zvoleného prefixu.')
    path = autostart_path(); path.parent.mkdir(parents=True,exist_ok=True)
    text = '[Desktop Entry]\nType=Application\nName=MediaKiosk\nComment=MediaKiosk managed autostart\nExec='+desktop_quote(str(launcher))+'\nTerminal=false\n'
    if path.exists() and 'MediaKiosk managed autostart' not in path.read_text():raise ValueError('Autostart soubor nepatří této instalaci.')
    path.write_text(text)
    print('Autostart zapnut pro příští grafické přihlášení:',path)


def disable(prefix):
    path = autostart_path()
    if path.exists():
        content=path.read_text()
        expected='Exec='+desktop_quote(str(prefix/'bin/mediakiosk'))
        if 'MediaKiosk managed autostart' not in content or expected not in content.splitlines():
            raise ValueError('Autostart patří jiné instalaci; nebude odstraněn.')
        path.unlink()


def uninstall(prefix):
    target = prefix/'lib/mediakiosk'; launcher = prefix/'bin/mediakiosk'
    if not (target/'.mediakiosk-install.json').is_file():raise ValueError('Chybí instalační manifest.')
    for override in Path('/etc/systemd/system').glob('*.service.d/90-mediakiosk.conf'):
        if str(prefix/'lib/mediakiosk') in override.read_text() or 'MediaKiosk managed moOde browser replacement' in override.read_text():
            raise ValueError('Nejdříve vrať moOde browser odstraněním vlastního drop-inu podle OPERATIONS.md: '+str(override))
    # Ask the running supervisor to finish, wait for cleanup before removing its sources.
    import subprocess
    subprocess.run(['/usr/bin/python3',str(target/'deploy/session.py'),'--stop'],check=True)
    import time
    from session import control
    for _ in range(40):
        if control('status')=='Neběží.':break
        time.sleep(.2)
    else:raise ValueError('Běžící relaci se nepodařilo ukončit; soubory zůstávají.')
    disable(prefix)
    if launcher.exists():
        if 'MediaKiosk managed launcher' not in launcher.read_text():raise ValueError('Launcher změnil vlastníka; nebude smazán.')
        launcher.unlink()
    shutil.rmtree(target)
    print('Odinstalováno. Konfigurace, přihlášení a logy zůstaly zachovány.')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action',choices=['install','uninstall','enable-autostart','disable-autostart'])
    parser.add_argument('--prefix',type=Path,default=Path.home()/'.local')
    args = parser.parse_args(); prefix=args.prefix.expanduser().resolve()
    if os.getuid()==0:parser.error('Spusť jako běžný uživatel; instalace je uživatelská.')
    try:{'install':install,'uninstall':uninstall,'enable-autostart':enable,'disable-autostart':disable}[args.action](prefix)
    except (OSError,ValueError) as exc:parser.exit(2,str(exc)+'\n')

if __name__=='__main__':main()
