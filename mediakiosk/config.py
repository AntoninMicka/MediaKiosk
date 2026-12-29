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
    live_tv = cfg.get('liveTV', {})
    if not isinstance(live_tv, dict) or type(live_tv.get('enabled', False)) is not bool:
        raise ValueError('Neplatné nastavení živé TV.')
    from .tvh_config import settings as tvh_settings
    tvh = live_tv.get('tvheadend', {})
    if not isinstance(tvh, dict): raise ValueError('Neplatné nastavení Tvheadendu.')
    tvh_settings(tvh)
    from .remote_profile import validate_profile
    validate_profile(cfg.get('remoteInput', {}))
    ids = set()
    for a in cfg['applications']:
        if not re.fullmatch(r'[a-zA-Z0-9_-]+',a['id']) or a['id'] in ids:
            raise ValueError('ID aplikací musí být jedinečná.')
        ids.add(a['id'])
        if not a['name'].strip() or a.get('type') not in ('web','external','embedded'):
            raise ValueError('Neplatný název nebo typ aplikace.')
        if a.get('integration') not in (None,'smart-home') or (a.get('integration') and a['type'] not in ('external','embedded')):
            raise ValueError('Neplatná integrace aplikace.')
        if a['type']=='web' and not valid_url(a['url']):
            raise ValueError('Neplatná webová URL.')
        if a['type']=='embedded':
            if a.get('integration')!='smart-home':raise ValueError('Neplatný vestavěný dashboard.')
            for key in ('libraryPath','instanceDirectory'):
                value=a.get(key,'')
                if not isinstance(value,str) or '\x00' in value or (value and not Path(value).is_absolute()):
                    raise ValueError('Vyber absolutní cestu: '+key)
            if not a.get('libraryPath') or (not a.get('instanceDirectory') and not a['libraryPath'].endswith('.json')):
                raise ValueError('Vyber knihovnu a adresář instance Smart Home.')
            if type(a.get('offline',False)) is not bool:raise ValueError('Neplatný offline režim dashboardu.')
        if a['type']=='external':
            executable=a.get('executable')
            arguments=a.get('arguments')
            if not isinstance(executable,str) or not executable.strip() or executable.startswith('-') or '\x00' in executable:
                raise ValueError('Zadej executable aplikace.')
            if not isinstance(arguments,list) or any(not isinstance(v,str) or '\x00' in v for v in arguments):
                raise ValueError('Argumenty musí být JSON pole řetězců.')
        if type(a.get('canOverlayRemote',False)) is not bool:
            raise ValueError('Neplatná hodnota canOverlayRemote.')
        for k in ('enabled','keepAlive','allowExternalDisplay'):
            if not isinstance(a.get(k),bool):
                raise ValueError(f'Neplatná hodnota {k}.')
    if cfg.get('display', {}).get('layout', 'existing') not in ('existing', 'pi-touch-display-2'):
        raise ValueError('Neplatný profil rozložení displejů.')
    from .display_power_config import validate_settings as validate_display_power
    validate_display_power(cfg.get('display', {}).get('power', {}))
    a = cfg['audio']
    if not isinstance(a['card'],str) or not isinstance(a['control'],str) or not a['control'].strip() or a['control'].startswith('-'):
        raise ValueError('Zadej platný ALSA mixer.')
    for key in ('pulseSink', 'playbackDevice'):
        value = a.get(key, '')
        if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 for c in value) or value.startswith('-'):
            raise ValueError('Neplatný audio výstup: '+key)
    if a['card'].startswith('-'):
        raise ValueError('Neplatná ALSA karta.')
    if type(a['maxVolume']) is not int or not 1 <= a['maxVolume'] <= 100:
        raise ValueError('Limit hlasitosti musí být 1–100 %.')
    drm = cfg.get('drm', {})
    if not isinstance(drm, dict):raise ValueError('Neplatné nastavení DRM.')
    path = drm.get('widevinePath', '')
    if not isinstance(path, str) or any(ord(c) < 32 for c in path) or (path and not Path(path).is_absolute()):
        raise ValueError('Widevine vyžaduje absolutní cestu ke knihovně nebo prázdnou hodnotu.')
    cec=cfg.get('cec',{})
    if not isinstance(cec,dict) or not isinstance(cec.get('device',''),str) or (cec.get('device') and not re.fullmatch(r'/dev/cec\d+',cec['device'])):
        raise ValueError('CEC adaptér musí být /dev/cecN nebo prázdný.')
    if type(cec.get('monitorPower',False)) is not bool or (cec.get('monitorPower') and not cec.get('device')):
        raise ValueError('Pro hlídání standby vyber CEC adaptér patřící TV.')
    if type(cec.get('receiveKeys',False)) is not bool or (cec.get('receiveKeys') and not cec.get('device')):
        raise ValueError('Pro příjem CEC tlačítek vyber adaptér TV.')
    h=cfg.get('hardware',{})
    if not isinstance(h,dict):raise ValueError('Neplatné nastavení enkodéru.')
    device=h.get('device','')
    if not isinstance(device,str) or (device and (not device.startswith('/dev/input/') or '..' in Path(device).parts or '\x00' in device)):
        raise ValueError('Enkodér musí být konkrétní zařízení v /dev/input/.')
    for key,default,maximum in [('step',2,10),('relativeCode',7,15),('muteCode',113,767)]:
        value=h.get(key,default)
        if type(value) is not int or not (1 if key=='step' else 0)<=value<=maximum:
            raise ValueError('Neplatná hodnota enkodéru: '+key)
    if type(h.get('invert',False)) is not bool:raise ValueError('Neplatný směr enkodéru.')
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
