import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEventLoop,QTimer
    from mediakiosk.cec import CecController,cec_arguments
    from mediakiosk.tv_remote import TvRemoteDialog,physical_address
    QT=True
except ImportError:QT=False


@unittest.skipUnless(QT,'Qt unavailable')
class TvRemoteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def wait(self,ms=200):
        loop=QEventLoop(); QTimer.singleShot(ms,loop.quit); loop.exec()

    def test_wakeup_uses_explicit_on_and_release_not_toggle_or_routing(self):
        args=cec_arguments('/dev/cec1','on')
        self.assertIn('--playback',args)
        self.assertIn('--image-view-on',args); self.assertIn('--text-view-on',args)
        self.assertIn('ui-cmd=0x6d',args)
        self.assertEqual(args[-1],'--user-control-released')
        self.assertFalse(any('active-source' in a or 'stream-path' in a for a in args))

    def test_inputs_and_keys_are_validated(self):
        self.assertIn('--set-stream-path',cec_arguments('/dev/cec0','input','2.1.0.0'))
        self.assertIn('--active-source',cec_arguments('/dev/cec0','source','3.0.0.0'))
        for value in ('0.0.0.0','f.f.f.f','1.0.1.0','1.0.0.0; reboot','1234','-x'):
            with self.assertRaises(ValueError):cec_arguments('/dev/cec0','input',value)
        for key in ('up','inputs','volume-up','ok','back'):
            self.assertEqual(cec_arguments('/dev/cec0','key',key)[-1],'--user-control-released')
        with self.assertRaises(ValueError):cec_arguments('/dev/cec0','key','power-toggle')

    def test_wakeup_verifies_status_and_keeps_busy_during_wait(self):
        with tempfile.TemporaryDirectory() as d:
            script=Path(d)/'cec-ctl'; log=Path(d)/'calls'
            script.write_text('#!/usr/bin/python3\nimport sys\nfrom pathlib import Path\nwith Path('+repr(str(log))+').open("a") as f:f.write(" ".join(sys.argv[1:])+"\\n")\nif "--give-device-power-status" in sys.argv:print("Report Power Status: pwr-state: on (0x00)")\n')
            script.chmod(0o755)
            with patch.dict(os.environ,{'PATH':d+':'+os.environ.get('PATH','')}):
                cec=CecController(); cec.wake_timer.setInterval(20)
                done=[]; busy=[]; power=[]
                cec.completed.connect(lambda *args:done.append(args)); cec.busy.connect(busy.append); cec.power.connect(power.append)
                try:
                    self.assertFalse(log.exists())
                    cec.run('/dev/cec0','on'); self.wait(400)
                    self.assertEqual(len(log.read_text().splitlines()),2)
                    self.assertEqual(busy,[True,False])
                    self.assertEqual(done[0][0],'on'); self.assertTrue(done[0][2])
                    self.assertIn('TV potvrdila',done[0][1])
                    self.assertEqual(power,[])  # wake checks must not trigger standby fallback
                finally:cec.stop()

    def test_remote_is_available_without_uinput_and_only_routes_on_click(self):
        dialog=TvRemoteDialog({'device':'/dev/cec0'})
        try:
            self.assertTrue(all(b.isEnabled() for b in dialog.buttons))
            with patch.object(dialog.cec,'run') as run:
                self.assertFalse(run.called)
                dialog.send('input')
                run.assert_called_once_with('/dev/cec0','input','1.0.0.0')
            self.assertEqual(physical_address('Physical Address : 3.0.0.0'),'3.0.0.0')
            self.assertIsNone(physical_address('No physical address'))
        finally:dialog.reject()
