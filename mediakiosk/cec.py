"""CEC is exclusively manual: no active-source, routing, startup or shutdown commands."""
import re
from pathlib import Path
from PySide6.QtCore import QObject,QProcess,QTimer,Signal


def cec_arguments(device, action):
    if not re.fullmatch(r'/dev/cec\d+',device):raise ValueError('Vyber /dev/cecN adaptér.')
    actions = {
        'inspect': [],
        'prepare': ['--playback','--osd-name=MediaKiosk'],
        'query': ['--to=0','--give-device-power-status','--give-device-vendor-id','--get-cec-version','--give-osd-name'],
        'power': ['--to=0','--give-device-power-status'],
        'on': ['--to=0','--image-view-on'],
        'off': ['--to=0','--standby'],
    }
    if action not in actions:raise ValueError('Neznámý CEC příkaz.')
    return ['--device='+device,*actions[action]]


def power_state(output):
    states=re.findall(r'pwr-state:\s*([^\n]+)',output.lower())
    if not states:return 'unknown'
    state=states[-1].strip()
    if state.startswith(('standby','in-transition-on-to-standby')):return 'standby'
    if state.startswith('on'):return 'on'
    return 'unknown'


class CecController(QObject):
    result = Signal(str)
    power = Signal(str)
    busy = Signal(bool)
    def __init__(self,parent=None):
        super().__init__(parent); self.running = False; self.timed_out = False
        self.process = QProcess(self); self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(8000)
        self.timer.timeout.connect(self.expire)
    @staticmethod
    def adapters():return sorted(str(p) for p in Path('/dev').glob('cec[0-9]*') if re.fullmatch(r'cec\d+',p.name))
    def run(self,device,action):
        if self.running:return
        try:arguments = cec_arguments(device,action)
        except ValueError as exc:self.result.emit(str(exc)); return
        self.action = action
        self.running = True; self.timed_out = False; self.busy.emit(True)
        self.process.start('cec-ctl',arguments); self.timer.start()
    def expire(self):
        self.timed_out = True; self.process.kill()
    def finished(self,code,status):
        self.timer.stop(); self.running = False; self.busy.emit(False)
        out = bytes(self.process.readAllStandardOutput()).decode(errors='replace')
        err = bytes(self.process.readAllStandardError()).decode(errors='replace')
        if self.action=='power' and code==0 and not self.timed_out:self.power.emit(power_state(out))
        prefix = 'CEC: vypršel čas.\n' if self.timed_out else f'cec-ctl: návratový kód {code}.\n'
        self.result.emit(prefix+out+err)
    def failed(self,error):
        if error == QProcess.ProcessError.FailedToStart:
            self.timer.stop(); self.running = False; self.busy.emit(False)
            self.result.emit('Nelze spustit cec-ctl. Nainstaluj v4l-utils.')
    def stop(self):
        self.timer.stop()
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.process.kill(); self.process.waitForFinished(1000)
