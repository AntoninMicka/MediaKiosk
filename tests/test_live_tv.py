import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QStackedWidget
    from mediakiosk.live_tv import LiveTvPage, LiveTvControls
    from mediakiosk.window import MainWindow
    from mediakiosk.settings import SettingsDialog
    from mediakiosk.config import load, validate
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(QT, 'Qt unavailable')
class LiveTvTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_settings_opt_in_and_old_config(self):
        cfg = load('/nonexistent/mediakiosk.json')
        cfg.pop('liveTV', None)
        validate(cfg)
        dialog = SettingsDialog(cfg)
        self.addCleanup(dialog.close)
        self.assertFalse(dialog.live_tv_enabled.isChecked())
        dialog.live_tv_enabled.setChecked(True)
        dialog.accept()
        self.assertEqual(dialog.cfg['liveTV'], {'enabled': True})

    def test_move_to_tv_and_back_uses_dedicated_controls(self):
        page = LiveTvPage({'id': 'live-tv', 'name': 'Živá TV'})
        local = QWidget(); local_layout = QVBoxLayout(local)
        tv = QWidget(); tv.layout = QVBoxLayout(tv)
        stack = QStackedWidget(); stack.addWidget(local)
        remote = LiveTvControls(); stack.addWidget(remote)
        self.addCleanup(stack.close); self.addCleanup(tv.close)
        window = SimpleNamespace(current=page, virtual_pointer=Mock(), remote=Mock(),
            empty=Mock(), external=True, tv=tv, remote_title=Mock(), content=stack,
            live_tv_remote=remote, local_layout=local_layout, local_page=local)
        MainWindow.place_content(window)
        self.assertIs(stack.currentWidget(), remote)
        self.assertIs(page.parentWidget(), tv)
        self.assertTrue(page.controls.isHidden())
        self.assertFalse(remote.channels.isEnabled())
        self.assertTrue(all(not b.isEnabled() for b in remote.actions.values()))
        window.external = False
        MainWindow.place_content(window)
        self.assertIs(stack.currentWidget(), local)
        self.assertIs(page.parentWidget(), local)
        self.assertFalse(page.controls.isHidden())
