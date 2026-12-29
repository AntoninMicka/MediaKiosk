"""Asynchronous, cancellable Tvheadend HTTP API and bounded live-stream relay.

Only this layer sees credentials. libmpv receives a short-lived loopback URL.
Redirects are rejected, TLS verification is left enabled, server text is never logged.
"""
import json
import secrets
from PySide6.QtCore import QObject, QTimer, QUrl, QUrlQuery, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest, QNetworkReply, QTcpServer, QHostAddress
from .tvh_config import settings, credentials, channel_id


def error_text(status):
    return {401: 'Tvheadend: chybné přihlášení.', 403: 'Tvheadend: účet nemá potřebné oprávnění.',
            404: 'Tvheadend: stanice, profil nebo rozhraní neexistuje.',
            503: 'Tvheadend: tuner nebo stream není dostupný.'}.get(status, 'Tvheadend: spojení nebo odpověď serveru selhala.')


class TvheadendClient(QObject):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.config = settings(config)
        self.user, self.password = credentials(self.config)
        self.network = QNetworkAccessManager(self)
        self.network.authenticationRequired.connect(self.authenticate)
        self.scopes = {}
        self.jobs = set()
        self.closed = False

    def authenticate(self, reply, auth):
        # QNAM implements Basic and Digest. Supply credentials once per reply.
        if reply.property('tvhAuthenticated') or not reply.url().toString().startswith(self.config['url']+'/'):
            return
        reply.setProperty('tvhAuthenticated', True)
        auth.setUser(self.user)
        auth.setPassword(self.password)

    def request(self, path, params=None, streaming=False):
        url = QUrl(self.config['url']+path)
        query = QUrlQuery()
        for key, value in (params or {}).items(): query.addQueryItem(key, str(value))
        url.setQuery(query)
        request = QNetworkRequest(url)
        request.setAttribute(QNetworkRequest.Attribute.RedirectPolicyAttribute,
                             QNetworkRequest.RedirectPolicy.ManualRedirectPolicy)
        request.setTransferTimeout(self.config['timeout'] * 1000)
        request.setRawHeader(b'Accept', b'video/mp2t' if streaming else b'application/json')
        reply = self.network.get(request)
        reply.setReadBufferSize(512 * 1024 if streaming else 4 * 1024 * 1024 + 1)
        return reply

    def cancel(self, scope):
        self.scopes[scope] = self.scopes.get(scope, 0) + 1
        for job in list(self.jobs):
            if job.scope == scope: job.cancel()
        return self.scopes[scope]

    def paged(self, scope, path, params, callback):
        generation = self.cancel(scope)
        entries = []
        last_rows = []
        def page(offset=0):
            if self.closed or self.scopes.get(scope) != generation: return
            def received(data, status):
                nonlocal last_rows
                if status:
                    callback(None, status); return
                rows = data.get('entries')
                if not isinstance(rows, list): callback(None, -1); return
                if rows and rows == last_rows:
                    callback(None, -1); return
                last_rows = rows
                entries.extend(rows)
                total = data.get('total', data.get('totalCount'))
                if len(entries) > 20000: callback(None, -1); return
                if type(total) is int and len(entries) < total:
                    if not rows: callback(None, -1); return
                    page(len(entries))
                elif total is None and len(rows) == 200:
                    page(len(entries))
                else: callback(entries, 0)
            ApiJob(self, scope, generation, path, {**params, 'start': offset, 'limit': 200}, received)
        page()

    def shutdown(self):
        self.closed = True
        for job in list(self.jobs): job.cancel()
        self.network.clearAccessCache()
        self.user = self.password = ''


class ApiJob(QObject):
    def __init__(self, client, scope, generation, path, params, callback):
        super().__init__(client)
        self.client, self.scope, self.generation = client, scope, generation
        self.path, self.params, self.callback = path, params, callback
        self.reply = None
        self.attempt = 0
        self.cancelled = False
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.send)
        self.deadline = QTimer(self)
        self.deadline.setSingleShot(True)
        self.deadline.timeout.connect(self.expire)
        client.jobs.add(self)
        self.send()

    def valid(self):
        return not self.cancelled and not self.client.closed and self.client.scopes.get(self.scope) == self.generation

    def send(self):
        if not self.valid(): return
        self.reply = self.client.request(self.path, self.params)
        self.reply.finished.connect(self.finished)
        self.reply.readyRead.connect(self.check_size)
        self.deadline.start(self.client.config['timeout'] * 1000)

    def check_size(self):
        if self.reply and self.reply.bytesAvailable() > 4 * 1024 * 1024:
            self.reply.abort()

    def expire(self):
        if self.reply: self.reply.abort()

    def finished(self):
        reply, self.reply = self.reply, None
        self.deadline.stop()
        status = reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        failed = reply.error() != QNetworkReply.NetworkError.NoError or not 200 <= status < 300
        raw = bytes(reply.readAll()) if not failed else b''
        reply.deleteLater()
        if not self.valid(): self.cancel(); return
        if failed and (not status or status >= 500) and self.attempt < self.client.config['retries']:
            self.attempt += 1
            self.timer.start(500 * 2 ** (self.attempt - 1)); return
        try:
            data = json.loads(raw) if len(raw) <= 4 * 1024 * 1024 else None
            if not isinstance(data, dict): raise ValueError
        except (ValueError, UnicodeError):
            data = None
        callback = self.callback
        self.cancel()
        callback(data, (status or -1) if failed else (0 if data is not None else -1))

    def cancel(self):
        self.cancelled = True
        self.timer.stop(); self.deadline.stop()
        if self.reply:
            reply, self.reply = self.reply, None
            reply.finished.disconnect(self.finished)
            reply.abort(); reply.deleteLater()
        self.client.jobs.discard(self)
        self.deleteLater()


