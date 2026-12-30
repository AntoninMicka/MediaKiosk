#!/usr/bin/python3
"""Prepare DSI backlight and the dedicated Pi 5 power button, without logind edits."""
import argparse
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import tempfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from mediakiosk.config import load,save

GROUP='mediakiosk-display'
RULE='/etc/udev/rules.d/72-mediakiosk-display-power.rules'


def rules(name):
    if name in ('.','..') or not re.fullmatch(r'[a-zA-Z0-9_.:@-]+',name):raise ValueError(f'Neplatný název podsvitu: {name!r}. Pošli výstup ls -1 /sys/class/backlight/.')
    return ('# MediaKiosk managed DSI backlight and dedicated Pi power key\n'
            f'SUBSYSTEM=="backlight", KERNEL=="{name}", RUN+="/bin/chgrp {GROUP} /sys%p/bl_power", RUN+="/bin/chmod 0664 /sys%p/bl_power"\n'
            f'SUBSYSTEM=="input", KERNEL=="event*", ATTRS{{name}}=="pwr_button", GROUP="{GROUP}", MODE="0660"\n')


def discover_backlight(selected='', root='/sys/class/backlight'):
    candidates=sorted(p for p in Path(root).iterdir() if (p/'bl_power').is_file())
    if selected:
        candidates=[p for p in candidates if p.name==selected]
    if len(candidates)!=1:
        raise ValueError('Je nutný právě jeden podsvit; použij --backlight NÁZEV podle /sys/class/backlight/.')
    return candidates[0]


def power_buttons(root='/sys/class/input'):
    found=[]
    for path in Path(root).glob('event*'):
        try:
            if (path/'device/name').read_text().strip()=='pwr_button':found.append(path.name)
        except OSError:pass
    return sorted(found)


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--backlight',default='',help='Název zařízení z /sys/class/backlight; bez čísel vstupů')
    args=parser.parse_args(argv)
    if os.getuid()==0:raise ValueError('Spusť jako kiosk uživatel, bez sudo; skript si vyžádá potřebná oprávnění.')
    cfg=load(args.config)
    display=cfg.get('display',{})
    if not display.get('local','').startswith('DSI'):
        raise ValueError('Nejprve vyber DSI jako ovládací displej v nastavení Displeje.')
    panel=discover_backlight(args.backlight)
    content=rules(panel.name)
    buttons=power_buttons()
    if len(buttons)>1:raise ValueError('Více pwr_button zařízení; PWR nebylo aktivováno.')
    username=pwd.getpwuid(os.getuid()).pw_name
    subprocess.run(['sudo','groupadd','-f',GROUP],check=True)
    subprocess.run(['sudo','usermod','-aG',GROUP,username],check=True)
    with tempfile.TemporaryDirectory() as d:
        source=Path(d)/'display.rules';source.write_text(content)
        subprocess.run(['sudo','install','-o','root','-g','root','-m','0644',str(source),RULE],check=True)
    subprocess.run(['sudo','udevadm','control','--reload-rules'],check=True)
    # Apply the same two sysfs permissions now; do not flash or blank the panel.
    subprocess.run(['sudo','chgrp',GROUP,str(panel/'bl_power')],check=True)
    subprocess.run(['sudo','chmod','0664',str(panel/'bl_power')],check=True)
    for name in buttons:
        subprocess.run(['sudo','udevadm','trigger','--subsystem-match=input','--sysname-match='+name],check=True)
    subprocess.run(['sudo','udevadm','settle','--timeout=10'],check=True)
    previous=display.get('power',{})
    display['power']={**previous,'backlight':str(panel/'bl_power'),
                      'idleSeconds':previous.get('idleSeconds',300),'powerButton':bool(buttons)}
    save(cfg,args.config)
    print('DSI podsvit připraven:',panel.name,'; automatické uspání:',display['power']['idleSeconds'],'s')
    print('Fyzické PWR:', 'připraveno pro krátký stisk' if buttons else 'nenalezeno, neaktivováno')
    print('Nová skupina vyžaduje novou grafickou relaci nebo restart Pi. Nic nebylo restartováno ani zhasnuto.')


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.SubprocessError) as error:raise SystemExit(str(error))
