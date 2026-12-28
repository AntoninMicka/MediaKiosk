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
        self.assertTrue(all(not row.isEnabled() for row in remote.rows))
        self.assertTrue(all(not b.isEnabled() for b in remote.actions.values()))
        window.external = False
        MainWindow.place_content(window)
        self.assertIs(stack.currentWidget(), local)
        self.assertIs(page.parentWidget(), local)
        self.assertTrue(page.controls.isHidden())
        self.assertFalse(page.overlay_toggle.isHidden())

    def test_channel_selection_stays_centered_and_shared(self):
        page = LiveTvPage({'id': 'live-tv'})
        remote = LiveTvControls(model=page.selection)
        self.addCleanup(page.close); self.addCleanup(remote.close)
        channels = [{'id': str(i), 'name': f'Kanál {i}'} for i in range(12)]
        page.selection.set_channels(channels, '6')
        for controls in (page.controls, remote):
            self.assertGreaterEqual(len(controls.rows), 5)
            self.assertEqual(controls.rows[len(controls.rows)//2].text(), 'Kanál 6')
        remote.actions['next'].click()
        self.assertEqual(page.controls.rows[len(page.controls.rows)//2].text(), 'Kanál 7')
        page.controls.rows[len(page.controls.rows)//2 - 2].click()
        self.assertEqual(page.selection.index, 5)
        remote.resize(300, 600); remote.show(); self.app.processEvents()
        self.assertGreater(len(remote.rows), 5)
        self.assertEqual(remote.rows[len(remote.rows)//2].text(), 'Kanál 5')
        page.selection.select(0)
        self.assertFalse(remote.actions['previous'].isEnabled())
        self.assertEqual(remote.rows[len(remote.rows)//2].text(), 'Kanál 0')
        self.assertFalse(remote.rows[0].isEnabled())
        page.selection.set_channels([])
        self.assertTrue(all(not row.isEnabled() for row in remote.rows))

    def test_controls_overlay_video(self):
        page = LiveTvPage({'id': 'live-tv'})
        self.addCleanup(page.close)
        page.resize(900, 480); page.show(); self.app.processEvents()
        self.assertEqual(page.video.geometry(), page.contentsRect())
        self.assertTrue(page.controls.isHidden())
        page.overlay_toggle.click(); self.app.processEvents()
        self.assertFalse(page.controls.isHidden())
        self.assertTrue(page.video.geometry().contains(page.controls.geometry()))
        page.overlay_toggle.click()
        self.assertTrue(page.controls.isHidden())
        page.set_external(True)
        self.assertTrue(page.overlay_toggle.isHidden())
        page.show_controls(True)
        self.assertTrue(page.controls.isHidden())
