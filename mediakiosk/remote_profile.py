"""DOBE keyboard mappings and configuration validation, independent of Qt."""
DEFAULT_BINDINGS = {
    'Up': 'up', 'Left': 'left', 'Right': 'right', 'Down': 'down',
    'Return': 'activate', 'Enter': 'activate', 'F1': 'play_pause',
    'F2': 'stop', 'Pause': 'back', 'F3': 'context_menu', 'Backspace': 'home',
}
ACTIONS = frozenset(DEFAULT_BINDINGS.values())
NATIVE = {'up', 'left', 'right', 'down', 'activate'}


def validate_profile(profile):
    if not isinstance(profile, dict):
        raise ValueError('Neplatný profil dálkového ovladače.')
    if type(profile.get('enabled', True)) is not bool:
        raise ValueError('Neplatný stav dálkového ovladače.')
    bindings = profile.get('bindings', {})
    if not isinstance(bindings, dict):
        raise ValueError('Neplatné mapování ovladače.')
    for key, action in bindings.items():
        if not isinstance(key, str) or key not in DEFAULT_BINDINGS or (action is not None and (not isinstance(action, str) or action not in ACTIONS)):
            raise ValueError('Neplatné mapování ovladače: ' + str(key))
        if action in NATIVE and DEFAULT_BINDINGS[key] != action:
            raise ValueError('Navigace používá původní Qt klávesu: ' + key)
    return profile

