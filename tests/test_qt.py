"""Offscreen UI/process tests, skipped if the current Python has no Qt Widgets."""
import os
import sys
import unittest
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtWidgets import QApplication, QPushButton
    from PySide6.QtCore import QEventLoop, QTimer, QProcess
    from mediakiosk.remote import RemoteControlWidget
    from mediakiosk.external import ExternalApplication
    from mediakiosk.settings import SettingsDialog
    from mediakiosk.config import load
    QT=True
except ImportError:
    QT=False

class Manager:
    error=''; device=True
    def __init__(self):self.pressed=set()
    def key(self,code,down):
        if down:self.pressed.add(code)
        else:self.pressed.discard(code)
    def release_all(self):self.pressed.clear()

@unittest.skipUnless(QT,'PySide6 Widgets unavailable')
class QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def wait(self,ms):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()
    def test_keyboard_size_and_mode_release(self):
        manager=Manager(); remote=RemoteControlWidget(manager)
        self.addCleanup(remote.close)
        remote.setStyleSheet('QWidget{font-size:15px;} QPushButton{padding:6px;min-height:30px;}')
        remote.resize(920,510); remote.tabs.setCurrentIndex(1); remote.show(); self.app.processEvents()
        self.assertLessEqual(remote.width(),920); self.assertLessEqual(remote.height(),510)
        shift=next(b for b in remote.findChildren(QPushButton) if b.text()=='Shift')
        shift.setChecked(True); self.assertIn(42,manager.pressed)
        remote.tabs.setCurrentIndex(0)
        self.assertFalse(shift.isChecked()); self.assertFalse(manager.pressed)
    def test_external_settings_roundtrip(self):
        d=SettingsDialog(load('/nonexistent/mediakiosk.json')); self.addCleanup(d.close)
        d.add_external(); d.executable.setText(sys.executable); d.arguments.setText('["--version"]'); d.commit()
        self.assertEqual(d.apps[-1]['arguments'],['--version'])
        d.select(0); d.select(len(d.apps)-1)
        self.assertEqual(d.executable.text(),sys.executable)
    def test_external_touchpad_restriction_releases_drag_and_restores_tab(self):
        manager=Manager(); remote=RemoteControlWidget(manager)
        self.addCleanup(remote.close)
        index=remote.tabs.indexOf(remote.touchpad)
        remote.tabs.setCurrentIndex(index)
        drag=next(b for b in remote.touchpad.findChildren(QPushButton) if b.isCheckable())
        drag.setChecked(True); self.assertIn(272,manager.pressed)
        remote.set_touchpad_enabled(False)
        self.assertFalse(remote.tabs.isTabEnabled(index))
        self.assertNotEqual(remote.tabs.currentIndex(),index)
        self.assertFalse(drag.isChecked()); self.assertFalse(manager.pressed)
        self.assertTrue(remote.tabs.isTabEnabled(0)); self.assertTrue(remote.tabs.isTabEnabled(1))
        remote.set_touchpad_enabled(True)
        self.assertTrue(remote.tabs.isTabEnabled(index))

    def test_external_pointer_is_blocked_before_focus_or_motion(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        from mediakiosk.window import MainWindow
        e=ExternalApplication({'executable':'/nonexistent/mediakiosk-command','arguments':[]})
        self.addCleanup(e.shutdown); self.addCleanup(e.close)
        window=SimpleNamespace(current=e)
        with patch('mediakiosk.window.command') as command:
            self.assertFalse(MainWindow.pointer_target(window))
            self.assertFalse(MainWindow.move_remote_pointer(window,10,10))
            command.assert_not_called()
    def test_process_restart_and_shutdown(self):
        e=ExternalApplication({'executable':sys.executable,'arguments':['-c','import time; time.sleep(30)']})
        self.addCleanup(e.shutdown); self.addCleanup(e.close)
        self.wait(150); pid=e.process.processId(); self.assertGreater(pid,0)
        e.restart(); self.wait(300)
        self.assertGreater(e.process.processId(),0); self.assertNotEqual(e.process.processId(),pid)
        e.shutdown(); self.assertEqual(e.process.state(),QProcess.ProcessState.NotRunning)
    def test_missing_executable(self):
        e=ExternalApplication({'executable':'/nonexistent/mediakiosk-command','arguments':[]})
        self.addCleanup(e.close); self.addCleanup(e.shutdown); self.wait(150)
        self.assertEqual(e.process.state(),QProcess.ProcessState.NotRunning)
        self.assertFalse(e.window_timer.isActive()); self.assertTrue(e.status.text())

    def test_touchpad_keeps_tv_position_when_physical_touch_returns_locally(self):
        from types import SimpleNamespace
        from unittest.mock import patch, Mock
        from mediakiosk.window import MainWindow
        window=SimpleNamespace(current=None,focus_target=lambda:True,target_id=lambda:42,output_epoch=1,
                               pointer_context=None,pointer_position=None,pointer_bounds=None,
                               virtual_pointer=Mock())
        calls=[]
        def command(*args):
            calls.append(args)
            if args[1]=='getwindowgeometry':return 'X=1024\nY=0\nWIDTH=1920\nHEIGHT=1080'
            if args[1]=='getmouselocation':return 'X=100\nY=100'
            return ''
        with patch('mediakiosk.window.command',side_effect=command):
            self.assertTrue(MainWindow.pointer_target(window))
            self.assertEqual(window.pointer_position,(1984,540))
            self.assertTrue(MainWindow.move_remote_pointer(window,100,50))
            self.assertEqual(window.pointer_position,(2084,590))
            self.assertTrue(MainWindow.pointer_target(window))
            self.assertEqual(calls[-1],('xdotool','mousemove','2084','590'))
            window.virtual_pointer.display_at.assert_called_with((2084,590),(1024,0,1920,1080))
