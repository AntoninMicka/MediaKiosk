#!/usr/bin/python3
"""Explicit optional TV HAT / Tvheadend permissions; no tuning or display/audio writes."""
import argparse
import grp
import os
from pathlib import Path
import pwd
import re
import shutil
import subprocess
import tempfile


def hat_config(source):
    section = 'all'
    for line in source.splitlines():
        line = line.split('#', 1)[0].strip()
        if line.startswith('['): section = line.strip('[]').lower()
        if section in ('all', 'pi5') and re.fullmatch(r'dtoverlay\s*=\s*rpi-tv(?:,.*)?', line):
            return source
    return source.rstrip('\n')+'\n\n[all]\n# MediaKiosk optional Raspberry Pi TV HAT\ndtoverlay=rpi-tv\n'


def enable_hat(path=Path('/boot/firmware/config.txt')):
    source = path.read_text()
    replacement = hat_config(source)
    if replacement == source:
        print('TV HAT: dtoverlay=rpi-tv již nastaven.'); return False
    backup = path.with_name(path.name+'.mediakiosk-tv-hat.bak')
    if not backup.exists(): shutil.copy2(path, backup)
    fd, temporary = tempfile.mkstemp(prefix='.mediakiosk-tv-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w') as stream: stream.write(replacement)
        shutil.copymode(path, temporary)
        os.replace(temporary, path)
    finally: Path(temporary).unlink(missing_ok=True)
    print('TV HAT: overlay doplněn, záloha:', backup, 'Je nutný restart zařízení.')
    return True


def service_user():
    user = subprocess.run(['systemctl','show','tvheadend.service','--property=User','--value'],
                          capture_output=True,text=True,check=True).stdout.strip()
    if user and user != 'root': return pwd.getpwnam(user).pw_name
    # Some packages start as root and Tvheadend drops privileges itself.
    pid = subprocess.run(['systemctl','show','tvheadend.service','--property=MainPID','--value'],
                         capture_output=True,text=True,check=True).stdout.strip()
    if pid.isdigit() and int(pid):
        uid_line = next(line for line in Path('/proc',pid,'status').read_text().splitlines() if line.startswith('Uid:'))
        uid = int(uid_line.split()[2])
        if uid: return pwd.getpwuid(uid).pw_name
    raise ValueError('Nelze určit neprivilegovaný účet Tvheadendu. Spusť službu a zopakuj krok; oprávnění nebyla změněna.')


def permissions():
    user = service_user()
    video = grp.getgrnam('video')
    record = pwd.getpwnam(user)
    if video.gr_gid not in os.getgrouplist(user, record.pw_gid):
        subprocess.run(['usermod','-aG','video',user],check=True)
        print('Tvheadend: účet přidán do video. Pro nové skupiny restartuj službu Tvheadend.')
    else: print('Tvheadend: účet již má skupinu video.')
    print('DVB zařízení:', 'přítomno' if Path('/dev/dvb/adapter0/frontend0').exists() else 'nenalezeno; ověř TV HAT a restart')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tv-hat',action='store_true')
    parser.add_argument('--permissions',action='store_true')
    args = parser.parse_args(argv)
    if not (args.tv_hat or args.permissions): parser.error('Vyber --tv-hat nebo --permissions.')
    if os.getuid() != 0:
        command = ['sudo','/usr/bin/python3',str(Path(__file__).resolve())]
        if args.tv_hat: command.append('--tv-hat')
        if args.permissions: command.append('--permissions')
        subprocess.run(command,check=True); return
    if args.tv_hat:
        model = Path('/proc/device-tree/model').read_bytes().decode(errors='replace')
        if 'Raspberry Pi 5' not in model: raise ValueError('TV HAT profil je určen pro Raspberry Pi 5.')
        enable_hat()
    if args.permissions: permissions()


if __name__ == '__main__':
    try: main()
    except (OSError,ValueError,KeyError,StopIteration,subprocess.SubprocessError):
        raise SystemExit('Příprava TV selhala. Ověř OS, TV HAT a účet běžící služby Tvheadend. Již provedené kroky zůstávají zachovány.')
