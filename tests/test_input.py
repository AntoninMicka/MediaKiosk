import unittest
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
