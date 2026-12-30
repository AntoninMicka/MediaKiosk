"""Synthetic foreground keyboard tests; no receiver or evdev permissions required."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication, QWidget, QLineEdit, QDialog
    from mediakiosk.remote_input import RemoteInputRouter
    QT = True
except ImportError:
    QT = False
from mediakiosk.remote_profile import DEFAULT_BINDINGS, validate_profile


class ProfileTests(unittest.TestCase):
    def test_profile(self):
        self.assertEqual(len(set(DEFAULT_BINDINGS.values())), 10)
        self.assertEqual(DEFAULT_BINDINGS['Return'], DEFAULT_BINDINGS['Enter'])
        validate_profile({'bindings': {'F1': None}})
        for profile in ({'enabled': 1}, {'bindings': []}, {'bindings': {'F1': []}}, {'bindings': {'NoKey': 'stop'}}, {'bindings': {'F1': 'up'}}):
            with self.assertRaises(ValueError):
                validate_profile(profile)


@unittest.skipUnless(QT, 'Qt unavailable')
class RouterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.window.show()
        self.window.activateWindow()
        self.app.processEvents()
        self.dispatch = Mock()
        self.router = RemoteInputRouter(self.window, self.dispatch)
        self.addCleanup(self.window.close)
        self.addCleanup(self.router.stop)

    def test_tv_route_leaves_local_focus_untouched(self):
        editor=QLineEdit(self.window)
        editor.setText('local'); editor.show(); editor.setFocus()
        self.window.tv_remote_key=Mock(return_value=True)
        self.assertTrue(self.event(Qt.Key.Key_Backspace,target=editor))
        self.window.tv_remote_key.assert_called_once_with('home')
        self.assertEqual(editor.text(),'local')
        self.dispatch.assert_not_called()

    def event(self, key, kind=QEvent.Type.KeyPress, repeat=False, target=None, modifiers=Qt.KeyboardModifier.NoModifier):
        return self.router.eventFilter(target or self.window, QKeyEvent(kind, key, modifiers, '', repeat))

    def test_all_keys_and_single_press(self):
        for name, action in DEFAULT_BINDINGS.items():
            key = getattr(Qt.Key, 'Key_' + name)
            handled = self.event(key)
            if action in ('up', 'down', 'left', 'right', 'activate'):
                self.assertFalse(handled)
                if action == 'activate':
                    self.assertTrue(self.event(key, repeat=True))
                    self.assertFalse(self.event(key, QEvent.Type.KeyRelease))
                continue
            self.assertTrue(handled)
            self.dispatch.assert_called_with(action)
            count = self.dispatch.call_count
            self.assertTrue(self.event(key, repeat=True))
            self.assertTrue(self.event(key))
            self.assertEqual(self.dispatch.call_count, count)
            self.assertTrue(self.event(key, QEvent.Type.KeyRelease))
            self.event(key)
            self.assertEqual(self.dispatch.call_count, count + 1)
            self.event(key, QEvent.Type.KeyRelease)
        self.assertFalse(self.event(Qt.Key.Key_Z))

    def test_editor_modifiers_modal_and_foreign_window(self):
        editor = QLineEdit(self.window)
        editor.show(); editor.setFocus(); self.app.processEvents()
        self.assertFalse(self.event(Qt.Key.Key_Backspace, target=editor))
        self.assertFalse(self.event(Qt.Key.Key_Left, target=editor))
        editor.clearFocus()
        self.assertFalse(self.event(Qt.Key.Key_F1, modifiers=Qt.KeyboardModifier.ControlModifier))
        dialog = QDialog(self.window)
        dialog.setModal(True); dialog.show(); dialog.activateWindow(); self.app.processEvents()
        self.assertFalse(self.event(Qt.Key.Key_F1, target=dialog))
        dialog.close()
        foreign = QWidget()
        self.assertFalse(self.event(Qt.Key.Key_F1, target=foreign))
        foreign.close()
        self.dispatch.assert_not_called()

    def test_deactivate_and_configuration(self):
        self.event(Qt.Key.Key_F1)
        self.router.eventFilter(self.window, QEvent(QEvent.Type.WindowDeactivate))
        self.assertFalse(self.router.held)
        self.event(Qt.Key.Key_F1)
        self.assertEqual(self.dispatch.call_count, 2)
        self.router.configure({'enabled': False})
        self.assertFalse(self.event(Qt.Key.Key_F1))
        self.router.configure({'bindings': {'F1': 'stop'}})
        self.event(Qt.Key.Key_F1)
        self.dispatch.assert_called_with('stop')
        self.assertEqual(self.router.diagnostics()['status'], 'generic keyboard')

    def test_dispatch_local_media_and_home(self):
        from mediakiosk.window import MainWindow
        button = Mock()
        window = SimpleNamespace(media_command=Mock(), activateWindow=Mock(),
                                 buttons={'test': button}, selected='test')
        MainWindow.remote_action(window, 'play_pause')
        window.media_command.assert_called_with(164, local=True)
        MainWindow.remote_action(window, 'stop')
        window.media_command.assert_called_with(166, local=True)
        MainWindow.remote_action(window, 'home')
        button.setFocus.assert_called_once()

    def test_back_and_context_dispatch(self):
        from mediakiosk.window import MainWindow
        from unittest.mock import patch
        window = SimpleNamespace(control_app=object(), show_remote_controls=Mock())
        MainWindow.remote_action(window, 'back')
        window.show_remote_controls.assert_called_once()
        view = Mock()
        view.history.return_value.canGoBack.return_value = True
        window.control_app = None
        window.current = SimpleNamespace(view=view)
        MainWindow.remote_action(window, 'back')
        view.back.assert_called_once()
        with patch('mediakiosk.window.context_menu_for_focus') as menu:
            MainWindow.remote_action(window, 'context_menu')
            menu.assert_called_once()

    def test_widget_filters_include_new_children_without_global_hook(self):
        from unittest.mock import patch
        with patch.object(QApplication, 'installEventFilter') as global_filter:
            router = RemoteInputRouter(self.window, self.dispatch)
            global_filter.assert_not_called()
        editor = QLineEdit(self.window)
        editor.show()
        self.app.processEvents()
        editor.setFocus(); self.app.processEvents()
        editor.setText('abc')
        QApplication.sendEvent(editor, QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Backspace, Qt.KeyboardModifier.NoModifier))
        self.assertEqual(editor.text(), 'ab')
        self.dispatch.assert_not_called()
        router.stop()
        router.deleteLater()

    def test_native_context_handler_runs_once_per_event(self):
        native = Mock(return_value=True)
        self.router.native_dispatch = native
        self.assertTrue(self.event(Qt.Key.Key_Down))
        self.assertTrue(self.event(Qt.Key.Key_Down, repeat=True))
        self.assertEqual(native.call_count, 2)
        self.assertTrue(self.event(Qt.Key.Key_Return))
        self.assertTrue(self.event(Qt.Key.Key_Return, repeat=True))
        self.assertEqual(native.call_count, 3)
        native.assert_called_with('activate')
        self.event(Qt.Key.Key_Return, QEvent.Type.KeyRelease)

    def test_home_then_enter_activates_launcher_button_once(self):
        from PySide6.QtWidgets import QPushButton, QVBoxLayout
        from mediakiosk.window import MainWindow
        first = QPushButton('První aplikace', self.window)
        second = QPushButton('Druhá aplikace', self.window)
        first.setAutoDefault(False); second.setAutoDefault(False)
        layout = QVBoxLayout(self.window); layout.addWidget(first); layout.addWidget(second)
        window = SimpleNamespace(activateWindow=self.window.activateWindow,
            buttons={'first': first, 'second': second}, selected='first',
            current=None, control_app=None)
        self.router.dispatch = lambda action: MainWindow.remote_action(window, action)
        self.router.native_dispatch = lambda action: MainWindow.remote_navigation(window, action)
        clicks = Mock()
        first.clicked.connect(clicks)
        self.window.resize(300, 180); self.app.processEvents()
        def send(key, kind=QEvent.Type.KeyPress, repeat=False):
            target = self.app.focusWidget() or self.window
            QApplication.sendEvent(target, QKeyEvent(kind, key, Qt.KeyboardModifier.NoModifier, '', repeat))
        send(Qt.Key.Key_Backspace)
        send(Qt.Key.Key_Backspace, QEvent.Type.KeyRelease)
        self.assertIs(self.app.focusWidget(), first)
        send(Qt.Key.Key_Return)
        send(Qt.Key.Key_Return, repeat=True)
        send(Qt.Key.Key_Return, QEvent.Type.KeyRelease, repeat=True)
        self.assertEqual(clicks.call_count, 1)
        send(Qt.Key.Key_Return, QEvent.Type.KeyRelease)
        send(Qt.Key.Key_Enter)
        send(Qt.Key.Key_Enter, QEvent.Type.KeyRelease)
        self.assertEqual(clicks.call_count, 2)
        first.setEnabled(False)
        second.setFocus(); self.app.processEvents()
        second.clicked.connect(clicks)
        send(Qt.Key.Key_Return)
        send(Qt.Key.Key_Return, QEvent.Type.KeyRelease)
        self.assertEqual(clicks.call_count, 3)

    def test_enter_on_button_preserves_modal_dialog_rules(self):
        from PySide6.QtWidgets import QPushButton, QVBoxLayout
        from mediakiosk.window import MainWindow
        dialog = QDialog(self.window)
        button = QPushButton('Akce', dialog)
        layout = QVBoxLayout(dialog); layout.addWidget(button)
        self.router.native_dispatch = Mock()
        dialog.setModal(True); dialog.show(); dialog.activateWindow()
        button.setFocus(); self.app.processEvents()
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Return, Qt.KeyboardModifier.NoModifier)
        self.assertFalse(self.router.eventFilter(button, event))
        self.router.native_dispatch.assert_not_called()
        dialog.close()

    def test_horizontal_volume_only_on_main_content_focus(self):
        from PySide6.QtWidgets import QPushButton, QVBoxLayout
        from mediakiosk.window import MainWindow
        content = QWidget(self.window)
        content.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button = QPushButton('Nabídka', self.window)
        editor = QLineEdit(self.window)
        layout = QVBoxLayout(self.window)
        for widget in (content, button, editor):layout.addWidget(widget)
        volume = Mock()
        window = SimpleNamespace(current=content, control_app=None, step_volume=volume)
        self.router.native_dispatch = lambda action: MainWindow.remote_navigation(window, action)
        self.window.resize(300, 240); self.app.processEvents()
        content.setFocus(); self.app.processEvents()
        def send(key, repeat=False, modifiers=Qt.KeyboardModifier.NoModifier):
            target = self.app.focusWidget()
            QApplication.sendEvent(target, QKeyEvent(QEvent.Type.KeyPress, key, modifiers, '', repeat))
            QApplication.sendEvent(target, QKeyEvent(QEvent.Type.KeyRelease, key, modifiers, '', repeat))
        send(Qt.Key.Key_Left)
        send(Qt.Key.Key_Right)
        send(Qt.Key.Key_Right, repeat=True)
        self.assertEqual([call.args for call in volume.call_args_list], [(-5,), (5,), (5,)])
        send(Qt.Key.Key_Right, modifiers=Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(volume.call_count, 3)
        button.setFocus(); self.app.processEvents()
        send(Qt.Key.Key_Left)
        self.assertEqual(volume.call_count, 3)
        editor.setFocus(); editor.setText('abc'); editor.setCursorPosition(2)
        self.app.processEvents()
        send(Qt.Key.Key_Left)
        self.assertEqual(editor.cursorPosition(), 1)
        self.assertEqual(volume.call_count, 3)
        content.setFocus(); self.app.processEvents()
        window.control_app = QWidget()
        send(Qt.Key.Key_Right)
        self.assertEqual(volume.call_count, 3)
        window.control_app.close()

    def test_horizontal_volume_for_browser_view_focus_proxy(self):
        from PySide6.QtWidgets import QVBoxLayout
        from mediakiosk.window import MainWindow
        view = QWidget(self.window)
        proxy = QWidget(view)
        proxy.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        view.setFocusProxy(proxy)
        layout = QVBoxLayout(self.window); layout.addWidget(view)
        window = SimpleNamespace(current=SimpleNamespace(view=view), control_app=None, step_volume=Mock())
        view.show(); proxy.show(); self.app.processEvents()
        proxy.setFocus(); self.app.processEvents()
        self.assertTrue(MainWindow.remote_navigation(window, 'right'))
        window.step_volume.assert_called_once_with(5)
