"""Tvheadend configuration and parsing; no Qt, tuner access or secret logging."""
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit

DEFAULTS = {'url': 'http://127.0.0.1:9981', 'profile': 'pass', 'timeout': 8,
            'retries': 2, 'credentialsFile': '', 'mpdHost': '127.0.0.1', 'mpdPort': 6600}
UUID = re.compile(r'^[a-fA-F0-9]{32}$')


def settings(value=None):
    if value is not None and not isinstance(value, dict):
        raise ValueError('Tvheadend: nastavení musí být objekt.')
    cfg = {**DEFAULTS, **(value or {})}
    if not isinstance(cfg['url'], str):
        raise ValueError('Tvheadend: adresa musí být řetězec.')
    if any(key in cfg for key in ('password', 'username', 'token')):
        raise ValueError('Tvheadend: použij soukromý soubor s přihlašovacími údaji.')
    try:
        url = urlsplit(cfg['url'])
        loopback = url.hostname == 'localhost' or ipaddress.ip_address(url.hostname).is_loopback
    except (ValueError, TypeError):
        loopback = False
    try:
        if (url.scheme not in ('http', 'https') or not url.hostname or url.username is not None
                or url.password is not None or url.query or url.fragment or url.path not in ('', '/')
                or url.port == 0 or any(c.isspace() or ord(c) < 32 for c in cfg['url'])):
            raise ValueError
        if url.scheme == 'http' and not loopback:
            raise ValueError
    except (ValueError, AttributeError, UnboundLocalError, TypeError):
        raise ValueError('Tvheadend: zadej HTTP na loopback nebo HTTPS bez hesla a cesty.') from None
    cfg['url'] = cfg['url'].rstrip('/')
    if not isinstance(cfg['profile'], str) or not re.fullmatch(r'[\w .-]{1,128}', cfg['profile']):
        raise ValueError('Tvheadend: neplatný streamovací profil.')
    for key, low, high in [('timeout', 2, 60), ('retries', 0, 3), ('mpdPort', 1, 65535)]:
        if type(cfg[key]) is not int or not low <= cfg[key] <= high:
            raise ValueError('Tvheadend: neplatné nastavení '+key+'.')
    for key in ('credentialsFile', 'mpdHost'):
        if not isinstance(cfg[key], str) or any(ord(c) < 32 for c in cfg[key]):
            raise ValueError('Tvheadend: neplatné nastavení '+key+'.')
    if cfg['credentialsFile'] and not Path(cfg['credentialsFile']).is_absolute():
        raise ValueError('Tvheadend: soubor s údaji musí mít absolutní cestu.')
    if not cfg['mpdHost'] or any(c.isspace() for c in cfg['mpdHost']):
        raise ValueError('Tvheadend: zadej MPD server.')
    return cfg


def credentials(cfg):
    """Use instance-local private storage, never credentials in config.json/URLs."""
    path = cfg.get('credentialsFile')
    if not path:
        return os.environ.get('MEDIAKIOSK_TVH_USERNAME', ''), os.environ.get('MEDIAKIOSK_TVH_PASSWORD', '')
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd) as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
                raise ValueError
            data = json.loads(stream.read(16385))
        user, password = data['username'], data['password']
        if not isinstance(user, str) or not isinstance(password, str):
            raise ValueError
        return user, password
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError('Tvheadend: nelze číst soukromé údaje (vlastník relace, práva 600, JSON username/password).') from None


def channel_id(value):
    if not isinstance(value, str) or not UUID.fullmatch(value):
        raise ValueError('Tvheadend: neplatné UUID stanice.')
    return value


def parse_channels(entries):
    channels = {}
    for item in entries:
        if not isinstance(item, dict) or item.get('enabled') is False:
            continue
        identifier = item.get('uuid', item.get('key'))
        name = item.get('name', item.get('val'))
        if not isinstance(identifier, str) or not UUID.fullmatch(identifier) or not isinstance(name, str):
            continue
        # channel/list encloses disabled names in braces.
        if name.startswith('{') and name.endswith('}'):
            continue
        number = item.get('number', 0)
        try: number = float(number)
        except (ValueError, TypeError): number = 0
        if not math.isfinite(number): number = 0
        channels[identifier] = {'id': identifier, 'name': name, 'number': number,
                                'tags': item.get('tags', []), 'icon': item.get('icon', ''), 'events': []}
    return sorted(channels.values(), key=lambda c: (c['number'] or float('inf'), c['name'].casefold()))


def parse_events(entries, identifier=None):
    events = {}
    for item in entries:
        if not isinstance(item, dict) or (identifier and item.get('channelUuid') != identifier):
            continue
        channel = item.get('channelUuid')
        if not isinstance(channel, str) or not UUID.fullmatch(channel):
            continue
        begin, stop = item.get('start'), item.get('stop')
        if (type(begin) not in (int, float) or type(stop) not in (int, float)
                or not math.isfinite(begin) or not math.isfinite(stop) or not 0 <= begin < stop < 253402300800):
            continue
        event_id = item.get('eventId', begin)
        if type(event_id) not in (int, float, str): event_id = begin
        key = (channel, event_id)
        events[key] = {'id': str(item.get('eventId', '')), 'channelId': item.get('channelUuid'),
                       'title': str(item.get('title') or 'Bez názvu'), 'start': begin, 'stop': stop,
                       'description': str(item.get('description') or item.get('summary') or '')}
    return sorted(events.values(), key=lambda e: e['start'])


def default_credentials_path():
    """Keep secrets with the selected AppSteward instance, or standalone config."""
    directory = os.environ.get('APP_CREDENTIALS_DIR')
    if directory:
        return Path(directory)/'tvheadend.json'
    instance = os.environ.get('APP_INSTANCE')
    if instance:
        return Path(instance)/'credentials/tvheadend.json'
    from .config import config_path
    return config_path().parent/'tvheadend.credentials.json'


def store_credentials(username, password, path=None):
    """Explicit settings save only: atomic private file, never values in config.json."""
    import tempfile
    path = Path(path or default_credentials_path())
    if (not path.is_absolute() or not isinstance(username, str) or not username.strip()
            or not isinstance(password, str) or '\x00' in username or '\x00' in password):
        raise ValueError('Zadej uživatelské jméno a absolutní cestu soukromého souboru.')
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        if path.is_symlink() or (path.exists() and (not path.is_file() or path.stat().st_uid != os.getuid())):
            raise ValueError
        fd, temporary = tempfile.mkstemp(prefix='.tvheadend-', dir=path.parent)
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            json.dump({'username':username, 'password':password}, stream, ensure_ascii=False)
            stream.write('\n')
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except (OSError, ValueError):
        raise ValueError('Přihlášení nelze uložit; ověř cestu, vlastníka a právo zápisu. Soubor nesmí být symlink.') from None
    finally:
        if temporary is not None:
            Path(temporary).unlink(missing_ok=True)
    return path
