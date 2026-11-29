import json
import os
from pathlib import Path
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEventLoop,QTimer,QProcessEnvironment,QRect
    from mediakiosk.audio import AudioManager
    from mediakiosk.alsa import MixerState
    from mediakiosk.hardware import EncoderDecoder
    from mediakiosk.cec import cec_arguments,power_state
    QT=True
except ImportError:QT=False

@unittest.skipUnless(QT,'Qt unavailable')
class Stage3QtTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def wait(self,ms=100):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()
    def test_encoder_direction_mute_debounce_and_dropped_sync(self):
        decoder=EncoderDecoder({'step':2,'invert':True})
        self.assertEqual(decoder.decode(2,7,3),(-6,False))
        self.assertEqual(decoder.decode(1,113,1,now=0),(0,True))
        self.assertEqual(decoder.decode(1,113,1,now=.1),(0,False))
        self.assertEqual(decoder.decode(1,113,2,now=1),(0,False))
        self.assertEqual(decoder.decode(1,113,1,now=1),(0,True))
        decoder.decode(0,3,0)
        self.assertEqual(decoder.decode(2,7,3),(0,False))
        decoder.decode(0,0,0)
        self.assertEqual(decoder.decode(2,7,-1),(2,False))
    def test_cec_has_only_explicit_power_commands(self):
        for action in ('inspect','prepare','query','on','off'):
            args=cec_arguments('/dev/cec1',action)
            self.assertFalse(any('active-source' in arg or 'routing' in arg for arg in args))
        self.assertIn('--image-view-on',cec_arguments('/dev/cec1','on'))
        self.assertIn('--standby',cec_arguments('/dev/cec1','off'))
        self.assertRaises(ValueError,cec_arguments,'/dev/cec0; reboot','on')
    def test_cec_standby_evidence(self):
        self.assertEqual(power_state('Report Power Status: pwr-state: standby (0x01)'),'standby')
        self.assertEqual(power_state('pwr-state: on (0x00)'),'on')
        self.assertEqual(power_state('Transmit failed: timeout'),'unknown')
        self.assertEqual(power_state('pwr-state: in-transition-standby-to-on (0x02)'),'unknown')
    def test_late_cec_standby_cannot_affect_a_new_output_session(self):
        from mediakiosk.window import MainWindow
        reasons=[]
        window=SimpleNamespace(external=True,cfg={'cec':{'device':'/dev/cec0','monitorPower':True}},
            cec_context=('/dev/cec0',1),output_epoch=2,fallback_local=reasons.append)
        MainWindow.cec_power(window,'standby'); self.assertFalse(reasons)
        window.cec_context=('/dev/cec0',2)
        MainWindow.cec_power(window,'standby'); self.assertEqual(len(reasons),1)
    def test_audio_startup_readonly_and_device_recovery_drops_pending_write(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); value=root/'value'; value.write_text('90'); log=root/'commands'
            script=root/'amixer'
            script.write_text('''#!/usr/bin/python3
import os,sys,json
from pathlib import Path
root=Path(os.environ['KIOSK_TEST_ROOT'])
with (root/'commands').open('a') as f:f.write(json.dumps(sys.argv[1:])+'\\n')
p=root/'value'; text=p.read_text()
if text=='missing':sys.exit(1)
v=int(text)
if 'sset' in sys.argv and sys.argv[-1].endswith('%'):
 v=int(sys.argv[-1][:-1]); p.write_text(str(v))
print(f'Mono: Playback 10 [{v}%] [on]')
''')
            script.chmod(0o755)
            audio=AudioManager({'card':'','control':'DAC','maxVolume':60}); self.addCleanup(audio.stop)
            env=QProcessEnvironment.systemEnvironment(); env.insert('PATH',d+':'+os.environ.get('PATH','')); env.insert('KIOSK_TEST_ROOT',d)
            audio.proc.setProcessEnvironment(env); audio.poller.stop(); messages=[]; audio.status.connect(messages.append)
            # QProcess resolves its executable using the parent's PATH, so inject only this test's PATH.
            with patch.dict(os.environ,{'PATH':d+':'+os.environ.get('PATH','')}):
                self.wait(); self.assertEqual(audio.state.volume,90)
                self.assertTrue(any('Pozor' in m for m in messages))
                self.assertTrue(all('sget' in json.loads(line) for line in log.read_text().splitlines()))
                audio.adjust_volume(-2); audio.adjust_volume(-2); self.wait()
                self.assertEqual(audio.state.volume,58)
                value.write_text('missing'); audio.poll(); audio.set_volume(50); self.wait()
                self.assertIsNone(audio.state); self.assertIsNone(audio.pending)
                before=len(log.read_text().splitlines()); value.write_text('35'); audio.poll(); self.wait()
                self.assertEqual(audio.state.volume,35)
                self.assertTrue(all('sget' in json.loads(line) for line in log.read_text().splitlines()[before:]))
    def test_hotplug_pins_original_screen_even_with_another_available(self):
        from mediakiosk.window import MainWindow
        original=object(); replacement=object(); reasons=[]
        window=SimpleNamespace(shutting=False,external=True,output_screen=original,fallback_local=reasons.append)
        with patch('mediakiosk.window.QApplication.screens',return_value=[replacement]):
            MainWindow.ensure_screen(window)
        self.assertEqual(reasons,['Vybraný TV výstup není dostupný.'])
    def test_reconnect_never_automatically_returns_to_tv(self):
        from mediakiosk.window import MainWindow
        window=SimpleNamespace(shutting=False,external=False)
        MainWindow.ensure_screen(window)
        self.assertFalse(window.external)
    def test_bare_x11_focus_and_placement(self):
        from mediakiosk.external import focus_window,place_window,park_window
        calls=[]
        def bare(*args):
            calls.append(args)
            if args==('xdotool','getactivewindow'):return None
            if args==('xdotool','getwindowfocus'):return '42'
            return ''
        with patch('mediakiosk.external.command',side_effect=bare),patch('mediakiosk.external.QApplication.platformName',return_value='xcb'):
            self.assertTrue(focus_window(42))
            self.assertTrue(place_window(42,QRect(100,0,1920,1080)))
            self.assertTrue(park_window(42))
        self.assertIn(('xdotool','windowfocus','--sync','42'),calls)
        self.assertIn(('xdotool','windowmove','42','100','0'),calls)
        self.assertIn(('xdotool','windowsize','42','1920','1080'),calls)
        self.assertIn(('xdotool','windowunmap','42'),calls)
        self.assertFalse(any(c[0]=='wmctrl' for c in calls))

    def test_kiosk_window_starts_when_evdev_uinput_is_unwritable(self):
        from test_input import InputStartupTests
        from mediakiosk.window import MainWindow
        from mediakiosk.config import load
        cfg=load('/nonexistent/mediakiosk.json'); cfg['applications']=[]
        # Keep real InputManager and window lifecycle, isolate browser/GPU only.
        with patch.dict('sys.modules',InputStartupTests.dependency('uinput')),patch('mediakiosk.window.ApplicationManager') as manager:
            manager.return_value.specs={}
            window=MainWindow(cfg,windowed=True)
            try:
                window.show_local(); self.app.processEvents()
                self.assertTrue(window.isVisible())
                self.assertIsNone(window.input.device)
                self.assertFalse(window.remote.tabs.isEnabled())
                self.assertIn('/dev/uinput',window.remote.status.text())
                self.assertTrue(window.centralWidget().isVisible())
            finally:window.close(); self.app.processEvents()
