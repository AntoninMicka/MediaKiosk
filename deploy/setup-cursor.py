#!/usr/bin/python3
"""Enable the X cursor only in the managed MediaKiosk moOde xinit override."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess

DROPIN=Path('/etc/systemd/system/localdisplay.service.d/90-mediakiosk.conf')
STATE=Path('/var/lib/mediakiosk/cursor.json')
MARKER='MediaKiosk managed moOde browser replacement'


def cursor_enabled(text):
    if MARKER not in text:raise ValueError('Drop-in nepatří MediaKiosk; nebude změněn.')
    lines=text.splitlines(keepends=True)
    indices=[i for i,line in enumerate(lines) if line.startswith('ExecStart=') and line.split('=',1)[1].strip()]
    if len(indices)!=1:raise ValueError('Nejednoznačný ExecStart xinit.')
    index=indices[0]; argv=shlex.split(lines[index].split('=',1)[1])
    if not argv or argv[0]!='/usr/bin/xinit' or '--' not in argv:raise ValueError('Neznámé spouštění X; nebude změněno.')
    split=argv.index('--')
    if '-nocursor' not in argv[split+1:]:return text
    argv=argv[:split+1]+[arg for arg in argv[split+1:] if arg!='-nocursor']
    lines[index]='ExecStart='+shlex.join(argv)+'\n'
    return ''.join(lines)


def configure(action):
    if action=='restore':
        previous=json.loads(STATE.read_text())
        if hashlib.sha256(DROPIN.read_bytes()).hexdigest()!=previous['installed']:
            raise ValueError('Drop-in byl od té doby změněn; porovnej zálohu '+str(STATE))
        DROPIN.write_text(previous['original']); STATE.unlink()
    else:
        text=DROPIN.read_text(); updated=cursor_enabled(text)
        if updated==text:
            print('X kurzor není globálně vypnutý.'); return
        if STATE.exists():
            previous=json.loads(STATE.read_text())
            if hashlib.sha256(DROPIN.read_bytes()).hexdigest()!=previous['installed']:
                raise ValueError('Drop-in byl změněn mimo instalátor; záloha '+str(STATE))
        else:previous={'original':text}
        STATE.parent.mkdir(parents=True,exist_ok=True)
        previous['installed']=hashlib.sha256(updated.encode()).hexdigest()
        STATE.write_text(json.dumps(previous)); STATE.chmod(0o600)
        DROPIN.write_text(updated)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    print('Nastavení kurzoru uloženo; projeví se po restartu X/zařízení. Aktuální relace nebyla ukončena.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['enable','restore'],default='enable',nargs='?')
    args=parser.parse_args()
    if os.getuid()!=0:
        subprocess.run(['sudo','/usr/bin/python3',str(Path(__file__).resolve()),args.action],check=True); return
    configure(args.action)


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.SubprocessError) as exc:raise SystemExit('Kurzor: '+str(exc))
