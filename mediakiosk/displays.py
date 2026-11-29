"""Read-only DRM evidence supplements QScreen (not a universal TV power sensor)."""
import hashlib
import re
from pathlib import Path


def connector_name(name):
    return re.sub(r'^card\d+-', '', name).replace('HDMI-A-', 'HDMI-')


def drm_connectors(root='/sys/class/drm'):
    result = {}
    for path in Path(root).glob('card*-*'):
        try:
            status = (path/'status').read_text().strip()
        except OSError:
            continue
        try:
            edid = (path/'edid').read_bytes()
        except OSError:
            edid = b''
        key = connector_name(path.name)
        entry = {'status': status, 'edid': hashlib.sha256(edid).hexdigest() if edid else ''}
        # The Qt connector name cannot disambiguate identical names on two cards.
        result[key] = None if key in result else entry
    return result


def output_loss_reason(name, baseline, current):
    key = connector_name(name)
    before, now = baseline.get(key), current.get(key)
    if now is not None and now['status'] == 'disconnected':
        return 'HDMI/DP výstup byl odpojen.'
    if before is not None and key not in current:
        return 'Fyzický výstup zmizel.'
    if before and now and before['edid'] and now['edid'] and before['edid'] != now['edid']:
        return 'Na výstupu se změnila identita displeje (EDID).'
    return ''
