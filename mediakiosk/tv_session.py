"""Sequenced TV handoff and inactivity power management."""
import logging
from PySide6.QtCore import QObject, QTimer, Signal
from .cec import CecController, power_state
from .tv_remote import physical_address


class TvSession(QObject):
    ready = Signal()
    status = Signal(str)
    warning = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cec = CecController(self)
        self.cec.completed.connect(self.completed)
        self.pending = False
        self.device = ''
        self.warn = QTimer(self); self.warn.setSingleShot(True)
        self.sleep = QTimer(self); self.sleep.setSingleShot(True)
        self.warn.timeout.connect(lambda: self.warning.emit(True))
        self.sleep.timeout.connect(self.standby)

    def request(self, config):
        if self.pending:return
        if self.cec.running:
            self.status.emit('TV právě dokončuje CEC příkaz; zkus přesun znovu.'); return
        self.cancel_idle()
        self.device = config.get('device', '')
        self.cec.receive_keys = config.get('receiveKeys', False)
        if not self.device:
            self.ready.emit(); return
        self.pending = True
        self.status.emit('Ověřuji stav TV…')
        self.cec.run(self.device, 'power')

    def completed(self, action, output, success):
        if not self.pending:return
        logging.getLogger(__name__).info('TV přesun: krok=%s, úspěch=%s\n%s', action, success, output)
        if action == 'power' and (not success or power_state(output) == 'unknown'):
            self.status.emit('TV neodpovídá na stav; zkouším probuzení…')
            self.cec.run(self.device, 'on'); return
        if not success:
            self.pending = False
            self.status.emit('Přesun na TV selhal ('+action+'): '+(output.splitlines() or ['CEC bez odpovědi'])[0]); return
        if action == 'power':
            state = power_state(output)
            if state == 'unknown':
                self.pending = False; self.status.emit('Stav TV nelze ověřit.'); return
            self.cec.run(self.device, 'on' if state == 'standby' else 'inspect')
        elif action == 'on':self.cec.run(self.device, 'inspect')
        elif action == 'inspect':
            address = physical_address(output)
            if not address or address in ('0.0.0.0', 'f.f.f.f'):
                self.pending = False; self.status.emit('Nelze určit HDMI adresu kiosku.'); return
            self.source_address = address
            self.cec.run(self.device, 'input', address)
        elif action == 'input':
            self.cec.run(self.device, 'source', self.source_address)
        elif action == 'source':
            self.pending = False; self.ready.emit()

    def cancel_idle(self):
        self.warn.stop(); self.sleep.stop(); self.warning.emit(False)

    def idle(self, config):
        self.cancel_idle()
        self.device = config.get('device', '')
        if self.device:
            self.warn.start(5*60*1000); self.sleep.start(10*60*1000)

    def standby(self):
        self.warning.emit(False)
        if self.cec.running:
            self.sleep.start(1000); return
        self.cec.run(self.device, 'off')

    def stop(self):
        self.pending = False; self.cancel_idle(); self.cec.stop()
