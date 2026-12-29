import os
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtWidgets import QApplication
    from mediakiosk.presentation import PresentationGuard, VirtualPointer
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(QT, 'Qt unavailable')
class PresentationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_guard_reasserts_and_restores_original_settings(self):
        for state in ('Enabled', 'Disabled'):
            with self.subTest(state=state), patch('mediakiosk.presentation.QApplication.platformName', return_value='xcb'), patch('mediakiosk.presentation.command') as run:
                run.return_value = f'timeout: 600 cycle: 300\nDPMS is {state}'
                guard = PresentationGuard()
                guard.start()
                self.assertTrue(guard.timer.isActive())
                guard.start()  # Never capture our own disabled values.
                self.assertEqual(sum(c.args == ('xset', 'q') for c in run.call_args_list), 1)
                guard.enforce()
                self.assertEqual(sum(c.args == ('xset', 's', 'reset') for c in run.call_args_list), 1)
                self.assertEqual(sum(c.args == ('xset', 'dpms', 'force', 'on') for c in run.call_args_list), 1)
                guard.stop()
                self.assertFalse(guard.timer.isActive())
                self.assertIn(unittest.mock.call('xset', 's', '600', '300'), run.call_args_list)
                self.assertEqual(run.call_args.args, ('xset', '+dpms' if state == 'Enabled' else '-dpms'))
                self.assertEqual(sum(c.args == ('xset', '-dpms') for c in run.call_args_list), 2 + (state == 'Disabled'))

    def test_no_dpms_extension_and_failed_query(self):
        with patch('mediakiosk.presentation.QApplication.platformName', return_value='xcb'), patch('mediakiosk.presentation.command') as run:
            guard = PresentationGuard()
            run.return_value = None
            guard.start()
            self.assertFalse(guard.active)
            run.return_value = 'timeout: 42 cycle: 17\nServer does not have the DPMS Extension'
            guard.start(); guard.stop()
            self.assertEqual(run.call_args.args, ('xset', 's', '42', '17'))
            self.assertFalse(any('dpms' in c.args for c in run.call_args_list))

    def test_arrow_is_input_transparent_and_clipped_to_output(self):
        pointer = VirtualPointer()
        try:
            self.assertTrue(pointer.windowFlags() & Qt.WindowType.WindowTransparentForInput)
            self.assertTrue(pointer.windowFlags() & Qt.WindowType.X11BypassWindowManagerHint)
            with patch('mediakiosk.presentation.QApplication.platformName', return_value='xcb'):
                pointer.display_at((195, 95), (100, 0, 100, 100))
            self.assertEqual(pointer.pos(), QPoint(195, 95))
            self.assertLessEqual(pointer.mask().boundingRect().right(), 4)
            self.assertLessEqual(pointer.mask().boundingRect().bottom(), 4)
        finally:
            pointer.close()
