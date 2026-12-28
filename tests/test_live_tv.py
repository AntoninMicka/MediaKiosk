import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QStackedWidget
    from PySide6.QtCore import Qt, QPoint, QPointF, QEvent
    from PySide6.QtGui import QMouseEvent
    from mediakiosk.live_tv import LiveTvPage, LiveTvControls
    from mediakiosk.window import MainWindow
    from mediakiosk.settings import SettingsDialog
    from mediakiosk.config import load, validate
    QT = True
except ImportError:
    QT = False


class QTest:
    @staticmethod
    def mouseClick(widget, button, pos=None):
        pos = QPointF(pos if pos is not None else widget.rect().center())
        for kind, buttons in [(QEvent.Type.MouseButtonPress, button),
                              (QEvent.Type.MouseButtonRelease, Qt.MouseButton.NoButton)]:
            event = QMouseEvent(kind, pos, QPointF(widget.mapToGlobal(pos.toPoint())),
                                button, buttons, Qt.KeyboardModifier.NoModifier)
            QApplication.sendEvent(widget, event)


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
        self.assertTrue(remote.back_button.isHidden())
        self.assertIs(page.parentWidget(), tv)
        self.assertTrue(page.controls.isHidden())
        self.assertTrue(all(not row.isEnabled() for row in remote.rows))
        self.assertTrue(all(not b.isEnabled() for b in remote.actions.values()))
        window.external = False
        MainWindow.place_content(window)
        self.assertIs(stack.currentWidget(), local)
        self.assertIs(page.parentWidget(), local)
        self.assertTrue(page.controls.isHidden())
        self.assertFalse(hasattr(page, "overlay_toggle"))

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
        QTest.mouseClick(page.video, Qt.MouseButton.LeftButton); self.app.processEvents()
        self.assertFalse(page.controls.isHidden())
        self.assertTrue(page.video.geometry().contains(page.controls.geometry()))
        QTest.mouseClick(page.controls.program, Qt.MouseButton.LeftButton)
        self.assertTrue(page.controls.isHidden())
        page.show_controls(True)
        self.assertFalse(page.controls.back_button.isHidden())
        page.controls.back_button.click()
        self.assertTrue(page.controls.isHidden())
        page.set_external(True)
        self.assertTrue(page.controls.back_button.isHidden())
        self.assertFalse(hasattr(page, "overlay_toggle"))
        page.show_controls(True)
        self.assertTrue(page.controls.isHidden())

    def test_epg_grid_alignment_event_details_and_time_navigation(self):
        import time
        controls = LiveTvControls()
        self.addCleanup(controls.close)
        now = time.time()
        event = {'id': 'event-1', 'title': 'Testovací pořad', 'start': now - 600,
                 'stop': now + 1800, 'description': 'Podrobný popis pořadu.'}
        controls.model.set_channels([{'id': str(i), 'name': f'Kanál {i}',
                                     'events': [event]} for i in range(9)], '4')
        controls.resize(1000, 500); controls.show(); self.app.processEvents()
        timeline = controls.timeline
        self.assertTrue(timeline.hits)
        middle = controls.rows[len(controls.rows)//2]
        row_y = timeline.mapFromGlobal(middle.mapToGlobal(QPoint(0, 0))).y()
        rect, channel, programme = next(hit for hit in timeline.hits if hit[1]['id'] == '4')
        self.assertAlmostEqual(rect.center().y(), row_y + middle.height()/2, delta=1)
        QTest.mouseClick(timeline, Qt.MouseButton.LeftButton, pos=rect.center().toPoint())
        self.assertTrue(controls.mode_buttons[2].isChecked())
        self.assertIn('Podrobný popis pořadu.', controls.event_detail.text())
        self.assertEqual(controls.model.index, 4)
        controls.mode_buttons[1].click()
        self.assertIs(controls.pages.currentWidget(), controls.program)
        self.assertEqual(sum(b.isChecked() for b in controls.mode_buttons), 1)
        controls.mode_buttons[0].click()
        self.app.processEvents()
        start = QPointF(timeline.rect().center())
        stop = start + QPointF(100, 0)
        QApplication.sendEvent(timeline, QMouseEvent(QEvent.Type.MouseButtonPress, start,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        QApplication.sendEvent(timeline, QMouseEvent(QEvent.Type.MouseMove, stop,
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier))
        QApplication.sendEvent(timeline, QMouseEvent(QEvent.Type.MouseButtonRelease, stop,
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
        self.assertLess(timeline.offset, 0)
        self.assertTrue(controls.mode_buttons[0].isChecked())
        controls.reset_time()
        self.assertEqual(timeline.offset, 0)

    def test_touching_control_does_not_hide_overlay(self):
        page = LiveTvPage({'id': 'live-tv'})
        self.addCleanup(page.close)
        page.selection.set_channels([{'id': str(i), 'name': str(i)} for i in range(8)], '3')
        page.resize(1000, 500); page.show(); self.app.processEvents()
        QTest.mouseClick(page.video, Qt.MouseButton.LeftButton)
        QTest.mouseClick(page.controls.actions['next'], Qt.MouseButton.LeftButton)
        self.assertFalse(page.controls.isHidden())
        self.assertEqual(page.selection.index, 4)

    def test_programme_detail_defaults_to_live_event_and_tracks_channel_and_time(self):
        controls = LiveTvControls()
        self.addCleanup(controls.close)
        controls.timeline.clock = lambda: 1000
        current = {'title': 'Právě běží', 'start': 900, 'stop': 1100, 'description': 'Aktuální popis'}
        future = {'title': 'Budoucí pořad', 'start': 1100, 'stop': 1300}
        other = {'title': 'Jiný kanál nyní', 'start': 900, 'stop': 1400}
        controls.model.set_channels([{'id': 'a', 'name': 'Kanál A', 'events': [future, current]},
                                     {'id': 'b', 'name': 'Kanál B', 'events': [other]}])
        controls.mode_buttons[2].click()
        self.assertIn('Aktuální popis', controls.event_detail.text())
        controls.show_event(controls.model.channels[0], future)
        controls.refresh()
        self.assertIn('Budoucí pořad', controls.event_detail.text())
        controls.model.select(1)
        self.assertIn('Jiný kanál nyní', controls.event_detail.text())
        controls.model.select(0)
        controls.timeline.clock = lambda: 1100
        controls.timeline.timer.timeout.emit()
        self.assertIn('Budoucí pořad', controls.event_detail.text())
        controls.timeline.clock = lambda: 1400
        controls.timeline.timer.timeout.emit()
        self.assertIn('Aktuální pořad není dostupný', controls.event_detail.text())
        controls.model.set_channels([])
        self.assertIn('TV zdroj není připojený', controls.event_detail.text())
