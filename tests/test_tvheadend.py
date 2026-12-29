"""Local HTTP fixtures only: API pagination, auth, cancellation, relay and TV lifecycle."""
import base64
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit, parse_qs
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QEventLoop, QTimer, Signal, QUrl
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import QApplication, QWidget
from mediakiosk.tvh_config import settings, credentials, parse_channels, parse_events
from mediakiosk.tvheadend import TvheadendClient, StreamRelay, error_text
from mediakiosk.live_tv import LiveTvPage
from mediakiosk.routing import native_audio_device

A, B = 'a'*32, 'b'*32


def sockets_available():
    try:
        with socket.socket() as sock: sock.bind(('127.0.0.1',0))
        return True
    except OSError: return False


@contextmanager
def server(route, auth=None):
    calls = []
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        def log_message(self, *args): pass
        def reply(self, body, status=200, headers=None):
            body = body if isinstance(body,bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header('Content-Length',str(len(body)))
            for k,v in (headers or {}).items(): self.send_header(k,v)
            self.end_headers()
            try: self.wfile.write(body)
            except (BrokenPipeError,ConnectionResetError): pass
        def do_GET(self):
            calls.append(self.path)
            header = self.headers.get('Authorization','')
            if auth == 'basic' and header != 'Basic '+base64.b64encode(b'kiosk-test:not-a-real-password').decode():
                self.reply({},401,{'WWW-Authenticate':'Basic realm="tvh"'}); return
            if auth == 'digest':
                values = {}
                for match in re.finditer(r'(\w+)=(?:"([^"]*)"|([^, ]+))', header):
                    values[match[1]] = match[2] if match[2] is not None else match[3]
                h=lambda text: hashlib.md5(text.encode()).hexdigest()
                expected = h(h('kiosk-test:tvh:not-a-real-password')+':nonce:'+values.get('nc','')+':'+values.get('cnonce','')+':auth:'+h('GET:'+self.path))
                if not header.startswith('Digest ') or values.get('response') != expected:
                    self.reply({},401,{'WWW-Authenticate':'Digest realm="tvh", nonce="nonce", qop="auth", algorithm=MD5'}); return
            route(self)
    httpd=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    httpd.daemon_threads=True
    thread=threading.Thread(target=httpd.serve_forever,daemon=True);thread.start()
    try: yield 'http://127.0.0.1:'+str(httpd.server_port),calls
    finally: httpd.shutdown();httpd.server_close();thread.join(timeout=2)


class ConfigParsingTests(unittest.TestCase):
    def test_old_config_defaults_and_transport_validation(self):
        self.assertEqual(settings()['profile'],'pass')
        self.assertEqual(settings({'url':'https://tv.example:9981'})['url'],'https://tv.example:9981')
        for url in ('http://tv.example:9981','http://name:secret@localhost:9981','http://localhost:9981/?password=x','file:///tmp/x','http://localhost:999999','http://localhost:9981/path'):
            with self.subTest(url=url),self.assertRaises(ValueError): settings({'url':url})
        for cfg in ({'password':'dummy'},{'timeout':0},{'retries':10},{'credentialsFile':'relative'},{'mpdPort':0}):
            with self.assertRaises(ValueError): settings(cfg)

    def test_private_credentials_and_safe_errors(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'tvh.json';path.write_text('{"username":"kiosk-test","password":"not-a-real-password"}');path.chmod(0o600)
            self.assertEqual(credentials({'credentialsFile':str(path)})[0],'kiosk-test')
            path.chmod(0o644)
            with self.assertRaises(ValueError) as raised: credentials({'credentialsFile':str(path)})
            self.assertNotIn('not-a-real-password',str(raised.exception))
            path.chmod(0o600);link=Path(d)/'link';link.symlink_to(path)
            with self.assertRaises(ValueError):credentials({'credentialsFile':str(link)})
        self.assertNotIn('password',error_text(401))

    def test_channel_uuid_order_disabled_and_missing_metadata(self):
        channels=parse_channels([{'uuid':A,'name':'TV','number':'4.1'}, {'key':B,'val':'Rádio'},
                                 {'uuid':'c'*32,'name':'Disabled','enabled':False}, {'key':'d'*32,'val':'{disabled}'},
                                 {'uuid':'invalid','name':'bad'}, None])
        self.assertEqual([c['id'] for c in channels],[A,B])
        self.assertEqual(parse_channels([]),[])
        self.assertEqual(channels[1]['events'],[])

    def test_epg_missing_invalid_and_wrong_uuid(self):
        events=parse_events([{'eventId':1,'channelUuid':A,'start':100,'stop':200,'title':'Pořad'},
                             {'eventId':2,'channelUuid':B,'start':100,'stop':200},
                             {'channelUuid':A,'start':float('nan'),'stop':300},
                             {'channelUuid':A,'start':200,'stop':100}, {}], A)
        self.assertEqual(len(events),1)
        self.assertEqual(events[0]['title'],'Pořad')
        self.assertEqual(parse_events([]),[])
        self.assertEqual(parse_events([{'channelUuid':[],'eventId':{},'start':100,'stop':200}]),[])
        self.assertEqual(len(parse_events([{'channelUuid':A,'eventId':{},'start':100,'stop':200}])),1)

    def test_native_audio_adapts_existing_route(self):
        self.assertEqual(native_audio_device({'card':'DAC','playbackDevice':'plughw:CARD=DAC,DEV=0'},{}), 'alsa/plughw:CARD=DAC,DEV=0')
        self.assertEqual(native_audio_device({'pulseSink':'hdmi'},{}),'pulse/hdmi')
        self.assertEqual(native_audio_device({}, {'PULSE_SINK':'selected'}),'pulse/selected')


class QtTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app=QApplication.instance() or QApplication([])

    def until(self, condition, timeout=3000):
        loop=QEventLoop();tick=QTimer();tick.setInterval(10)
        tick.timeout.connect(lambda:loop.quit() if condition() else None)
        tick.start();QTimer.singleShot(timeout,loop.quit)
        if not condition():loop.exec()
        tick.stop()
        self.assertTrue(condition(),'asynchronous operation timed out')

    def client(self,url,**options):
        client=TvheadendClient({'url':url,'retries':0,**options})
        self.addCleanup(client.shutdown)
        return client


@unittest.skipUnless(sockets_available(),'loopback sockets unavailable')
class NetworkTests(QtTest):
    def test_basic_and_digest_auth_pagination(self):
        for auth in ('basic','digest'):
            def route(request):
                start=int(parse_qs(urlsplit(request.path).query)['start'][0])
                request.reply({'entries':[{'uuid':f'{i:032x}','name':str(i)} for i in range(start,min(205,start+200))],'total':205})
            with self.subTest(auth=auth),server(route,auth) as (url,calls),patch.dict(os.environ,{'MEDIAKIOSK_TVH_USERNAME':'kiosk-test','MEDIAKIOSK_TVH_PASSWORD':'not-a-real-password'}):
                client=self.client(url);results=[]
                client.paged('channels','/api/channel/grid',{},lambda *args:results.append(args))
                self.until(lambda:bool(results))
                self.assertEqual(results[0][1],0)
                self.assertEqual(len(results[0][0]),205)
                self.assertTrue(any('start=200' in path for path in calls))
                self.assertTrue(all('not-a-real-password' not in path and 'kiosk-test' not in path for path in calls))
                client.shutdown()

    def test_read_only_channel_diagnostics_compares_list_and_grid_without_stream(self):
        from mediakiosk.tv_diagnostics import channel_report
        def route(r):
            path=urlsplit(r.path).path
            if path=='/api/channel/list':r.reply({'entries':[{'key':A,'val':'Stanice A'},{'key':B,'val':'Stanice B'}]})
            elif path=='/api/channel/grid':r.reply({'entries':[{'uuid':A,'name':'Stanice A','number':1}]})
            else:self.fail('Unexpected endpoint '+path)
        with server(route,'basic') as (url,calls),patch.dict(os.environ,{'MEDIAKIOSK_TVH_USERNAME':'kiosk-test','MEDIAKIOSK_TVH_PASSWORD':'not-a-real-password'}):
            report=channel_report({'url':url,'retries':0},timeout_ms=3000)
        self.assertEqual(report['only_in_list'],[B])
        self.assertEqual(report['only_in_grid'],[])
        self.assertEqual(report['apis']['list']['records'],2)
        self.assertEqual(report['apis']['grid']['records'],1)
        self.assertTrue(all('/api/channel/' in path for path in calls))
        self.assertNotIn('not-a-real-password',json.dumps(report))
        self.assertNotIn('kiosk-test',json.dumps(report))

    def test_diagnostics_permission_failure_is_unknown_not_empty_multiplex(self):
        from mediakiosk.tv_diagnostics import channel_report
        def route(r):
            if urlsplit(r.path).path=='/api/channel/grid':r.reply({},403)
            else:r.reply({'entries':[{'key':A,'val':'Stanice A'}]})
        with server(route) as (url,calls):report=channel_report({'url':url,'retries':0},timeout_ms=3000)
        self.assertEqual(report['apis']['grid']['status'],'unavailable')
        self.assertIsNone(report['apis']['grid']['records'])
        self.assertIsNone(report['only_in_list'])
        self.assertEqual(report['apis']['list']['records'],1)

    def test_cancel_stale_epg_reply(self):
        def route(request):
            identifier=parse_qs(urlsplit(request.path).query)['channel'][0]
            if identifier==A:time.sleep(.2)
            request.reply({'entries':[{'channelUuid':identifier,'start':100,'stop':200}]})
        with server(route) as (url,calls):
            client=self.client(url);results=[]
            client.paged('epg','/api/epg/events/grid',{'channel':A},lambda *args:results.append(('old',args)))
            client.paged('epg','/api/epg/events/grid',{'channel':B},lambda *args:results.append(('new',args)))
            self.until(lambda:bool(results))
            self.assertEqual([r[0] for r in results],['new'])
            self.assertEqual(results[0][1][0][0]['channelUuid'],B)

    def test_errors_redirect_invalid_json_and_bounded_retry(self):
        for status in (401,403,404,302,503,200):
            with self.subTest(status=status),server(lambda r:r.reply(b'not JSON',status,{'Location':'http://127.0.0.1:1/leak'})) as (url,calls):
                client=self.client(url,retries=1);results=[]
                client.paged('channels','/api/channel/grid',{},lambda *args:results.append(args))
                self.until(lambda:bool(results))
                self.assertIsNone(results[0][0])
                self.assertEqual(results[0][1],-1 if status==200 else status)
                self.assertEqual(len(calls),2 if status==503 else 1)
                client.shutdown()

    def test_deadline_and_ui_remains_responsive(self):
        def route(r):time.sleep(2.4);r.reply({'entries':[]})
        with server(route) as (url,calls):
            client=self.client(url,timeout=2);results=[];ticks=[]
            timer=QTimer();timer.setInterval(30);timer.timeout.connect(lambda:ticks.append(1));timer.start()
            client.paged('channels','/api/channel/grid',{},lambda *args:results.append(args))
            self.until(lambda:bool(results),3500);timer.stop()
            self.assertLess(results[0][1],0)
            self.assertGreater(len(ticks),20)

    def test_stream_auth_relay_and_stop_closes_upstream(self):
        closed=threading.Event()
        def route(r):
            r.send_response(200);r.send_header('Content-Type','video/mp2t');r.end_headers()
            try:
                for _ in range(400):r.wfile.write(b'\x47'+b'\0'*187);r.wfile.flush();time.sleep(.005)
            except (BrokenPipeError,ConnectionResetError):pass
            finally:closed.set()
        with server(route,'digest') as (url,calls),patch.dict(os.environ,{'MEDIAKIOSK_TVH_USERNAME':'kiosk-test','MEDIAKIOSK_TVH_PASSWORD':'not-a-real-password'}):
            client=self.client(url);relay=StreamRelay(client);self.addCleanup(relay.stop)
            local=relay.start(A)
            self.assertNotIn('not-a-real-password',local)
            network=QNetworkAccessManager();reply=network.get(QNetworkRequest(QUrl(local)))
            self.until(lambda:reply.bytesAvailable()>=188)
            self.assertEqual(bytes(reply.read(1)),b'\x47')
            self.assertLessEqual(relay.socket.bytesToWrite(),relay.LIMIT)
            relay.stop();reply.abort();reply.deleteLater()
            self.until(closed.is_set)
            self.assertTrue(any('/stream/channel/'+A in path for path in calls))
            self.assertIsNone(relay.reply)


class FakePlayer(QWidget):
    ready=Signal();failed=Signal(str);progress=Signal(float,bool,object)
    def __init__(self,audio,parent=None):super().__init__(parent);self.urls=[];self.stops=0
    def play(self,url):self.urls.append(url)
    def stop(self):self.stops+=1
    def shutdown(self):self.stop()


@unittest.skipUnless(sockets_available(),'loopback sockets unavailable')
class ServiceTests(QtTest):
    def test_tune_handoff_progress_error_radio_and_leave(self):
        def route(r):
            path=urlsplit(r.path).path
            data=([{'uuid':A,'name':'TV'},{'uuid':B,'name':'Rádio'}] if path=='/api/channel/grid' else
                  [{'key':'pass','val':'pass'}] if path=='/api/profile/list' else [])
            r.reply({'entries':data})
        with server(route) as (url,calls):
            page=LiveTvPage({'id':'tv'});self.addCleanup(page.close)
            page.connect_backend({'url':url,'retries':1},{},player_factory=FakePlayer)
            service=page.service;self.addCleanup(service.shutdown)
            acquired=[]
            service.handoff.acquire=lambda callback:acquired.append(callback)
            page.activate();service.player.ready.emit()
            self.until(lambda:len(page.selection.channels)==2)
            page.selection.select(0)
            self.until(lambda:len(acquired)==1)
            self.assertEqual(service.player.urls,[]) # No stream before MPD has stopped.
            page.selection.select(1)
            self.until(lambda:len(acquired)==2)
            acquired[0]('')
            self.assertEqual(service.player.urls,[]) # Previous channel cannot start later.
            acquired[1]('')
            self.assertEqual(len(service.player.urls),1)
            self.assertEqual(page.selection.state,'loading')
            service.player.progress.emit(1.0,False,None)
            self.assertEqual(page.selection.state,'playing') # audio-only needs no video frame
            service.fail('Výpadek')
            self.assertEqual(page.selection.state,'error')
            self.assertTrue(service.retry.isActive())
            page.deactivate()
            self.assertFalse(service.retry.isActive())
            self.assertFalse(service.wanted)
            self.assertIsNone(service.relay.reply)

    def test_missing_profile_and_removed_channel_stop(self):
        def route(r):r.reply({'entries':[{'key':'other','val':'other'}]})
        with server(route) as (url,calls):
            page=LiveTvPage({'id':'tv'});self.addCleanup(page.close)
            page.connect_backend({'url':url},{},player_factory=FakePlayer)
            service=page.service;self.addCleanup(service.shutdown);service.active=True
            page.selection.set_channels([{'id':A,'name':'TV'}])
            service.player.ready.emit();service.tune(A)
            self.until(lambda:page.selection.state=='error')
            self.assertEqual(service.player.urls,[])
            self.assertIn('profil',page.selection.status)
            service.selected=A;service.channel_list([],0)
            self.assertFalse(service.wanted)
            self.assertEqual(page.selection.channels,[])


@unittest.skipUnless(sockets_available(),'loopback sockets unavailable')
class HandoffTests(QtTest):
    def test_mpd_auth_stop_and_no_automatic_resume(self):
        import socketserver
        from mediakiosk.playback import PlaybackHandoff
        commands=[]
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(b'OK MPD 0.23.0\n');self.wfile.flush()
                for line in self.rfile:
                    commands.append(line.strip())
                    self.wfile.write(b'OK\n');self.wfile.flush()
        class Server(socketserver.ThreadingTCPServer):
            allow_reuse_address=True
            daemon_threads=True
        with Server(('127.0.0.1',0),Handler) as backend:
            thread=threading.Thread(target=backend.serve_forever,daemon=True);thread.start()
            handoff=PlaybackHandoff('127.0.0.1',backend.server_address[1]);self.addCleanup(handoff.cancel)
            result=[]
            with patch.dict(os.environ,{'MEDIAKIOSK_MPD_PASSWORD':'dummy-test-password'}):
                handoff.acquire(result.append)
                self.until(lambda:bool(result))
            self.assertEqual(result,[''])
            self.assertEqual(commands,[b'password "dummy-test-password"',b'stop'])
            handoff.cancel()
            self.assertFalse(any(c.startswith(b'play') for c in commands))
            backend.shutdown();thread.join(timeout=2)

    def test_mpd_denies_stop_without_exposing_response(self):
        import socketserver
        from mediakiosk.playback import PlaybackHandoff
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                self.wfile.write(b'OK MPD 0.23.0\n');self.wfile.flush()
                self.rfile.readline()
                self.wfile.write(b'ACK [4@0] {stop} sensitive server text\n');self.wfile.flush()
        with socketserver.TCPServer(('127.0.0.1',0),Handler) as backend:
            thread=threading.Thread(target=backend.serve_forever,daemon=True);thread.start()
            handoff=PlaybackHandoff('127.0.0.1',backend.server_address[1]);result=[]
            handoff.acquire(result.append);self.until(lambda:bool(result))
            self.assertNotIn('sensitive',result[0]);self.assertIn('oprávnění',result[0])
            handoff.cancel();backend.shutdown();thread.join(timeout=2)


class ServiceStateTests(QtTest):
    def test_video_watchdog_retry_limit_and_explicit_stop(self):
        page=LiveTvPage({'id':'tv'});self.addCleanup(page.close)
        page.connect_backend({'retries':1},{},player_factory=FakePlayer)
        service=page.service;self.addCleanup(service.shutdown)
        service.active=True;service.ready=True;service.wanted=True;service.selected=A
        service.loading_since=service.last_video_progress=100
        service.last_progress=115 # audio advances but the video has frozen
        service.has_video=True;page.selection.state='playing'
        with patch('mediakiosk.tv_service.time.monotonic',return_value=117):service.check_progress()
        self.assertEqual(page.selection.state,'error')
        self.assertTrue(service.retry.isActive())
        service.retry.stop();service.fail('Další výpadek')
        self.assertFalse(service.wanted)
        self.assertFalse(service.retry.isActive())
        self.assertEqual(service.attempts,1)
        service.stop()
        self.assertEqual(page.selection.state,'stopped')

    def test_failed_player_initialization_is_visible_and_cannot_wait_forever(self):
        page=LiveTvPage({'id':'tv'});self.addCleanup(page.close)
        page.connect_backend({},{},player_factory=FakePlayer)
        service=page.service;self.addCleanup(service.shutdown);service.active=True
        service.player.broken=True;service.player.failed.emit('OpenGL selhalo')
        self.assertEqual(page.selection.state,'error')
        self.assertFalse(service.ready)
        page.selection.set_channels([{'id':A,'name':'TV'}]);service.tune(A)
        self.assertFalse(service.wanted)
        self.assertEqual(page.selection.status,'OpenGL selhalo')
