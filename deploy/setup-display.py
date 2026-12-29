#!/usr/bin/python3
"""Explicit per-instance display profile setup; no sudo or system service changes."""
import argparse
import logging
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from mediakiosk.config import load,save,config_path
from mediakiosk.displays import configure_x11_layout,TOUCH_DISPLAY_2_LAYOUT


def enable_profile(path=None):
    cfg=load(path)
    display={**cfg['display'],'layout':TOUCH_DISPLAY_2_LAYOUT,'local':'DSI-1-2','external':'HDMI-1'}
    if cfg['display'] != display:
        cfg['display']=display
        save(cfg,path)
    return cfg


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path)
    parser.add_argument('--save-only',action='store_true',help='Pouze uložit profil pro příští start')
    args=parser.parse_args(argv)
    if os.getuid()==0:
        raise ValueError('Spusť pod kiosk účtem přes jeho instanci AppStewardu, nikoli root.')
    cfg=enable_profile(args.config)
    print('Profil DSI + HDMI uložen:',args.config or config_path())
    if args.save_only:return 0
    # SSH has no DISPLAY by default; this explicit moOde setup action targets :0.
    env=dict(os.environ);env.setdefault('DISPLAY',':0')
    logging.basicConfig(level=logging.INFO,format='%(levelname)s %(name)s: %(message)s')
    if not configure_x11_layout(cfg['display'],environ=env):
        print('Profil zůstává uložený pro další start; aktuální rozložení nebylo ověřeno.',file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':
    try:raise SystemExit(main())
    except (OSError,ValueError) as error:raise SystemExit(str(error))
