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


def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument('--remove',action='store_true'); args=parser.parse_args()
    if os.getuid()==0:parser.error('Spusť jako běžný kiosk uživatel, bez sudo.')
    username=pwd.getpwuid(os.getuid()).pw_name
    target=f'/etc/polkit-1/rules.d/60-mediakiosk-power-{os.getuid()}.rules'
    if args.remove:
        subprocess.run(['sudo','rm','-f','--',target],check=True); return
    if not Path('/usr/share/polkit-1/actions/org.freedesktop.login1.policy').is_file():
        parser.error('Chybí polkit/logind podpora; nainstaluj polkitd a systemd-logind podle distribuce.')
    with tempfile.TemporaryDirectory() as d:
        source=Path(d)/'power.rules'; source.write_text(rule(username))
        subprocess.run(['sudo','install','-d','-m','0755','/etc/polkit-1/rules.d'],check=True)
        subprocess.run(['sudo','install','-o','root','-g','root','-m','0644',str(source),target],check=True)
    print('Restart/vypnutí povoleno pro účet '+username+'. Změna platí i pro ostatní procesy tohoto účtu.')


if __name__=='__main__':main()
