"""Foreground Qt keyboard profile; never reads or grabs Linux input devices."""
from PySide6.QtCore import QObject, QEvent, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QKeyEvent
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from .remote_profile import DEFAULT_BINDINGS, NATIVE, validate_profile


class RemoteInputRouter(QObject):
    def __init__(self, owner, dispatch, config=None, native_dispatch=None):
        super().__init__(owner)
        self.owner = owner
        self.dispatch = dispatch
        self.native_dispatch = native_dispatch
        self.held = set()
        self.injected_events = {}
        self.cec_held = set()
        self.last_action = None
        self.configure(config or {})
        # Keep Python filters off internal Qt Quick objects. A process-wide
        # filter makes PySide wrap QQuickItems even for unrelated hover events;
        # the GX10 startup cores crashed in that wrapper conversion.
        self.attach_timer = QTimer(self)
        self.attach_timer.setSingleShot(True)
        self.attach_timer.timeout.connect(self.attach_widgets)
        self.attach_widgets()
        QApplication.instance().applicationStateChanged.connect(self.application_state_changed)

    def application_state_changed(self, state):
        if state != Qt.ApplicationState.ApplicationActive:
            self.held.clear();self.cec_held.clear()

    def attach_widgets(self):
        for root in (self.owner, getattr(self.owner, 'tv', None)):
            if root is not None:
                root.installEventFilter(self)
                for widget in root.findChildren(QWidget):
                    widget.installEventFilter(self)

    def stop(self):
        self.enabled = False
        self.held.clear();self.cec_held.clear()
        self.attach_timer.stop()
        for root in (self.owner, getattr(self.owner, 'tv', None)):
            if root is not None:
                root.removeEventFilter(self)
                for widget in root.findChildren(QWidget):
                    widget.removeEventFilter(self)
        QApplication.instance().applicationStateChanged.disconnect(self.application_state_changed)

    def configure(self, config):
        validate_profile(config)
        self.enabled = config.get('enabled', True)
        bindings = dict(DEFAULT_BINDINGS)
        bindings.update(config.get('bindings', {}))
        self.bindings = {int(getattr(Qt.Key, 'Key_' + key)): action for key, action in bindings.items()}
        self.held.clear()

    def inject(self, action, repeat=False):
        """Route CEC to TV commands; preserve native keys inside owned dialogs.

        Generic owners without a TV router receive complete press/release pairs.
        Only foreground windows owned by this application accept CEC actions.
        """
        keys={'up':'Up','down':'Down','left':'Left','right':'Right','activate':'Return',
              'home':'Home','back':'Escape','context_menu':'Menu','play_pause':'F1','stop':'F2',
              'channel_up':'ChannelUp','channel_down':'ChannelDown','volume_up':'VolumeUp',
              'volume_down':'VolumeDown','mute':'VolumeMute'}
        if action not in keys:return False
        active=QApplication.activePopupWidget() or QApplication.activeModalWidget() or QApplication.activeWindow()
        if active is None:return False
        roots=(self.owner,getattr(self.owner,'tv',None))
        def owned(widget):
            while widget is not None:
                if any(widget is root for root in roots):return True
                widget=widget.parentWidget()
            return False
        if not owned(active):return False
        # TV CEC keys use the same TV-only commands as DOBE. Routing through
        # local Qt focus made arrows depend on which app was currently visible.
        tv_dispatch=getattr(self.owner,'tv_remote_key',None)
        if tv_dispatch and not (QApplication.activeModalWidget() or QApplication.activePopupWidget()):
            if repeat and action not in ('up','down','left','right','volume_up','volume_down','channel_up','channel_down'):
                return True
            self.last_action=action
            tv_dispatch(action)
            return True
        target=QApplication.focusWidget() or active
        # A foreign widget cannot receive a synthetic event through stale focus.
        if not owned(target):return False
        key=int(getattr(Qt.Key,'Key_'+keys[action]))
        from shiboken6 import isValid
        # Associate overrides with each event, not global state: clicking Settings
        # can enter a nested dialog event loop while this press is still on stack.
        try:
            for kind in (QEvent.Type.KeyPress,QEvent.Type.KeyRelease):
                if not isValid(target):break
                event=QKeyEvent(kind,key,Qt.KeyboardModifier.NoModifier)
                self.injected_events[id(event)]=action
                try:QApplication.sendEvent(target,event)
                finally:self.injected_events.pop(id(event),None)
        finally:self.cec_held.discard(key)
        return True

    def diagnostics(self):
        return {'profile': 'dobe-tp4-018', 'mode': 'A',
                'status': 'generic keyboard' if self.enabled else 'disabled',
                'last_action': self.last_action}

    def eventFilter(self, watched, event):
        if getattr(self,"tv_forwarding",False):return False
        kind = event.type()
        if kind == QEvent.Type.ChildAdded:
            # Defer enumeration until new widgets have finished construction.
            self.attach_timer.start(0)
        if kind in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate):
            self.held.clear()
        injected=self.injected_events.get(id(event))
        if (not self.enabled and injected is None) or kind not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if not isinstance(watched, QWidget):
            return False
        window = watched.window()
        if window is not self.owner and window is not getattr(self.owner, 'tv', None):
            return False
        if not window.isActiveWindow():
            return False
        key = event.key()
        action = injected or self.bindings.get(key)
        held = self.cec_held if injected else self.held
        if kind == QEvent.Type.KeyRelease:
            consumed = key in held
            if not event.isAutoRepeat():
                held.discard(key)
            return consumed and (action not in NATIVE or (injected is None and hasattr(self.owner,"tv_remote_key")))
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ShiftModifier):
            return False
        tv_dispatch=getattr(self.owner,'tv_remote_key',None)
        if injected is None and action and tv_dispatch:
            if kind == QEvent.Type.KeyPress:
                if (key in held or event.isAutoRepeat()) and action not in ('up','down','left','right'):return True
                held.add(key)
                self.last_action=action
                tv_dispatch(action)
            return True
        focus = QApplication.focusWidget()
        if focus and focus.testAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled):
            return False
        if QApplication.activeModalWidget() or isinstance(QApplication.activePopupWidget(), QMenu):
            return False
        # Native navigation keeps the widget's normal Qt semantics.
        if action == 'activate':
            if event.isAutoRepeat() or key in held:return True
            held.add(key)
            return bool(self.native_dispatch and self.native_dispatch(action))
        if action in NATIVE and self.native_dispatch and self.native_dispatch(action):
            return True
        if not action or action in NATIVE:
            return False
        if key in held or event.isAutoRepeat():
            return True
        held.add(key)
        self.last_action = action
        self.dispatch(action)
        return True


def context_menu_for_focus():
    focus = QApplication.focusWidget()
    if focus is None:
        return
    point = focus.rect().center()
    if hasattr(focus, 'currentIndex') and hasattr(focus, 'visualRect'):
        index = focus.currentIndex()
        if not index.isValid():
            return
        point = focus.visualRect(index).center()
        focus = focus.viewport()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, point, focus.mapToGlobal(point))
    QApplication.sendEvent(focus, event)
