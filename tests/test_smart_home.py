"""Smart Home phase-1 contract, process ownership and bounded X11 placement."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from mediakiosk.config import load, validate
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
try:
    from shiboken6 import isValid
    from PySide6.QtCore import QProcess, QRect, QPoint
    from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout
    from mediakiosk.smart_home import (SmartHomeApplication, smart_home_app,
                                      application_environment, process_tree, process_identity)
    from mediakiosk.settings import SettingsDialog
    from mediakiosk.browser import ApplicationManager
    QT = True
except ImportError:
    QT = False


@unittest.skipUnless(QT, 'Qt unavailable')
class SmartHomeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def widget(self):
        with patch.object(SmartHomeApplication, 'start', lambda self: None):
            widget = SmartHomeApplication(smart_home_app('/missing/smart-home'))
        self.addCleanup(lambda: widget.close() if isValid(widget) else None)
        widget.process = Mock()
        widget.process.state.return_value = QProcess.ProcessState.Running
        widget.process.processId.return_value = 120
        return widget

    def test_template_settings_and_validation(self):
        cfg = load('/nonexistent/mediakiosk.json')
        with tempfile.TemporaryDirectory() as directory:
            launcher = Path(directory)/'launch'
            launcher.write_text('#!/bin/sh\nexit 0\n'); launcher.chmod(0o700)
            dialog = SettingsDialog(cfg)
            self.addCleanup(dialog.close)
            with patch('mediakiosk.settings.QFileDialog.getOpenFileName', return_value=(str(launcher), '')):
                dialog.commit(); dialog.apps.append(smart_home_app(str(launcher))); dialog.refresh(len(dialog.apps)-1)
            dialog.commit()
            spec = dialog.apps[-1]
            self.assertEqual(spec['name'], 'Domácnost')
            self.assertEqual(spec['arguments'], ['--hosted', '--screen', 'unlimited'])
            self.assertTrue(spec['keepAlive'])
            self.assertEqual(spec['integration'], 'smart-home')
            self.assertIs(validate(dialog.cfg), dialog.cfg)
            spec['type'] = 'web'
            self.assertRaises(ValueError, validate, dialog.cfg)

    def test_child_environment_does_not_borrow_kiosk_instance_or_credentials(self):
        with patch.dict(os.environ, {'APP_INSTANCE': '/kiosk', 'APP_CREDENTIALS_DIR': '/kiosk/credentials',
                'APP_TRY': '1', 'HA_TOKEN': 'test-only-account', 'HA_URL': 'http://kiosk.invalid',
                'HA_OAUTH_FILE': '/kiosk/oauth', 'XDG_CONFIG_HOME': '/kiosk/config',
                'DISPLAY': ':test', 'DBUS_SESSION_BUS_ADDRESS': 'unix:path=/test-bus'}):
            env = application_environment()
        self.assertFalse(any(key.startswith('APP_') for key in env.keys()))
        for key in ('HA_TOKEN', 'HA_URL', 'HA_OAUTH_FILE'):
            self.assertFalse(env.contains(key))
        self.assertEqual(env.value('XDG_CONFIG_HOME'), str(Path.home()/'.config'))
        self.assertEqual(env.value('DISPLAY'), ':test')
        self.assertEqual(env.value('DBUS_SESSION_BUS_ADDRESS'), 'unix:path=/test-bus')

    def test_process_tree_only_follows_launcher_descendants(self):
        children = {120: '121 122', 121: '123', 122: '', 123: ''}
        def read(path, *args, **kwargs):
            return children[int(str(path).split('/')[2])]
        with patch.object(Path, 'read_text', read):
            self.assertEqual(process_tree(120), {120, 121, 122, 123})
        self.assertEqual(process_tree(0), set())

    def test_dashboard_window_in_child_and_dialog_do_not_spawn_another_process(self):
        widget = self.widget()
        widget.show(); self.app.processEvents()
        widget.window_timer.start()
        widget.visible_windows = Mock(return_value={501, 502})
        widget.windows = Mock(return_value={501, 502})
        def command(*args):
            if args[1] == 'getwindowname':
                return 'Smart Home' if args[2] == '501' else 'Přihlášení'
            return ''
        with patch('mediakiosk.smart_home.QApplication.platformName', return_value='xcb'), \
             patch('mediakiosk.smart_home.command', side_effect=command), \
             patch.object(widget, 'place_window') as place:
            widget.discover()
            self.assertEqual(widget.target, 501)
            place.assert_called_once()
            widget.discover()
            place.assert_called_once()
        widget.process.start.assert_not_called()
        self.assertTrue(widget.window_timer.isActive())
        widget.window_timer.stop()

    def test_owned_windows_are_parked_and_closed_dialog_is_not_restored(self):
        widget = self.widget()
        widget.visible_windows = Mock(return_value={501, 502})
        with patch('mediakiosk.smart_home.park_window') as park:
            widget.park()
            self.assertEqual({call.args[0] for call in park.call_args_list}, {501, 502})
        widget.target = 501
        widget.windows = Mock(return_value={501})
        widget.visible_windows.return_value = set()
        widget.show(); self.app.processEvents()
        with patch('mediakiosk.smart_home.QApplication.platformName', return_value='xcb'), \
             patch('mediakiosk.smart_home.place_window', return_value=True) as place, \
             patch('mediakiosk.smart_home.command'), patch('mediakiosk.smart_home.focus_window'):
            widget.place_window()
        self.assertEqual({call.args[0] for call in place.call_args_list}, {501})
        self.assertFalse(widget.parked_windows)

    def test_local_and_tv_geometry_use_only_the_kiosk_content_area(self):
        owner = QWidget(); layout = QVBoxLayout(owner); layout.setContentsMargins(10, 20, 90, 64)
        widget = self.widget(); layout.addWidget(widget)
        self.addCleanup(owner.close)
        owner.resize(1000, 600); owner.show(); self.app.processEvents()
        widget.target = 501
        widget.visible_windows = Mock(return_value={501})
        widget.windows = Mock(return_value={501})
        with patch('mediakiosk.smart_home.QApplication.platformName', return_value='xcb'), \
             patch('mediakiosk.smart_home.place_window', return_value=True) as place, \
             patch('mediakiosk.smart_home.command'), patch('mediakiosk.smart_home.focus_window'):
            widget.place_window()
            expected = QRect(widget.mapToGlobal(QPoint(0, 0)), widget.size())
            place.assert_called_with(501, expected)
            self.assertLess(expected.width(), owner.width())
            tv = QWidget(); tv_layout = QVBoxLayout(tv); tv_layout.setContentsMargins(0, 0, 0, 0)
            tv_layout.addWidget(widget); tv.resize(1600, 900); tv.show(); self.app.processEvents()
            self.addCleanup(tv.close)
            widget.setProperty('external', True)
            widget.place_window()
            self.assertEqual(place.call_args.args[1].size(), tv.size())

    def test_one_instance_survives_parking_and_integration_change_recreates_it(self):
        parking = QWidget()
        self.addCleanup(parking.close)
        with tempfile.TemporaryDirectory() as directory:
            manager = ApplicationManager.__new__(ApplicationManager)
            manager.parking = parking; manager.widgets = {}; manager.specs = {}; manager.active = None
            self.addCleanup(manager.shutdown)
            spec = smart_home_app(sys.executable)
            spec['arguments'] = ['-c', 'import time; time.sleep(20)']
            manager.configure([spec])
            widget = manager.get(spec['id'])
            self.assertIsInstance(widget, SmartHomeApplication)
            self.assertTrue(widget.process.waitForStarted(2000))
            pid = widget.process.processId()
            manager.park(widget, retain=False)
            self.assertIs(manager.get(spec['id']), widget)
            self.assertEqual(widget.process.processId(), pid)
            manager.configure([{**spec, 'integration': None}])
            self.assertNotIn(spec['id'], manager.widgets)
            self.assertEqual(widget.process.state(), QProcess.ProcessState.NotRunning)

    def test_descendant_window_search_is_limited_to_owned_pids(self):
        widget = self.widget()
        with patch('mediakiosk.smart_home.process_tree', return_value={120, 123}), \
             patch('mediakiosk.smart_home.command', side_effect=['501', '502\n503']) as command:
            self.assertEqual(widget.visible_windows(), {501, 502, 503})
            self.assertEqual([call.args[-1] for call in command.call_args_list], ['120', '123'])

    def test_shutdown_cleans_up_foreground_wrapper_child_even_if_parent_exits_first(self):
        import signal
        import time
        with tempfile.TemporaryDirectory() as directory:
            marker = Path(directory)/'ready'
            child_code = ("import os,signal,time; from pathlib import Path; "
                          "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
                          f"Path({str(marker)!r}).write_text(str(os.getpid())); time.sleep(20)")
            wrapper_code = (f"import subprocess,sys; p=subprocess.Popen([sys.executable,'-c',{child_code!r}]); p.wait()")
            spec = smart_home_app(sys.executable)
            spec['arguments'] = ['-c', wrapper_code]
            widget = SmartHomeApplication(spec)
            self.addCleanup(widget.close); self.addCleanup(widget.shutdown)
            self.assertTrue(widget.process.waitForStarted(2000))
            deadline = time.monotonic() + 3
            while not marker.exists() and time.monotonic() < deadline:
                self.app.processEvents()
                time.sleep(.01)
            self.assertTrue(marker.exists())
            pid = int(marker.read_text())
            identity = process_identity(pid)
            try:
                widget.shutdown()
                self.assertEqual(widget.process.state(), QProcess.ProcessState.NotRunning)
                deadline = time.monotonic() + 1
                alive = True
                while time.monotonic() < deadline:
                    try:
                        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
                        alive = fields[0] != 'Z'
                    except OSError:
                        alive = False
                    if not alive:break
                    time.sleep(.01)
                self.assertFalse(alive, 'Foreground wrapper left its Qt child running')
            finally:
                if process_identity(pid) == identity:
                    try:os.kill(pid, signal.SIGKILL)
                    except ProcessLookupError:pass

    def test_stop_does_not_signal_reused_pid(self):
        import signal
        widget = self.widget()
        widget.stopping_descendants = {123: 'original-starttime'}
        with patch('mediakiosk.smart_home.process_identity', return_value='different-starttime'), \
             patch('mediakiosk.smart_home.os.kill') as kill:
            widget.signal_descendants(signal.SIGKILL)
            kill.assert_not_called()
