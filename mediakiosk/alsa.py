"""Pure ALSA parsing/command building. Mixer values are mapped percentages (-M)."""
from dataclasses import dataclass
import re

@dataclass(frozen=True)
class MixerState:
    volume: int
    muted: bool | None

def parse_mixer(output: str) -> MixerState:
    values, switches = [], []
    for line in output.splitlines():
        if not re.search(r'\bPlayback\s+-?\d',line):
            continue
        matches = re.findall(r'\[(\d+)%\]',line)
        if matches: values.append(int(matches[0]))
        sw = re.findall(r'\[(on|off)\]',line)
        if sw: switches.append(sw[-1])
    if not values:
        raise ValueError('ALSA prvek nemá čitelnou hlasitost Playback.')
    return MixerState(max(values), all(s=='off' for s in switches) if switches else None)

def args(card, control, *action):
    return ['-M', *(['-c',card] if card else []), *action[:1],control,*action[1:]]

def clamp(value, limit):
    return max(0,min(int(value),limit,100))
