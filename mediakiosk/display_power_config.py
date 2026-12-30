"""Display power configuration validation, independent of Qt."""
import re

BACKLIGHT = r'/sys/class/backlight/[a-zA-Z0-9_.:@-]+/bl_power'


def validate_settings(config):
    if not isinstance(config, dict):
        raise ValueError('Neplatné nastavení uspávání displeje.')
    path = config.get('backlight', '')
    if not isinstance(path, str) or (path and (not re.fullmatch(BACKLIGHT, path) or path.split('/')[-2] in ('.','..'))):
        raise ValueError('Podsvit musí být /sys/class/backlight/<zařízení>/bl_power.')
    seconds = config.get('idleSeconds', 300)
    if type(seconds) is not int or not 0 <= seconds <= 86400:
        raise ValueError('Uspání displeje musí být 0–86400 sekund (0 = vypnuto).')
    if type(config.get('powerButton', False)) is not bool:
        raise ValueError('Neplatné nastavení fyzického PWR tlačítka.')
    if config.get('powerButton') and not path:
        raise ValueError('Pro PWR tlačítko vyber podsvit DSI displeje.')

