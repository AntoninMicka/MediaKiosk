#!/usr/bin/env python3
"""Delegate application management to the standalone AppSteward installation."""
import os
from pathlib import Path
import shutil
import sys

ROOT=Path(__file__).resolve().parents[1]


def command():
    explicit=os.environ.get('APPSTEWARD_BIN')
    if explicit:
        candidate=Path(explicit).expanduser().absolute()
    else:
        installed=shutil.which('appsteward')
        candidates=([Path(installed)] if installed else [])+[Path.home()/'.local/bin/appsteward',ROOT.parent/'AppSteward/appsteward.py']
        candidate=next((path for path in candidates if path.is_file()),candidates[-1])
    if not candidate.is_file() or candidate.resolve()==Path(__file__).resolve():
        raise ValueError('Nainstaluj AppSteward nebo nastav APPSTEWARD_BIN.')
    if candidate.suffix=='.py':return [sys.executable,str(candidate)]
    if not os.access(candidate,os.X_OK):raise ValueError('AppSteward není spustitelný.')
    return [str(candidate)]


def main(argv=None):
    try:
        args=sys.argv[1:] if argv is None else list(argv)
        args=command()+args
        os.execv(args[0],args)
    except (OSError,ValueError) as error:
        print('AppSteward:',error,file=sys.stderr);return 2


if __name__=='__main__':raise SystemExit(main())
