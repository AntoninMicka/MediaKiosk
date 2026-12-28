"""Foreground Qt keyboard profile; never reads or grabs Linux input devices."""
from PySide6.QtCore import QObject, QEvent, Qt
from PySide6.QtGui import QContextMenuEvent
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from .remote_profile import DEFAULT_BINDINGS, NATIVE, validate_profile


class RemoteInputRouter(QObject):
    def __init__(self, owner, dispatch, config=None):
        super().__init__(owner)
        self.owner = owner
        self.dispatch = dispatch
        self.held = set()
        self.last_action = None
        self.configure(config or {})
        QApplication.instance().installEventFilter(self)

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
            return False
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
