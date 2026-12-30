"""Bounded HDMI-CEC commands; power and input changes are always user initiated."""
import re
from pathlib import Path
from PySide6.QtCore import QObject,QProcess,QTimer,Signal


def cec_arguments(device, action, value=None, receive_keys=False):
    if not re.fullmatch(r'/dev/cec\d+',device):raise ValueError('Vyber /dev/cecN adaptér.')
    actions = {
        'inspect': [],
        'prepare': ['--playback','--osd-name=MediaKiosk'],
        'query': ['--to=0','--give-device-power-status','--give-device-vendor-id','--get-cec-version','--give-osd-name'],
        'power': ['--to=0','--give-device-power-status'],
        'on': ['--playback','--osd-name=MediaKiosk','--to=0','--image-view-on',
               '--text-view-on','--user-control-pressed','ui-cmd=0x6d','--user-control-released'],
        'off': ['--to=0','--standby'],
    }
    if action in ('input','source'):
        if not isinstance(value,str) or not re.fullmatch(r'[0-9a-fA-F](?:\.[0-9a-fA-F]){3}',value):
            raise ValueError('CEC fyzická adresa musí mít formát 1.0.0.0.')
        parts = value.lower().split('.')
        invalid_tail = '0' in parts and any(p != '0' for p in parts[parts.index('0')+1:])
        if parts[0] == '0' or 'f' in parts or invalid_tail:
            raise ValueError('Neplatná adresa HDMI zdroje.')
        actions[action] = ['--to=0', '--set-stream-path' if action=='input' else '--active-source', 'phys-addr='+value]
    if action == 'key':
        keys = {'up':0x01,'down':0x02,'left':0x03,'right':0x04,'ok':0x00,
                'menu':0x09,'back':0x0d,'inputs':0x34,'volume-up':0x41,'volume-down':0x42,'mute':0x43}
        if value not in keys:raise ValueError('Neznámé tlačítko TV.')
        actions[action] = ['--to=0','--user-control-pressed',f'ui-cmd=0x{keys[value]:02x}','--user-control-released']
    if action not in actions:raise ValueError('Neznámý CEC příkaz.')
    args=actions[action]
    if receive_keys and '--playback' in args:args=[*args,'--no-rc-passthrough']
    return ['--device='+device,*args]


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
    completed = Signal(str, str, bool)
    def __init__(self,parent=None,receive_keys=False):
        super().__init__(parent); self.receive_keys=receive_keys; self.running = False; self.timed_out = False; self.stopped = False
        self.waking = False; self.wake_log = ''; self.wake_checks = 0
        self.wake_timer = QTimer(self); self.wake_timer.setSingleShot(True); self.wake_timer.setInterval(4000)
        self.wake_timer.timeout.connect(self.check_wakeup)
        self.process = QProcess(self); self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.timer = QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(8000)
        self.timer.timeout.connect(self.expire)
    @staticmethod
    def adapters():return sorted(str(p) for p in Path('/dev').glob('cec[0-9]*') if re.fullmatch(r'cec\d+',p.name))
    def run(self,device,action,value=None):
        if self.running or self.stopped:return
        try:arguments = cec_arguments(device,action,value,self.receive_keys)
        except ValueError as exc:self.result.emit(str(exc)); return
        self.device = device
        self.action = action
        if action == 'on':self.wake_checks = 0
        self.running = True; self.timed_out = False; self.busy.emit(True)
        self.process.start('cec-ctl',arguments); self.timer.start()
    def expire(self):
        self.timed_out = True; self.process.kill()
    def check_wakeup(self):
        if self.stopped:return
        self.timed_out = False
        self.action = 'wake-check'
        self.wake_checks += 1
        self.process.start('cec-ctl',cec_arguments(self.device,'power')); self.timer.start()
    def finished(self,code,status):
        self.timer.stop()
        out = bytes(self.process.readAllStandardOutput()).decode(errors='replace')
        err = bytes(self.process.readAllStandardError()).decode(errors='replace')
        success = (code==0 and status==QProcess.ExitStatus.NormalExit and not self.timed_out
                   and not re.search(r'transmit failed|tx,.*(?:nack|not acknowledged|error|timeout|max retries|arbitration lost|low drive)|tx status:.*(?:nack|not acknowledged|error|timeout|max retries|arbitration lost|low drive)',out+err,re.I))
        prefix = 'CEC: vypršel čas.\n' if self.timed_out else f'cec-ctl: návratový kód {code}.\n'
        message = prefix+out+err
        if self.action=='on' and not self.stopped:
            # A transmitted wake command is not evidence that the TV woke up.
            self.wake_log = message
            self.waking = True
            self.result.emit('Probouzení odesláno; za 4 s ověřím stav TV.\n'+message)
            self.wake_timer.start()
            return
        if self.action=='wake-check' and not self.stopped:
            state=power_state(out) if success else 'unknown'
            if state!='on' and self.wake_checks<3:
                self.wake_log+='\nOvěření '+str(self.wake_checks)+':\n'+message
                self.result.emit('Čekám na zapnutí TV; znovu ověřím stav za 4 s.\n'+message)
                self.wake_timer.start()
                return
        self.running = False; self.busy.emit(False)
        if self.action=='power' and success:self.power.emit(power_state(out))
        if self.action=='wake-check':
            state=power_state(out) if success else 'unknown'
            summary={'on':'TV potvrdila zapnutý stav.', 'standby':'TV stále hlásí standby. Ověř EasyLink/CEC a probouzení v TV.',
                     'unknown':'Probuzení nebylo potvrzeno. Ověř nastavení TV a CEC výpis.'}[state]
            message=summary+'\n'+self.wake_log+'\nOvěření:\n'+message
            self.waking=False
            self.completed.emit('on',message,state=='on')
        else:self.completed.emit(self.action,message,success)
        self.result.emit(message)
    def failed(self,error):
        if error == QProcess.ProcessError.FailedToStart:
            self.timer.stop(); self.running = False; self.busy.emit(False)
            self.waking = False; self.wake_timer.stop()
            self.result.emit('Nelze spustit cec-ctl. Nainstaluj v4l-utils.')
            self.completed.emit(self.action,'Nelze spustit cec-ctl. Nainstaluj v4l-utils.',False)
    def stop(self):
        self.stopped=True; self.wake_timer.stop()
        self.timer.stop()
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.process.kill(); self.process.waitForFinished(1000)
