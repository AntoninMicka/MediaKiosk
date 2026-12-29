"""Configure process-local browser audio before importing Qt WebEngine."""
import json
import os
from pathlib import Path
import shlex
import subprocess


def configure_browser_audio(audio, environ=None):
    env = os.environ if environ is None else environ
    card = audio['card']
    sink = audio.get('pulseSink', '')
    device = audio.get('playbackDevice', '') or (f'plughw:{card},0' if card else '')
    if card or sink:
        try:
            result = subprocess.run(['pactl', '--format=json', 'list', 'sinks'],
                                    capture_output=True, text=True, timeout=3, check=True)
        except (OSError, subprocess.SubprocessError):
            if sink:
                raise ValueError('Vybraný PulseAudio/PipeWire výstup nelze ověřit pomocí pactl.')
        else:
            sinks = json.loads(result.stdout)
            if sink:
                matches = [s for s in sinks if s['name'] == sink]
            else:
                # ALSA IDs remain stable when USB/HDMI card numbers change.
                numbers = {card}
                for path in Path('/proc/asound').glob('card[0-9]*/id'):
                    if path.read_text().strip() == card:
                        numbers.add(path.parent.name[4:])
                matches = [s for s in sinks if str(s.get('properties', {}).get('alsa.card')) in numbers]
            if len(matches) != 1:
                raise ValueError('Zvukový výstup není jednoznačný nebo chybí. V Nastavení → Zvuk zadej Pulse sink z pactl list short sinks.')
            env['PULSE_SINK'] = matches[0]['name']
    flags = shlex.split(env.get('QTWEBENGINE_CHROMIUM_FLAGS', ''))
    flags = [f for f in flags if not f.startswith('--alsa-output-device=')]
    if device:
        flags.append('--alsa-output-device='+device)
    env['QTWEBENGINE_CHROMIUM_FLAGS'] = shlex.join(flags)


def native_audio_device(audio, environ=None):
    """Adapt the existing shared routing to a native player, without global writes."""
    env = os.environ if environ is None else environ
    sink = audio.get('pulseSink', '') or env.get('PULSE_SINK', '')
    if sink:
        return 'pulse/'+sink
    device = audio.get('playbackDevice', '')
    if not device and audio.get('card'):
        device = 'plughw:'+audio['card']+',0'
    return 'alsa/'+device if device else 'auto'
