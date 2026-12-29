"""Display evidence and an opt-in Xorg layout applied before Qt initialization."""
import hashlib
import os
import re
from pathlib import Path


def connector_name(name):
    return re.sub(r'^card\d+-', '', name).replace('HDMI-A-', 'HDMI-')


def drm_connectors(root='/sys/class/drm'):
    result = {}
    try:
        paths = [Path(root)/name for name in os.listdir(root) if re.match(r'^card\d+-', name)]
    except OSError:
        return None  # Unavailable evidence must never look like unplugging a TV.
    for path in paths:
        try:
            status = (path/'status').read_text().strip()
        except OSError:
            result[connector_name(path.name)] = None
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
    if current is None:
        return ''
    baseline = baseline or {}
    key = connector_name(name)
    before, now = baseline.get(key), current.get(key)
    if now is not None and now['status'] == 'disconnected':
        return 'HDMI/DP výstup byl odpojen.'
    if before is not None and key not in current:
        return 'Fyzický výstup zmizel.'
    if before and now and before['edid'] and now['edid'] and before['edid'] != now['edid']:
        return 'Na výstupu se změnila identita displeje (EDID).'
    return ''


# Explicit opt-in profile, stored with the existing display selection.
TOUCH_DISPLAY_2_LAYOUT = 'pi-touch-display-2'


def xrandr_outputs(text):
    """Read connector modes/geometry without importing Qt or depending on screen IDs."""
    outputs = {}
    current = None
    for line in text.splitlines():
        match = re.match(r'^(\S+) (connected|disconnected)\b(.*)', line)
        if match:
            name, state, rest = match.groups()
            geometry = re.search(r'\b(\d+)x(\d+)([+-]\d+)([+-]\d+)', rest)
            rotation = 'normal'
            if geometry:
                tail = rest[geometry.end():].lstrip()
                orientation = re.match(r'(normal|left|right|inverted)\b', tail)
                if orientation: rotation = orientation[1]
            current = {'connected':state == 'connected', 'primary':bool(re.search(r'\bprimary\b',rest)),
                       'geometry':tuple(map(int, geometry.groups())) if geometry else None,
                       'rotation':rotation, 'modes':set()}
            outputs[name] = current
        elif current is not None:
            mode = re.match(r'^\s+(\d+x\d+)\s', line)
            if mode: current['modes'].add(mode[1])
    return outputs


def display_layout_command(text, profile):
    if profile != TOUCH_DISPLAY_2_LAYOUT:
        return []
    outputs = xrandr_outputs(text)
    dsi = outputs.get('DSI-1-2')
    hdmi = outputs.get('HDMI-1')
    if not dsi or not dsi['connected']:
        raise ValueError('DSI-1-2 není připojen; rozložení nebylo změněno.')
    # Touch Display 2 exposes a portrait native mode on the target Xorg driver.
    # Other driver versions expose the landscape mode; rotate the actual mode.
    mode = next((name for name in ('1200x1920','1920x1200') if name in dsi['modes']), None)
    if mode is None:
        raise ValueError('DSI-1-2 nenabízí režim 1200x1920 ani 1920x1200; rozložení nebylo změněno.')
    native_width, native_height = map(int, mode.split('x'))
    rotated_width, rotated_height = native_height, native_width
    connected_hdmi = bool(hdmi and hdmi['connected'])
    if connected_hdmi and '1920x1080' not in hdmi['modes']:
        raise ValueError('HDMI-1 nenabízí režim 1920x1080; rozložení nebylo změněno.')
    dsi_ready = dsi['primary'] and dsi['rotation'] == 'left' and dsi['geometry'] == (rotated_width,rotated_height,0,0)
    hdmi_ready = not connected_hdmi or (hdmi['rotation'] == 'normal' and hdmi['geometry'] == (1920,1080,rotated_width,0))
    if dsi_ready and hdmi_ready:
        return []
    command = ['xrandr','--output','DSI-1-2','--mode',mode,'--rotate','left','--primary','--pos','0x0']
    if connected_hdmi:
        command += ['--output','HDMI-1','--mode','1920x1080','--rotate','normal','--right-of','DSI-1-2']
    return command


def configure_x11_layout(display, windowed=False, environ=None, runner=None):
    """Before QApplication: extend the existing Xorg session, never start another one."""
    import logging
    import os
    import subprocess
    env = os.environ if environ is None else environ
    log = logging.getLogger(__name__)
    if display.get('layout', 'existing') != TOUCH_DISPLAY_2_LAYOUT or windowed:
        log.info('Displeje: profil=%s, windowed=%s; rozložení řídí systém.',display.get('layout','existing'),windowed)
        return False
    if (not env.get('DISPLAY') or env.get('XDG_SESSION_TYPE') == 'wayland'
            or env.get('QT_QPA_PLATFORM', 'xcb').split(':',1)[0] != 'xcb'):
        log.warning('Displeje: profil DSI/HDMI vyžaduje existující Xorg relaci.')
        return False
    run = runner or subprocess.run
    options = dict(capture_output=True, text=True, timeout=5, check=True, env={**env,'LC_ALL':'C'})
    try:
        query = run(['xrandr','--query'], **options).stdout
        command = display_layout_command(query, TOUCH_DISPLAY_2_LAYOUT)
        if command:
            run(command, **options)
            verified = run(['xrandr','--query'], **options).stdout
            if display_layout_command(verified, TOUCH_DISPLAY_2_LAYOUT):
                raise ValueError('Xorg nepotvrdil požadované rozšířené rozložení.')
        log.info('Displeje: DSI-1-2 primární, rotace left; připojené HDMI-1 napravo bez zrcadlení.')
        log.info('Displeje: ověřené výstupy: %s', '; '.join(line for line in (verified if command else query).splitlines() if ' connected' in line))
        return True
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        if isinstance(error, subprocess.CalledProcessError):
            detail = 'xrandr exit '+str(error.returncode)+': '+(error.stderr or '').strip()[:1000]
        else:
            detail = str(error) if isinstance(error, ValueError) else type(error).__name__
        log.warning('Displeje: nastavení DSI/HDMI selhalo (%s); start kiosku pokračuje.',detail)
        return False
