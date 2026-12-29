"""Playback handoff: release MPD's output with stop, never automatically resume.

The project previously had no MPD session coordinator. This small async adapter
is shared by application management; it does not change MPD or ALSA settings.
"""
import os
from PySide6.QtCore import QObject, QTimer
from PySide6.QtNetwork import QTcpSocket


class PlaybackHandoff(QObject):
    def __init__(self, host, port, parent=None):
        super().__init__(parent)
        self.host, self.port = host, port
        self.socket = QTcpSocket(self)
        self.socket.readyRead.connect(self.read)
        self.socket.errorOccurred.connect(self.error)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(lambda: self.finish('MPD neuvolnil zvukový výstup včas.'))
        self.callback = None
        self.buffer = bytearray()
        self.stage = 'greeting'

    def acquire(self, callback):
        self.cancel()
        self.callback = callback
        self.stage = 'greeting'; self.buffer.clear()
        self.timer.start(3000)
        self.socket.connectToHost(self.host, self.port)

    def read(self):
        self.buffer.extend(bytes(self.socket.readAll()))
        if len(self.buffer) > 8192:
            self.finish('MPD vrátil neplatnou odpověď.'); return
        while b'\n' in self.buffer:
            line, _, remaining = self.buffer.partition(b'\n'); self.buffer = bytearray(remaining)
            if self.stage == 'greeting':
                if not line.startswith(b'OK MPD '):
                    self.finish('MPD vrátil neplatnou odpověď.'); return
                password = os.environ.get('MEDIAKIOSK_MPD_PASSWORD', '')
                if password:
                    if any(ord(c) < 32 for c in password):
                        self.finish('Neplatné přihlašovací údaje MPD.'); return
                    escaped = password.replace('\\', '\\\\').replace('"', '\\"')
                    self.socket.write(('password "'+escaped+'"\n').encode()); self.stage = 'auth'
                else:
                    self.socket.write(b'stop\n'); self.stage = 'stop'
            elif line == b'OK':
                if self.stage == 'auth': self.socket.write(b'stop\n'); self.stage = 'stop'
                else: self.finish(''); return
            elif line.startswith(b'ACK'):
                self.finish('MPD odmítl uvolnění výstupu; ověř přihlášení a oprávnění stop.'); return

    def error(self, error):
        # A machine without MPD may still use the TV frontend.
        if error == QTcpSocket.SocketError.ConnectionRefusedError:
            self.finish('')
        else:
            self.finish('MPD není dostupný; zvukový výstup nebyl uvolněn.')

    def finish(self, error):
        callback = self.callback
        self.cancel()
        if callback: callback(error)

    def cancel(self):
        self.callback = None
        self.timer.stop(); self.socket.abort()
