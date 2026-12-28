#!/usr/bin/python3
"""Native AppSteward activation: copy legacy data once and own the stable launchers.

System services, xinit profiles, packages and /var/lib/mediakiosk backups stay intact.
"""
import argparse
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/'deploy'))

MARKER='MediaKiosk AppSteward launcher'
DESKTOP_MARKER='X-AppSteward-Managed=mediakiosk'


def instance():
    value=os.environ.get('APP_INSTANCE','')
    if not value or not Path(value).is_absolute():raise ValueError('Vyber instanci přes AppSteward.')
    return Path(value)


def atomic(path,data,mode=0o600):
    path.parent.mkdir(parents=True,exist_ok=True)
    if path.is_symlink():raise ValueError('Spravovaný soubor nesmí být symlink: '+str(path))
    fd,pending=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:stream.write(data if isinstance(data,bytes) else data.encode())
        os.chmod(pending,mode);os.replace(pending,path)
    finally:Path(pending).unlink(missing_ok=True)


def settings():
    path=instance()/'config/mediakiosk-management.json'
    value=json.loads(path.read_text()) if path.is_file() else {}
    allowed={'legacyConfigHome','legacyDataHome','legacyStateHome','legacySource','launcher','wrapper'}
    if not isinstance(value,dict) or set(value)-allowed:raise ValueError('Neplatná konfigurace převzetí MediaKiosku.')
    defaults={'legacyConfigHome':Path.home()/'.config','legacyDataHome':Path.home()/'.local/share',
              'legacyStateHome':Path.home()/'.local/state','legacySource':Path.home()/'.local/lib/mediakiosk',
              'launcher':Path.home()/'.local/bin/mediakiosk'}
    result={key:Path(value.get(key,str(default))) for key,default in defaults.items()}
    for key,path in result.items():
        if not path.is_absolute() or any(c in str(path) for c in ('\0','\r','\n')):raise ValueError('Vyber absolutní cestu: '+key)
    wrapper=value.get('wrapper') or shutil.which('appsteward') or str(Path.home()/'.local/bin/appsteward')
    result['wrapper']=Path(wrapper)
    if not result['wrapper'].is_absolute():raise ValueError('Wrapper musí mít absolutní cestu.')
    return result


def legacy_busy(config):
    # Inspect both possible legacy locations; do not rely on an SSH session's XDG environment.
    candidates={Path('/run/user')/str(os.getuid())/'mediakiosk-session/session.lock',
                config['legacyStateHome']/'mediakiosk/mediakiosk-session/session.lock'}
    for path in candidates:
        try:
            with path.open('r') as lock:
                try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:return True
        except FileNotFoundError:pass
    main=config['legacySource']/'main.py'
    for path in Path('/proc').glob('[0-9]*'):
        try:
            if path.stat().st_uid!=os.getuid() or int(path.name)==os.getpid():continue
            args=(path/'cmdline').read_bytes().split(b'\0')
            if len(args)<2:continue
            source=Path(os.fsdecode(args[1]))
            if source==main or (source==Path('main.py') and (path/'cwd').resolve()==main.parent):return True
        except (OSError,ValueError):pass
    return False


def sources(config):
    return {'config':config['legacyConfigHome']/'mediakiosk',
            'data':config['legacyDataHome']/'mediakiosk','state':config['legacyStateHome']/'mediakiosk'}


def import_data(config):
    root=instance();receipt=root/'state/legacy-import.json'
    if receipt.is_file():return
    source=sources(config);pending={};published=[]
    with tempfile.TemporaryDirectory(prefix='.legacy-import-',dir=root/'state') as temporary:
        for name,path in source.items():
            if not path.is_dir():continue
            if path.is_symlink() or path.stat().st_uid!=os.getuid():raise ValueError('Původní data musí patřit uživateli: '+str(path))
            target=root/name/'mediakiosk'
            if target.resolve()==path.resolve():raise ValueError('Nová instance musí mít oddělená data.')
            if target.exists() and any(target.iterdir()):raise ValueError('Cílová data již existují; nebudou přepsána: '+str(target))
            def ignore(directory,names):
                skipped=[]
                for item in names:
                    candidate=Path(directory)/item
                    if item.startswith(('Singleton','stop-')) or item in ('session.lock','mediakiosk-session'):
                        skipped.append(item)
                    elif candidate.is_symlink():raise ValueError('Nepodporovaný symlink v původních datech: '+str(candidate))
                    elif not candidate.is_dir() and not candidate.is_file():skipped.append(item)
                return skipped
            staging=Path(temporary)/name
            shutil.copytree(path,staging,ignore=ignore);staging.chmod(0o700)
            if name=='config' and (staging/'config.json').is_file():
                from mediakiosk.config import validate
                validate(json.loads((staging/'config.json').read_text()))
            pending[target]=staging
        try:
            for target,staging in pending.items():
                target.parent.mkdir(parents=True,exist_ok=True)
                if target.exists():target.rmdir()
                staging.rename(target);published.append(target)
            atomic(receipt,json.dumps({'copied_at':time.time(),'sources':{key:str(value) for key,value in source.items()},
                                       'copied':[str(path) for path in published]},indent=2)+'\n')
        except BaseException:
            for target in published:shutil.rmtree(target)
            raise


