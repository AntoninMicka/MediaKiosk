"""libmpv OpenGL surface inside the existing LiveTvPage/widget hierarchy."""
from PySide6.QtCore import QTimer, Signal, Qt
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from .mpv_core import MpvCore
from .gl_context import render_proc_address, context_summary, renderer_name, pi_fence_workaround
import logging
import os
import time
import resource
from .routing import native_audio_device


class MpvVideo(QOpenGLWidget):
    ready = Signal()
    failed = Signal(str)
    progress = Signal(float, bool, object)

    def __init__(self, audio, parent=None):
        super().__init__(parent)
        self.audio = dict(audio)
        self.timeout = 8
        self.core = None
        self.active_url = None
        self.load_ticket = None
        self.video_frames = 0
        self.next_fd_log = 0
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.timer = QTimer(self)
        self.timer.setInterval(10)
        self.timer.timeout.connect(self.tick)
        self.timer.start()
        self.broken = False

    def initializeGL(self):
        # Qt can recreate the context when reparenting to/from the existing TV window.
        context = self.context()
        phase = 'inicializace jádra libmpv'
        try:
            if context is None or not context.isValid():
                raise RuntimeError('Qt nevytvořilo platný OpenGL kontext.')
            renderer = renderer_name(context)
            avoid_fences = pi_fence_workaround(context, renderer)
            logging.getLogger(__name__).info('TV: %s, renderer=%s, ochrana proti úniku GL fences=%s',
                                             context_summary(context), renderer, avoid_fences)
            if self.core is None:
                self.core = MpvCore(native_audio_device(self.audio), timeout=self.timeout, gl_finish=avoid_fences)
            phase = 'vytvoření OpenGL render kontextu'
            self.core.create_gl(lambda name: render_proc_address(context, name, avoid_fences))
            context.aboutToBeDestroyed.connect(self.release_gl, Qt.ConnectionType.DirectConnection)
            self.broken = False
            self.ready.emit()
        except (RuntimeError, OSError, TypeError, AttributeError) as error:
            self.broken = True
            # RuntimeError is our bounded diagnostic, OSError/Qt errors may contain arbitrary text.
            detail = str(error) if isinstance(error, RuntimeError) else type(error).__name__
            message = 'TV: '+phase+' selhala; '+context_summary(context)+': '+detail
            logging.getLogger(__name__).error(message)
            self.failed.emit(message)

    def release_gl(self):
        if self.core:
            self.makeCurrent()
            self.core.free_gl()
            self.doneCurrent()

    def paintGL(self):
        if self.core and self.core.render_context.value and not self.broken:
            try:
                ratio = self.devicePixelRatioF()
                fresh = self.core.render(self.defaultFramebufferObject(), max(1, round(self.width()*ratio)), max(1, round(self.height()*ratio)))
                if fresh: self.video_frames += 1
            except RuntimeError:
                self.broken = True
                self.failed.emit('TV: vykreslování obrazu selhalo.')

    def tick(self):
        if not self.core or self.broken: return
        if self.active_url and time.monotonic() >= self.next_fd_log:
            self.next_fd_log = time.monotonic()+30
            try:
                count = len(os.listdir('/proc/self/fd'))
                logging.getLogger(__name__).info('TV: otevřené deskriptory=%s, limit=%s',
                                                 count, resource.getrlimit(resource.RLIMIT_NOFILE)[0])
            except OSError as error:
                logging.getLogger(__name__).warning('TV: počet deskriptorů nelze přečíst, errno=%s', error.errno)
        events = self.core.events()
        if self.active_url and any(event == 5 and error < 0 and ticket == self.load_ticket for event, error, ticket in events):
            self.failed.emit('TV: přehrávač odmítl stream.'); return
        if self.active_url and self.core.text('path') == self.active_url:
            position = self.core.number('time-pos')
            if position is not None:
                has_video = self.core.number('video-params/w') is not None or self.core.text('vid') not in (None, 'no', 'auto')
                self.progress.emit(position, has_video, self.video_frames or None)
        if self.core.render_context.value and self.core.lib.mpv_render_context_update(self.core.render_context) & 1:
            self.update()

    def play(self, url):
        if not self.core or not self.core.render_context.value:
            raise RuntimeError('TV: přehrávač ještě není připraven.')
        self.active_url = url
        self.video_frames = 0
        self.load_ticket = self.core.command('loadfile', url, 'replace')

    def stop(self):
        self.active_url = None
        self.load_ticket = None
        if self.core: self.core.command('stop')
        self.update()

    def shutdown(self):
        self.timer.stop()
        if self.core:
            self.release_gl()
            self.core.close(); self.core = None
