#!/usr/bin/python3
"""Grant only system restart/poweroff to the installing kiosk user via polkit."""
import argparse
import json
import os
from pathlib import Path
import pwd
import subprocess
import tempfile


def rule(username):
    return '''// MediaKiosk managed power controls
polkit.addRule(function(action, subject) {
    var allowed = ["org.freedesktop.login1.power-off", "org.freedesktop.login1.reboot",
                   "org.freedesktop.login1.power-off-multiple-sessions", "org.freedesktop.login1.reboot-multiple-sessions"];
    if (subject.user === '''+json.dumps(username)+''' && allowed.indexOf(action.id) >= 0)
        return polkit.Result.YES;
});
'''


def check_authorization():
    for method in ('CanReboot','CanPowerOff'):
        command=['busctl','--system','call','org.freedesktop.login1','/org/freedesktop/login1','org.freedesktop.login1',method]
        result=subprocess.run(command,capture_output=True,text=True,timeout=10,check=True)
        if result.stdout.strip() != 's "yes"':
            raise ValueError(method+' nepovoleno pro tento účet: '+result.stdout.strip()+' '+result.stderr.strip())
    print('Ověřeno přes login1: restart i vypnutí povoleny (žádná akce nebyla provedena).')


def installed_rule(target):
    # rules.d is commonly root/polkitd-only. Query with sudo rather than
    # weakening its permissions or treating access denied as a missing rule.
    result=subprocess.run(['sudo','/usr/bin/python3','-c',
                           'import pathlib,sys; print("present" if pathlib.Path(sys.argv[1]).is_file() else "absent")',
                           target],capture_output=True,text=True,check=True)
    answer=result.stdout.strip()
    if answer not in ('present','absent'):raise ValueError('Neplatný výsledek kontroly polkit pravidla: '+answer)
    return answer=='present'


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--remove',action='store_true'); parser.add_argument('--check',action='store_true'); parser.add_argument('--refresh',action='store_true'); args=parser.parse_args()
    if os.getuid()==0:parser.error('Spusť jako běžný kiosk uživatel, bez sudo.')
    username=pwd.getpwuid(os.getuid()).pw_name
    target=f'/etc/polkit-1/rules.d/60-mediakiosk-power-{os.getuid()}.rules'
    if args.check:
        check_authorization(); return
    if args.refresh and not installed_rule(target):return
    if args.remove:
        subprocess.run(['sudo','rm','-f','--',target],check=True); return
    if not Path('/usr/share/polkit-1/actions/org.freedesktop.login1.policy').is_file():
        parser.error('Chybí polkit/logind podpora; nainstaluj polkitd a systemd-logind podle distribuce.')
    with tempfile.TemporaryDirectory() as d:
        source=Path(d)/'power.rules'; source.write_text(rule(username))
        subprocess.run(['sudo','mkdir','-p','/etc/polkit-1/rules.d'],check=True)
        subprocess.run(['sudo','install','-o','root','-g','root','-m','0644',str(source),target],check=True)
    # Polkit reloads rule files asynchronously. Retry capability queries only,
    # never the destructive power methods.
    import time
    for attempt in range(10):
        try:check_authorization(); break
        except (ValueError,subprocess.SubprocessError):
            if attempt==9:raise
            time.sleep(0.2)
    print('Restart/vypnutí povoleno pro účet '+username+'. Změna platí i pro ostatní procesy tohoto účtu.')


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.SubprocessError) as exc:raise SystemExit('Oprávnění napájení: '+str(exc))
