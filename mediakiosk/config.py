"""Configuration, independent of Qt; no changes to moOde configuration."""
from __future__ import annotations
import json, os, re, tempfile, uuid
from pathlib import Path
from urllib.parse import urlsplit
from copy import deepcopy

ROOT = Path(__file__).resolve().parent.parent
CATALOG = ROOT / 'config' / 'application_catalog.json'
DEFAULTS = ROOT / 'config' / 'defaults.json'

def config_path():
    return Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home()/'.config'))) / 'mediakiosk' / 'config.json'

def read_json(path):
    with Path(path).open(encoding='utf-8') as f:
        return json.load(f)

def catalog():
    return read_json(CATALOG)

def new_app(template=None):
    app = dict(template or {'name':'Nová aplikace','url':'about:blank','icon':'🌐','type':'web','enabled':True,'keepAlive':True,'allowExternalDisplay':True})
    app['id'] = uuid.uuid4().hex
    return app

def valid_url(url):
    if url == 'about:blank':
        return True
    if not isinstance(url,str) or any(c.isspace() for c in url):
        return False
    try:
        p = urlsplit(url)
        return p.scheme in ('http','https') and bool(p.hostname) and p.port != 0
    except ValueError:
        return False

def validate(cfg):
    if not isinstance(cfg,dict) or cfg.get('version') != 1:
        raise ValueError('Nepodporovaný formát konfigurace.')
    ids = set()
    for a in cfg['applications']:
        if not re.fullmatch(r'[a-zA-Z0-9_-]+',a['id']) or a['id'] in ids:
            raise ValueError('ID aplikací musí být jedinečná.')
        ids.add(a['id'])
        if not a['name'].strip() or a.get('type') not in ('web','external'):
            raise ValueError('Neplatný název nebo typ aplikace.')
        if a['type']=='web' and not valid_url(a['url']):
            raise ValueError('Neplatná webová URL.')
        if a['type']=='external':
            executable=a.get('executable')
            arguments=a.get('arguments')
            if not isinstance(executable,str) or not executable.strip() or executable.startswith('-') or '\x00' in executable:
                raise ValueError('Zadej executable aplikace.')
            if not isinstance(arguments,list) or any(not isinstance(v,str) or '\x00' in v for v in arguments):
                raise ValueError('Argumenty musí být JSON pole řetězců.')
        for k in ('enabled','keepAlive','allowExternalDisplay'):
            if not isinstance(a.get(k),bool):
                raise ValueError(f'Neplatná hodnota {k}.')
    a = cfg['audio']
    if not isinstance(a['card'],str) or not isinstance(a['control'],str) or not a['control'].strip() or a['control'].startswith('-'):
        raise ValueError('Zadej platný ALSA mixer.')
    if a['card'].startswith('-'):
        raise ValueError('Neplatná ALSA karta.')
    if type(a['maxVolume']) is not int or not 1 <= a['maxVolume'] <= 100:
        raise ValueError('Limit hlasitosti musí být 1–100 %.')
    return cfg

def load(path=None):
    path = Path(path or config_path())
    return validate(read_json(path if path.exists() else DEFAULTS))

def save(cfg,path=None):
    validate(cfg)
    path = Path(path or config_path())
    path.parent.mkdir(parents=True,exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix='.config-',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:
            json.dump(cfg,f,ensure_ascii=False,indent=2)
            f.write('\n')
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)
