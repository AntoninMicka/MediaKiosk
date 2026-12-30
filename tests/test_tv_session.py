import unittest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication
from mediakiosk.tv_session import TvSession


class TvSessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.session=TvSession()
        self.ready=[]
        self.session.ready.connect(lambda:self.ready.append(True))
        self.run_patch=patch.object(self.session.cec,'run')
        self.run=self.run_patch.start()

    def tearDown(self):
        self.session.stop(); self.run_patch.stop()

    def test_wake_select_source_then_transfer(self):
        s=self.session
        s.request({'device':'/dev/cec0'})
        self.run.assert_called_with('/dev/cec0','power')
        s.completed('power','pwr-state: standby',True)
        self.run.assert_called_with('/dev/cec0','on')
        s.completed('on','TV on',True)
        self.run.assert_called_with('/dev/cec0','inspect')
        s.completed('inspect','Physical Address : 2.0.0.0',True)
        self.run.assert_called_with('/dev/cec0','input','2.0.0.0')
        s.completed('input','ok',True)
        self.run.assert_called_with('/dev/cec0','source','2.0.0.0')
        self.assertFalse(self.ready)
        s.completed('source','ok',True)
        self.assertEqual(self.ready,[True])

    def test_power_failure_attempts_wakeup(self):
        self.session.request({'device':'/dev/cec0'})
        self.session.completed('power','failure',False)
        self.assertFalse(self.ready)
        self.assertTrue(self.session.pending)
        self.run.assert_called_with('/dev/cec0','on')
        self.session.completed('on','wake failed',False)
        self.assertFalse(self.session.pending)
        self.assertFalse(self.ready)

    def test_idle_deadlines_cancel_on_content_request(self):
        s=self.session
        s.idle({'device':'/dev/cec0'})
        self.assertEqual(s.warn.interval(),300000)
        self.assertEqual(s.sleep.interval(),600000)
        self.assertTrue(s.sleep.isActive())
        s.request({'device':'/dev/cec0'})
        self.assertFalse(s.warn.isActive())
        self.assertFalse(s.sleep.isActive())

    def test_on_tv_does_not_need_wake(self):
        self.session.request({'device':'/dev/cec0'})
        self.session.completed('power','pwr-state: on',True)
        self.run.assert_called_with('/dev/cec0','inspect')

    def test_busy_controller_does_not_leave_transfer_pending(self):
        self.session.cec.running=True
        self.session.request({'device':'/dev/cec0'})
        self.assertFalse(self.session.pending)
        self.run.assert_not_called()
        self.session.cec.running=False

    def test_no_adapter_preserves_manual_transfer(self):
        self.session.request({})
        self.assertEqual(self.ready,[True])
