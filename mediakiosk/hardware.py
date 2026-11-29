"""Opt-in read access to ONE dedicated Linux input device; all audio uses AudioManager."""
import time
from PySide6.QtCore import QObject, QSocketNotifier, QTimer, Signal


class EncoderDecoder:
    def __init__(self, config):
        self.config = config
        self.last_mute = float('-inf')
        self.desynchronized = False
    def decode(self, kind, code, value, now=None):
        now = time.monotonic() if now is None else now
        if kind == 0:
            if code == 3:self.desynchronized = True  # SYN_DROPPED
            elif code == 0:self.desynchronized = False
            return 0, False
        if self.desynchronized:return 0, False
        if kind == 2 and code == self.config.get('relativeCode',7):
            delta = max(-20,min(20,value)) * self.config.get('step',2)
            return -delta if self.config.get('invert',False) else delta, False
        if kind == 1 and value == 1:
            if code == self.config.get('muteCode',113) and now-self.last_mute >= .25:
                self.last_mute = now
                return 0, True
        return 0, False


class HardwareController(QObject):
    turn = Signal(int)
    mute = Signal()
    status = Signal(str)
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.device = self.notifier = None
        self.retry = QTimer(self); self.retry.setInterval(2000); self.retry.timeout.connect(self.open)
        self.configure(config)
    def configure(self, config):
        self.stop(); self.config = dict(config); self.decoder = EncoderDecoder(self.config)
        if self.config.get('device'):
            self.retry.start(); QTimer.singleShot(0,self.open)
        else:self.status.emit('Enkodér: vypnutý')
    def open(self):
        if self.device is not None or not self.retry.isActive():return
        device = None
        try:
            from evdev import InputDevice
            device = InputDevice(self.config['device'])
            caps = device.capabilities()
            if self.config.get('relativeCode',7) not in caps.get(2,[]):
                raise OSError('Zařízení nemá zvolenou relativní osu enkodéru.')
            if self.config.get('muteCode',113) not in caps.get(1,[]):
                raise OSError('Zařízení nemá zvolenou klávesu mute.')
            device.grab()  # Dedicated encoder: avoid the desktop changing another mixer too.
            self.device = device
            self.notifier = QSocketNotifier(device.fd,QSocketNotifier.Type.Read,self)
            self.notifier.activated.connect(self.read)
            self.status.emit('Enkodér: '+device.name)
        except (ImportError,OSError) as exc:
            if device is not None:device.close()
            self.status.emit('Enkodér není dostupný: '+str(exc))
    def read(self,*args):
        try:
            for event in self.device.read():
                delta, mute = self.decoder.decode(event.type,event.code,event.value)
                if delta:self.turn.emit(delta)
                if mute:self.mute.emit()
        except BlockingIOError:
            pass
        except OSError as exc:
            self.disconnect(); self.decoder = EncoderDecoder(self.config)
            self.status.emit('Enkodér odpojen: '+str(exc))
    def disconnect(self):
        if self.notifier:
            self.notifier.setEnabled(False); self.notifier.deleteLater(); self.notifier = None
        if self.device:
            self.device.close(); self.device = None
    def stop(self):
        self.retry.stop(); self.disconnect()
