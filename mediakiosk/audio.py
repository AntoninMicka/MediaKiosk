"""Async ALSA access: serialized commands, polling, no writes at startup."""
from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from .alsa import parse_mixer, args, clamp

class AudioManager(QObject):
    changed = Signal(int, bool, bool)  # volume, muted, native switch available
    status = Signal(str)
    available = Signal(bool)
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.stopped = False
        self.config = dict(config)
        self.state = None
        self.pending = None
        self.restore = None
        self.job = None
        self.generation = 0
        self.proc = QProcess(self)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.setInterval(2500)
        self.timeout.timeout.connect(self.proc.kill)
        self.poller = QTimer(self)
        self.poller.setInterval(1000)
        self.poller.timeout.connect(self.poll)
        self.poller.start()
        QTimer.singleShot(0,self.poll)
    def configure(self,cfg):
        if self.config == cfg: return
        self.config = dict(cfg)
        self.generation += 1
        self.pending = self.restore = self.state = None
        self.available.emit(False)
        self.poll()
    def run(self, action):
        if self.stopped or self.job is not None: return
        self.job = (self.generation,action)
        self.proc.start('amixer',args(self.config['card'],self.config['control'],*action))
        self.timeout.start()
    def poll(self):
        if self.stopped or self.job is not None: return
        if self.pending is not None:
            action,self.pending = self.pending,None
            self.run(action)
        else: self.run(('sget',))
    def set_volume(self,value):
        if self.state is None: return
        value = clamp(value,self.config['maxVolume'])
        self.restore = None
        self.pending = ('sset',f'{value}%')
        self.poll()
    def adjust_volume(self,delta):
        if self.state is None or self.stopped:return
        # Merge rapid encoder/button steps with the most recent requested value.
        action = self.pending or (self.job[1] if self.job else None)
        base = self.state.volume
        if action and action[0]=='sset' and action[1].endswith('%'):
            base = int(action[1][:-1])
        self.set_volume(base+delta)
    def toggle_mute(self):
        if self.state is None: return
        if self.state.muted is not None:
            if self.state.muted and self.state.volume > self.config['maxVolume']:
                self.status.emit('Nejdříve sniž hlasitost pod nastavený limit.'); return
            self.pending = ('sset','unmute' if self.state.muted else 'mute')
        elif self.restore is not None and self.state.volume == 0:
            self.pending = ('sset',f'{clamp(self.restore,self.config["maxVolume"])}%')
            self.restore = None
        elif self.state.volume > 0:
            self.restore = self.state.volume
            self.pending = ('sset','0%')
        else:
            self.status.emit('Mixer nemá Mute; zvyš hlasitost ručně.')
        self.poll()
    def finished(self,code,exit_status):
        if self.job is None: return
        generation,action = self.job
        self.job = None
        self.timeout.stop()
        out = bytes(self.proc.readAllStandardOutput()).decode(errors='replace')
        err = bytes(self.proc.readAllStandardError()).decode(errors='replace').strip()
        if generation != self.generation:
            self.poll(); return
        try:
            if code != 0 or exit_status != QProcess.ExitStatus.NormalExit:
                raise ValueError(err or 'amixer selhal nebo vypršel čas.')
            self.state = parse_mixer(out)
            if self.state.volume != 0 and self.pending != ('sset','0%'): self.restore = None
            muted = self.state.muted if self.state.muted is not None else self.state.volume == 0
            self.changed.emit(self.state.volume,muted,self.state.muted is not None)
            self.available.emit(True)
            msg = 'ALSA · '+self.config['control']
            if self.state.volume > self.config['maxVolume']:
                msg = 'Pozor: hlasitost nad nastaveným limitem (změna mimo kiosk).'
            elif self.state.muted is None:
                msg += ' · Mute = minimum, nikoli garantované ticho'
            self.status.emit(msg)
        except ValueError as ex:
            self.pending = self.state = self.restore = None
            self.available.emit(False)
            self.status.emit(str(ex))
        if self.pending is not None: self.poll()
    def error(self,err):
        if err == QProcess.ProcessError.FailedToStart:
            self.timeout.stop(); self.job = self.pending = self.state = self.restore = None
            self.available.emit(False)
            self.status.emit('Nelze spustit amixer (balíček alsa-utils).')
    def stop(self):
        self.stopped = True
        self.poller.stop(); self.timeout.stop()
        self.pending = None
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill(); self.proc.waitForFinished(1000)
