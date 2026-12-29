import os
import tempfile
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from PySide6.QtCore import QEventLoop, QTimer, QProcess
    from PySide6.QtWidgets import QApplication
    from mediakiosk.touch import direct_touch_ids, TouchMapper
    QT = True
except ImportError:
    QT = False

LISTING = '''⎡ Virtual core pointer id=2 [master pointer (3)]
⎜ ↳ USB Touchscreen id=11 [slave pointer (2)]
    Class originated from: 11. Type: XITouchClass
    Touch mode: direct
⎜ ↳ Touchpad id=12 [slave pointer (2)]
    Touch mode: dependent
⎜ ↳ MediaKiosk remote id=13 [slave pointer (2)]
⎣ Virtual core keyboard id=3 [master keyboard (2)]
'''


@unittest.skipUnless(QT, 'Qt unavailable')
class TouchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])

    def wait(self, ms=150):
        loop = QEventLoop(); QTimer.singleShot(ms, loop.quit); loop.exec()

    def test_only_direct_touch_devices_are_selected(self):
        self.assertEqual(direct_touch_ids(LISTING), ['11'])
        self.assertEqual(direct_touch_ids('Mouse id=4 [slave pointer (2)]'), [])
        self.assertEqual(direct_touch_ids(LISTING+'\nOther id=20 [slave pointer (2)]\n Touch mode: direct'), ['11','20'])

    def test_real_process_maps_again_after_hdmi_hotplug_but_not_every_poll(self):
        with tempfile.TemporaryDirectory() as d:
            script = Path(d)/'xinput'; log = Path(d)/'calls'
            script.write_text('#!/usr/bin/python3\nimport sys\nfrom pathlib import Path\np=Path('+repr(str(log))+')\nwith p.open("a") as f:f.write(" ".join(sys.argv[1:])+"\\n")\nif sys.argv[1]=="--list":print('+repr(LISTING)+')\n')
            script.chmod(0o755)
            topology = [('DSI-1', (('DSI-1',0,0,1024,600),))]
            with patch.dict(os.environ, {'PATH':d+':'+os.environ.get('PATH','')}):
                mapper = TouchMapper(lambda:topology[0]); mapper.poller.stop()
                try:
                    self.wait(250)
                    self.assertIsNotNone(mapper.applied)
                    mapper.refresh(); self.wait(250)
                    self.assertEqual(log.read_text().count('--map-to-output 11 DSI-1'),1)
                    topology[0] = ('DSI-1', (('DSI-1',0,0,1024,600),('HDMI-1',1024,0,1920,1080)))
                    mapper.invalidate(); self.wait(450)
                    self.assertEqual(log.read_text().count('--map-to-output 11 DSI-1'),2)
                    topology[0] = ('DSI-1', (('DSI-1',0,0,1024,600),))
                    mapper.invalidate(); self.wait(450)
                    self.assertEqual(log.read_text().count('--map-to-output 11 DSI-1'),3)
                finally: mapper.stop()

    def test_display_2_resets_calibration_before_mapping_and_retries_failure(self):
        listing = LISTING.replace('USB Touchscreen', '11-0041 ili_v3')
        for fail in (False, True):
            with self.subTest(fail=fail), tempfile.TemporaryDirectory() as d:
                script = Path(d)/'xinput'; log = Path(d)/'calls'
                script.write_text(
                    '#!/usr/bin/python3\nimport sys, json\nfrom pathlib import Path\n'
                    'with Path('+repr(str(log))+').open("a") as f:f.write(json.dumps(sys.argv[1:])+"\\n")\n'
                    'if sys.argv[1]=="--list":print('+repr(listing)+')\n'
                    'if sys.argv[1]=="set-prop":sys.exit('+str(int(fail))+')\n')
                script.chmod(0o755)
                topology = [('DSI-1-2', (('DSI-1-2', 0, 0, 1200, 1920),))]
                with patch.dict(os.environ, {'PATH':d+':'+os.environ.get('PATH','')}):
                    mapper = TouchMapper(lambda:topology[0]); mapper.poller.stop()
                    try:
                        import json
                        self.wait(300)
                        calls = [json.loads(line) for line in log.read_text().splitlines()]
                        reset = ['set-prop', '11-0041 ili_v3', 'libinput Calibration Matrix',
                                 '1', '0', '0', '0', '1', '0', '0', '0', '1']
                        mapping = ['--map-to-output', '11-0041 ili_v3', 'DSI-1-2']
                        self.assertEqual(calls[1], reset)
                        if fail:
                            self.assertNotIn(mapping, calls)
                            self.assertIsNone(mapper.applied)
                        else:
                            self.assertEqual(calls[2], mapping)
                            self.assertIsNotNone(mapper.applied)
                        mapper.refresh(); self.wait(300)
                        calls = [json.loads(line) for line in log.read_text().splitlines()]
                        self.assertEqual(calls.count(reset), 2 if fail else 1)
                        if not fail:
                            topology[0] = ('DSI-1-2', (*topology[0][1], ('HDMI-1',1200,0,1920,1080)))
                            mapper.invalidate(); self.wait(500)
                            calls = [json.loads(line) for line in log.read_text().splitlines()]
                            self.assertEqual(calls[-2:], [reset, mapping])
                    finally: mapper.stop()

    def test_ambiguous_touch_is_not_mapped(self):
        mapper = TouchMapper(lambda:('DSI-1', ()))
        mapper.poller.stop()
        mapper.job = ('list', ('DSI-1', ()))
        try:
            with patch.object(mapper, 'start') as start, patch.object(mapper.proc, 'readAllStandardOutput',return_value=(LISTING+'\nOther id=20 [slave pointer (2)]\nTouch mode: direct').encode()):
                mapper.finished(0, QProcess.ExitStatus.NormalExit)
                start.assert_not_called()
        finally:mapper.stop()

    def test_missing_touch_does_not_issue_configuration_commands(self):
        mapper = TouchMapper(lambda:('DSI-1-2', ()))
        mapper.poller.stop()
        mapper.job = ('list', ('DSI-1-2', ()))
        try:
            with patch.object(mapper, 'start') as start, patch.object(mapper.proc, 'readAllStandardOutput', return_value=b''):
                mapper.finished(0, QProcess.ExitStatus.NormalExit)
                start.assert_not_called()
                self.assertIsNone(mapper.applied)
        finally: mapper.stop()

    def test_primary_change_keeps_original_control_screen(self):
        from mediakiosk.window import MainWindow
        local, tv = object(), object()
        window = SimpleNamespace(cfg={'display':{'local':''}},control_screen=local)
        with patch('mediakiosk.window.QApplication.screens',return_value=[local,tv]), patch('mediakiosk.window.QApplication.primaryScreen',return_value=tv):
            self.assertIs(MainWindow.local_screen(window),local)

    def test_wayland_and_unknown_output_never_map(self):
        from mediakiosk.window import MainWindow
        window = SimpleNamespace(shutting=False,touch_output_known=False)
        with patch('mediakiosk.window.QApplication.platformName',return_value='xcb'):
            self.assertIsNone(MainWindow.touch_topology(window))
        window.touch_output_known=True
        with patch('mediakiosk.window.QApplication.platformName',return_value='wayland'):
            self.assertIsNone(MainWindow.touch_topology(window))