def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()


def original(path):
    if path.is_symlink():raise ValueError('Spravovaná cesta nesmí být symlink: '+str(path))
    if not path.exists():return None
    if path.stat().st_uid!=os.getuid():raise ValueError('Spouštěč musí patřit instalujícímu uživateli.')
    return {'content':base64.b64encode(path.read_bytes()).decode(),'mode':path.stat().st_mode&0o777}


def owned(path):
    if not path.is_file() or path.is_symlink():return False
    text=path.read_text()
    return any(marker in text for marker in (MARKER,DESKTOP_MARKER,'MediaKiosk managed launcher','MediaKiosk managed autostart'))


def entry_points(config):
    import shlex
    from manage import desktop_quote
    root=instance();wrapper=config['wrapper'];launcher=config['launcher']
    if not wrapper.is_file() or not os.access(wrapper,os.X_OK):raise ValueError('Nainstaluj aktuální AppSteward.')
    text='#!/bin/sh\n# '+MARKER+'\nexec '+shlex.join([str(wrapper),'--instance',str(root),'run','--'])+' "$@"\n'
    desktop='[Desktop Entry]\nType=Application\nName=MediaKiosk\n'+DESKTOP_MARKER+'\nExec='+desktop_quote(str(launcher))+'\nTerminal=false\nCategories=AudioVideo;\n'
    files={launcher:(text,0o755),Path.home()/'.local/share/applications/mediakiosk.desktop':(desktop,0o600)}
    autostart=config['legacyConfigHome']/'autostart/mediakiosk.desktop'
    if autostart.exists():files[autostart]=(desktop,0o600)
    return files


def activate():
    if os.getuid()==0:raise ValueError('Převod spusť pod uživatelem grafické relace.')
    config=settings()
    if legacy_busy(config):raise ValueError('Nejdříve ukonči původní kiosk; běžící browser profil se nekopíruje.')
    root=instance();path=root/'state/native-activation.json'
    previous=json.loads(path.read_text()) if path.is_file() else None
    files=entry_points(config)
    for target in files:
        if target.exists() and not owned(target):raise ValueError('Cizí spouštěč nebude přepsán: '+str(target))
    before={str(target):original(target) for target in files}
    baseline=previous['original'] if previous else dict(before)
    for name,value in before.items():baseline.setdefault(name,value)
    import_data(config)
    changed=[]
    try:
        for target,(text,mode) in files.items():atomic(target,text,mode);changed.append(target)
        atomic(path,json.dumps({'release':str(Path(__file__).resolve().parents[1]),'original':baseline,
                               'files':{str(target):digest(target) for target in files}},indent=2)+'\n')
    except BaseException:
        for target in reversed(changed):
            saved=before[str(target)]
            if saved is None:target.unlink(missing_ok=True)
            else:atomic(target,base64.b64decode(saved['content']),saved['mode'])
        raise


def deactivate():
    path=instance()/'state/native-activation.json'
    if not path.is_file():return
    state=json.loads(path.read_text())
    for name,checksum in state['files'].items():
        target=Path(name)
        if not target.is_file() or target.is_symlink() or digest(target)!=checksum:
            raise ValueError('Spravovaný spouštěč se změnil; nebude přepsán: '+name)
    for name,saved in state['original'].items():
        target=Path(name)
        if saved is None:target.unlink(missing_ok=True)
        else:atomic(target,base64.b64decode(saved['content']),saved['mode'])
    path.unlink()


def plan():
    config=settings()
    print(json.dumps({'instance':str(instance()),'legacy_running':legacy_busy(config),
                      'sources':{key:{'path':str(path),'exists':path.exists()} for key,path in sources(config).items()},
                      'entry_points':[str(path) for path in entry_points(config)],
                      'system_services_changed':False},ensure_ascii=False,indent=2))


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('action',choices=('plan','activate','deactivate'))
    args=parser.parse_args(argv)
    try:
        {'plan':plan,'activate':activate,'deactivate':deactivate}[args.action]()
    except (OSError,ValueError,KeyError) as error:
        print(str(error),file=__import__('sys').stderr);return 2
    return 0


if __name__=='__main__':raise SystemExit(main())
