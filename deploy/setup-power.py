#!/usr/bin/python3
"""Install two exact sudoers commands for kiosk power controls, without logind."""
import argparse
import os
from pathlib import Path
import pwd
import subprocess
import tempfile


def sudoers_rule(uid):
    if type(uid) is not int or uid <= 0:raise ValueError('Neplatné UID kiosk účtu.')
    return ('# MediaKiosk managed power controls\n'
            f'#{uid} ALL=(root) NOPASSWD: /usr/bin/systemctl --no-ask-password reboot, /usr/bin/systemctl --no-ask-password poweroff\n')


def check_authorization():
    for action in ('reboot','poweroff'):
        command=['sudo','-n','-l','--','/usr/bin/systemctl','--no-ask-password',action]
        result=subprocess.run(command,capture_output=True,text=True,timeout=10)
        if result.returncode:
            raise ValueError('Oprávnění '+action+': '+(result.stderr.strip() or result.stdout.strip() or 'sudo kontrola selhala'))
    print('Ověřeno přes sudo: restart i vypnutí povoleny (žádná akce nebyla provedena).')


def installed_rule(target):
    result=subprocess.run(['sudo','/usr/bin/python3','-c',
                           'import pathlib,sys; print("present" if pathlib.Path(sys.argv[1]).is_file() else "absent")',
                           target],capture_output=True,text=True,check=True)
    answer=result.stdout.strip()
    if answer not in ('present','absent'):raise ValueError('Neplatný výsledek kontroly pravidla: '+answer)
    return answer=='present'


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--remove',action='store_true'); parser.add_argument('--check',action='store_true'); parser.add_argument('--refresh',action='store_true')
    args=parser.parse_args()
    uid=os.getuid()
    if uid==0:parser.error('Spusť jako běžný kiosk uživatel, bez sudo.')
    username=pwd.getpwuid(uid).pw_name
    target=f'/etc/sudoers.d/mediakiosk-power-{uid}'
    legacy=f'/etc/polkit-1/rules.d/60-mediakiosk-power-{uid}.rules'
    if args.check:check_authorization(); return
    if args.remove:
        subprocess.run(['sudo','rm','-f','--',target,legacy],check=True); return
    if args.refresh and not (installed_rule(target) or installed_rule(legacy)):return
    if not Path('/usr/bin/systemctl').is_file():parser.error('Chybí /usr/bin/systemctl.')
    with tempfile.TemporaryDirectory() as d:
        source=Path(d)/'power.sudoers'; source.write_text(sudoers_rule(uid))
        # Validate before installation. Never grant a shell, arbitrary arguments,
        # --force, or execution of user-writable scripts as root.
        subprocess.run(['sudo','visudo','-cf',str(source)],check=True)
        subprocess.run(['sudo','mkdir','-p','/etc/sudoers.d'],check=True)
        subprocess.run(['sudo','install','-o','root','-g','root','-m','0440',str(source),target],check=True)
    check_authorization()
    subprocess.run(['sudo','rm','-f','--',legacy],check=True)
    print('Restart/vypnutí povoleno pro účet '+username+'. Změna platí i pro ostatní procesy tohoto účtu.')


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.SubprocessError) as exc:
        detail=getattr(exc,'stderr','') or ''
        raise SystemExit('Oprávnění napájení: '+str(exc)+ ('\n'+detail.strip() if detail else ''))
