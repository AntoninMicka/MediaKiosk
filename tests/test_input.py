import unittest
from types import ModuleType,SimpleNamespace
from unittest.mock import Mock,patch
from mediakiosk.input import InputManager

class Device:
    def __init__(self):self.events=[]; self.closed=False
    def write(self,*event):self.events.append(event)
    def syn(self):self.events.append(('SYN',))
    def close(self):self.closed=True

class InputTests(unittest.TestCase):
    def setUp(self):
        self.device=Device(); self.focus=True
        self.manager=InputManager(lambda:self.focus,self.device)
    def test_balanced_keys_and_repeat(self):
        self.manager.key(30,True); self.manager.key(30,True); self.manager.key(30,False)
        self.assertEqual(self.device.events,[(1,30,1),('SYN',),(1,30,2),('SYN',),(1,30,0),('SYN',)])
        self.assertFalse(self.manager.pressed)
    def test_focus_loss_releases_modifiers(self):
        self.manager.key(29,True); self.focus=False; self.manager.key(30,True)
        self.assertIn((1,29,0),self.device.events); self.assertNotIn((1,30,1),self.device.events)
        self.assertFalse(self.manager.pressed)
    def test_release_does_not_need_focus(self):
        self.manager.key(272,True); self.focus=False; self.manager.release_all()
        self.assertIn((1,272,0),self.device.events)
    def test_mouse_and_scroll(self):
        self.manager.relative(3,-2,1,-1)
        self.assertEqual(self.device.events,[(2,0,3),('SYN',),(2,1,-2),('SYN',),(2,8,1),('SYN',),(2,6,-1),('SYN',)])
    def test_pointer_guard(self):
        self.manager.pointer=lambda:False
        self.assertFalse(self.manager.key(272,True)); self.assertFalse(self.manager.relative(10,10))
        self.assertEqual(self.device.events,[])
    def test_close_releases_and_closes(self):
        self.manager.key(42,True); self.manager.close(); self.manager.close()
        self.assertTrue(self.device.closed); self.assertIn((1,42,0),self.device.events)
    def test_device_loss(self):
        def fail(*args):raise OSError('removed')
        self.device.write=fail
        self.assertFalse(self.manager.key(30,True)); self.assertTrue(self.device.closed)
        self.assertFalse(self.manager.pressed)


class InputStartupTests(unittest.TestCase):
    @staticmethod
    def dependency(error):
        class UInputError(Exception):pass
        package=ModuleType('evdev'); module=ModuleType('evdev.uinput')
        module.UInputError=UInputError
        package.ecodes=SimpleNamespace(ecodes={'KEY_A':30,'BTN_LEFT':272},KEY_MAX=767,
            EV_KEY=1,EV_REL=2,REL_X=0,REL_Y=1,REL_WHEEL=8,REL_HWHEEL=6)
        package.UInput=Mock(side_effect=UInputError('"/dev/uinput" cannot be opened for writing') if error=='uinput' else error)
        return {'evdev':package,'evdev.uinput':module}
    def test_evdev_verification_error_disables_remote_instead_of_crashing(self):
        with patch.dict('sys.modules',self.dependency('uinput')):
            manager=InputManager(lambda:True)
        self.assertIsNone(manager.device); self.assertIn('/dev/uinput',manager.error)
        self.assertFalse(manager.key(30,True)); self.assertFalse(manager.relative(10,10))
        manager.release_all(); manager.close()
    def test_os_permission_error_also_disables_remote(self):
        with patch.dict('sys.modules',self.dependency(PermissionError('permission denied'))):
            manager=InputManager(lambda:True)
        self.assertIsNone(manager.device); self.assertIn('permission denied',manager.error)
    def test_missing_evdev_still_disables_remote(self):
        with patch.dict('sys.modules',{'evdev':None}):manager=InputManager(lambda:True)
        self.assertIsNone(manager.device); self.assertTrue(manager.error)
    def test_unexpected_programming_error_is_not_suppressed(self):
        with patch.dict('sys.modules',self.dependency(ValueError('invalid capability'))):
            self.assertRaises(ValueError,InputManager,lambda:True)

class RemoteMotionTests(unittest.TestCase):
    def test_motion_adapter_does_not_duplicate_relative_movement(self):
        device=Device(); motion=Mock(return_value=True)
        manager=InputManager(lambda:True,device,motion=motion)
        self.assertTrue(manager.relative(10,20,wheel=1))
        motion.assert_called_once_with(10,20)
        self.assertEqual(device.events,[(2,8,1),('SYN',)])
