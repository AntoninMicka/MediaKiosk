"""Foreground Qt keyboard profile; never reads or grabs Linux input devices."""
from PySide6.QtCore import QObject, QEvent, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from .remote_profile import DEFAULT_BINDINGS, NATIVE, validate_profile


class RemoteInputRouter(QObject):
    def __init__(self, owner, dispatch, config=None, native_dispatch=None):
        super().__init__(owner)
        self.owner = owner
        self.dispatch = dispatch
        self.native_dispatch = native_dispatch
        self.held = set()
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
            self.held.clear()

    def attach_widgets(self):
        for root in (self.owner, getattr(self.owner, 'tv', None)):
            if root is not None:
                root.installEventFilter(self)
                for widget in root.findChildren(QWidget):
                    widget.installEventFilter(self)

    def stop(self):
        self.enabled = False
        self.held.clear()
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

    def diagnostics(self):
        return {'profile': 'dobe-tp4-018', 'mode': 'A',
                'status': 'generic keyboard' if self.enabled else 'disabled',
                'last_action': self.last_action}

    def eventFilter(self, watched, event):
        kind = event.type()
        if kind == QEvent.Type.ChildAdded:
            # Defer enumeration until new widgets have finished construction.
            self.attach_timer.start(0)
        if kind in (QEvent.Type.ApplicationDeactivate, QEvent.Type.WindowDeactivate):
            self.held.clear()
        if not self.enabled or kind not in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
            return False
        if not isinstance(watched, QWidget):
            return False
        window = watched.window()
        if window is not self.owner and window is not getattr(self.owner, 'tv', None):
            return False
        if not window.isActiveWindow():
            return False
        key = event.key()
        action = self.bindings.get(key)
        if kind == QEvent.Type.KeyRelease:
            consumed = key in self.held
            if not event.isAutoRepeat():
                self.held.discard(key)
            return consumed and action not in NATIVE
        if event.modifiers() & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.MetaModifier | Qt.KeyboardModifier.ShiftModifier):
            return False
        focus = QApplication.focusWidget()
        if focus and focus.testAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled):
            return False
        if QApplication.activeModalWidget() or isinstance(QApplication.activePopupWidget(), QMenu):
            return False
        # Native navigation keeps the widget's normal Qt semantics.
        if action == 'activate':
            if event.isAutoRepeat() or key in self.held:return True
            self.held.add(key)
            return bool(self.native_dispatch and self.native_dispatch(action))
        if action in NATIVE and self.native_dispatch and self.native_dispatch(action):
            return True
        if not action or action in NATIVE:
            return False
        if key in self.held or event.isAutoRepeat():
            return True
        self.held.add(key)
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