class StreamRelay(QObject):
    """One connection/stream. Bounded Qt buffers; no disk cache or transcoding."""
    failed = Signal(int)
    LIMIT = 512 * 1024

    def __init__(self, client, parent=None):
        super().__init__(parent)
        self.client = client
        self.server = QTcpServer(self)
        self.server.newConnection.connect(self.accept)
        self.reply = self.socket = None
        self.token = ''
        self.header = bytearray()
        self.headers_sent = False
        self.pump_timer = QTimer(self)
        self.pump_timer.setInterval(10)
        self.pump_timer.timeout.connect(self.pump)

    def start(self, identifier):
        self.stop()
        self.identifier = channel_id(identifier)
        self.token = secrets.token_hex(24)
        if not self.server.listen(QHostAddress.SpecialAddress.LocalHost, 0):
            raise ValueError('TV: nelze připravit místní stream.')
        return 'http://127.0.0.1:'+str(self.server.serverPort())+'/'+self.token

    def accept(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            if self.socket is not None:
                socket.abort(); socket.deleteLater(); continue
            self.socket = socket
            socket.setReadBufferSize(8192)
            socket.readyRead.connect(lambda socket=socket:self.read_request(socket))
            self.socket_disconnected=lambda socket=socket:self.disconnected(socket)
            socket.disconnected.connect(self.socket_disconnected)
            QTimer.singleShot(5000, socket, lambda: self.reject_if_incomplete(socket))

    def reject_if_incomplete(self, socket):
        if self.socket is socket and not self.reply: self.stop()

    def read_request(self, socket=None):
        if socket is not None and socket is not self.socket:return
        if self.socket is None or self.reply: return
        self.header.extend(bytes(self.socket.readAll()))
        if len(self.header) > 8192: self.stop(); return
        if b'\r\n\r\n' not in self.header: return
        line = bytes(self.header).split(b'\r\n', 1)[0].split(b' ')
        if len(line) != 3 or line[0] != b'GET' or line[1] != ('/'+self.token).encode():
            self.stop(); return
        self.server.close()
        self.reply = self.client.request('/stream/channel/'+self.identifier,
                                         {'profile': self.client.config['profile']}, streaming=True)
        reply=self.reply
        self.reply_data=lambda reply=reply:self.pump(reply)
        self.reply_finished=lambda reply=reply:self.finished(reply)
        reply.metaDataChanged.connect(self.reply_data)
        reply.readyRead.connect(self.reply_data)
        reply.finished.connect(self.reply_finished)
        self.pump_timer.start()
        self.pump()

    def pump(self, reply=None):
        if reply is not None and reply is not self.reply:return
        if not self.reply or not self.socket: return
        status = self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or 0
        if not self.headers_sent:
            if status in (0, 401): return  # Authentication may still be in progress.
            if status != 200: self.fail(status); return
            self.socket.write(b'HTTP/1.1 200 OK\r\nContent-Type: video/mp2t\r\nConnection: close\r\n\r\n')
            self.headers_sent = True
        available = self.LIMIT - self.socket.bytesToWrite()
        if available > 0 and self.reply.bytesAvailable():
            self.socket.write(self.reply.read(min(available, 65536)))

    def finished(self, reply=None):
        if reply is not None and reply is not self.reply:return
        if self.reply:
            status = self.reply.attribute(QNetworkRequest.Attribute.HttpStatusCodeAttribute) or -1
            self.fail(status if status != 200 else -1)

    def disconnected(self, socket=None):
        if socket is not None and socket is not self.socket:return
        self.stop()

    def fail(self, status):
        self.stop()
        self.failed.emit(status)

    def stop(self):
        self.pump_timer.stop(); self.server.close()
        if self.reply:
            reply, self.reply = self.reply, None
            reply.finished.disconnect(self.reply_finished)
            reply.abort(); reply.deleteLater()
        if self.socket:
            socket, self.socket = self.socket, None
            socket.disconnected.disconnect(self.socket_disconnected)
            socket.abort(); socket.deleteLater()
        self.header.clear(); self.headers_sent = False
        self.token = ''
