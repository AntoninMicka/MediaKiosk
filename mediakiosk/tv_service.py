"""Tvheadend source controller for the existing Live TV page and selection model."""
import time
from PySide6.QtCore import QObject, QTimer
from .tvheadend import TvheadendClient, StreamRelay, error_text
from .tvh_config import parse_channels, parse_events
from .playback import PlaybackHandoff


class TvService(QObject):
    def __init__(self, page, config, player, prepare=None):
        super().__init__(page)
        self.page, self.player = page, player
        self.client = TvheadendClient(config, self)
        self.relay = StreamRelay(self.client, self)
        self.relay.failed.connect(lambda status: self.fail(error_text(status), status not in (401,403,404)))
        cfg = self.client.config
        self.player.timeout = cfg['timeout']
        self.handoff = PlaybackHandoff(cfg['mpdHost'], cfg['mpdPort'], self)
        self.prepare = prepare or (lambda done: done())
        self.active = False
        self.closed = False
        self.ready = False
        self.acquired_output = False
        self.selected = None
        self.wanted = False
        self.generation = 0
        self.attempts = 0
        self.last_position = None
        self.last_progress = 0
        self.last_video = None
        self.has_video = False
        self.last_video_progress = 0
        self.loading_since = 0
        self.player.ready.connect(self.player_ready)
        self.player.failed.connect(self.player_failed)
        self.player.progress.connect(self.progress)
        self.page.selection.channelRequested.connect(self.tune)
        self.page.selection.reloadRequested.connect(self.refresh)
        self.page.selection.stopRequested.connect(self.stop)
        self.page.selection.playRequested.connect(self.play_selected)
        self.retry = QTimer(self); self.retry.setSingleShot(True); self.retry.timeout.connect(self.begin)
        self.watchdog = QTimer(self); self.watchdog.setInterval(1000); self.watchdog.timeout.connect(self.check_progress)
        self.metadata = QTimer(self); self.metadata.setInterval(60000); self.metadata.timeout.connect(self.refresh)
        self.metadata.start()
        self.watchdog.start()

    def status(self, text, state=None):
        if state: self.page.selection.state = state
        self.page.selection.status = text
        self.page.selection.changed.emit()
        self.page.show_status(text, self.page.selection.state != 'playing')

    def player_ready(self):
        self.ready = True
        self.player_error = None
        if self.active and self.wanted and self.acquired_output: self.begin()

    def player_failed(self, text):
        if getattr(self.player, 'broken', False):
            self.ready = False
            self.player_error = text
        if self.wanted: self.fail(text, self.ready)
        else: self.status(text, 'error')

    def activate(self):
        if self.closed: return
        self.active = True
        self.refresh()

    def deactivate(self):
        self.active = False
        self.stop()
        for scope in ('channels', 'epg', 'now', 'profiles'): self.client.cancel(scope)

    def refresh(self):
        if not self.active or self.closed: return
        if self.page.selection.state not in ('playing', 'loading'):
            self.status('Načítám stanice z Tvheadendu…')
        self.client.paged('channels', '/api/channel/grid', {}, self.channels)

    def channels(self, entries, status):
        if not self.active: return
        if status == 403:
            self.client.paged('channels', '/api/channel/list', {}, self.channel_list)
            return
        self.channel_list(entries, status)

    def channel_list(self, entries, status):
        if status:
            self.status(error_text(status)); return
        channels = parse_channels(entries)
        old = {channel['id']:channel for channel in self.page.selection.channels}
        for channel in channels:
            channel['events'] = old.get(channel['id'], {}).get('events', [])
        self.page.selection.set_channels(channels)
        if self.selected and not any(c['id'] == self.selected for c in channels):
            self.stop(); self.status('Stanice byla odstraněna nebo zakázána.', 'error')
        if not channels:
            self.status('Tvheadend nevrátil žádné dostupné stanice.'); return
        if self.page.selection.state not in ('playing', 'loading', 'error'):
            self.status('Vyber stanici a stiskni Přehrát.', 'stopped')
        self.load_epg()
        self.client.paged('now', '/api/epg/events/grid', {'mode':'now'}, self.now_events)

    def now_events(self, entries, status):
        if status: return  # Empty/unavailable EPG must never stop playback.
        events = parse_events(entries)
        for channel in self.page.selection.channels:
            current = next((e for e in events if e['channelId'] == channel['id']), None)
            channel['now'] = current['title'] if current else '—'
        self.page.selection.changed.emit()

    def load_epg(self):
        model = self.page.selection
        if model.index < 0: return
        identifier = model.channels[model.index]['id']
        def received(entries, status):
            channel = next((c for c in model.channels if c['id'] == identifier), None)
            if channel is None: return
            events = [] if status else parse_events(entries, identifier)
            channel['events'] = events
            now = time.time()
            current = next((e for e in events if e['start'] <= now < e['stop']), None)
            following = next((e for e in events if e['start'] > now), None)
            channel['now'] = current['title'] if current else '—'
            channel['next'] = following['title'] if following else '—'
            if status: channel['description'] = 'EPG není dostupné. '+error_text(status)
            else: channel['description'] = ''
            model.changed.emit()
        self.client.paged('epg', '/api/epg/events/grid', {'channel':identifier, 'sort':'start'}, received)

    def play_selected(self):
        if self.page.selection.index >= 0:
            self.tune(self.page.selection.channels[self.page.selection.index]['id'])

    def tune(self, identifier):
        if not self.active or self.closed: return
        self.stop()
        if getattr(self, 'player_error', None):
            self.status(self.player_error, 'error'); return
        self.selected = identifier
        self.wanted = True
        self.attempts = 0
        self.load_epg()
        self.status('Připravuji živý stream…', 'loading')
        self.client.paged('profiles', '/api/profile/list', {}, self.profiles)

    def profiles(self, entries, status):
        if not self.wanted: return
        if not status and entries:
            names = {str(item.get(key, '')) for item in entries if isinstance(item, dict) for key in ('key', 'val', 'name')}
            if self.client.config['profile'] not in names:
                self.fail('Tvheadend: vybraný streamovací profil není dostupný.', False); return
        elif status not in (0, 403, 404):
            self.fail(error_text(status), status != 401); return
        # Profile listing can be denied to a streaming account. The stream is authoritative.
        generation = self.generation
        def prepared():
            if generation != self.generation or not self.wanted: return
            self.handoff.acquire(lambda error: self.acquired(error, generation))
        self.prepare(prepared)

    def acquired(self, error, generation):
        if generation != self.generation or not self.wanted: return
        if error: self.fail(error, False); return
        self.acquired_output = True
        if self.ready: self.begin()

    def begin(self):
        if not self.active or not self.wanted or not self.ready: return
        self.relay.stop(); self.player.stop()
        try: self.player.play(self.relay.start(self.selected))
        except (ValueError, RuntimeError):
            self.fail('TV: nelze spustit živý stream.'); return
        self.loading_since = self.last_progress = self.last_video_progress = time.monotonic()
        self.last_position = self.last_video = None
        self.status('Načítám živý stream, čekám na dekódovatelný snímek…', 'loading')

    def progress(self, position, has_video, video_frame=None):
        if not self.wanted: return
        now = time.monotonic()
        if position != self.last_position:
            self.last_position = position; self.last_progress = now
        if video_frame is not None and video_frame != self.last_video:
            self.last_video = video_frame; self.last_video_progress = now
        self.has_video = has_video
        text = 'Živá TV' if has_video else 'Živé rádio / zvuk'
        if (self.page.selection.state != 'playing' or self.page.selection.status != text) and (not has_video or video_frame is not None):
            self.status(text, 'playing')

    def check_progress(self):
        if not self.active or not self.wanted or self.page.selection.state not in ('playing', 'loading'): return
        now = time.monotonic()
        limit = max(15, self.client.config['timeout'] * 2)
        if self.loading_since and (now-self.last_progress > limit or
                (getattr(self, 'has_video', False) and now-self.last_video_progress > limit)):
            self.fail('TV: stream nebo signál se zastavil. Obnovuji spojení…')

    def fail(self, text, retry=True):
        if self.closed or not self.wanted: return
        self.relay.stop(); self.player.stop()
        self.loading_since = 0
        self.status(text, 'error')
        if retry and self.attempts < self.client.config['retries']:
            self.attempts += 1
            self.retry.start(1000 * 2 ** (self.attempts-1))
        else:
            self.wanted = False

    def stop(self):
        self.generation += 1
        self.wanted = False
        self.acquired_output = False
        self.retry.stop(); self.handoff.cancel()
        self.client.cancel('profiles')
        self.relay.stop(); self.player.stop()
        self.loading_since = 0
        self.status('Přehrávání zastaveno.', 'stopped')

    def shutdown(self):
        self.stop(); self.closed = True
        self.metadata.stop(); self.watchdog.stop()
        self.client.shutdown(); self.player.shutdown()
