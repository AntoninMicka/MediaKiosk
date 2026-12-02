import os
import unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QEvent,QPointF
    from PySide6.QtGui import QTouchEvent,QEventPoint
    from mediakiosk.remote import button,TouchpadWidget,MultimediaKeysWidget
    from mediakiosk.input import InputManager
    import test_input as input_fixtures
    QT=True
except ImportError:QT=False


@unittest.skipUnless(QT,'Qt unavailable')
class RemoteTouchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_native_letter_touch_emits_balanced_key_not_just_space(self):
        device=input_fixtures.Device(); manager=InputManager(lambda:True,device)
        key=button('a',30,manager)
        try:
            self.assertTrue(key.event(QTouchEvent(QEvent.Type.TouchBegin)))
            self.assertTrue(key.isDown()); self.assertIn(30,manager.pressed)
            key.event(QTouchEvent(QEvent.Type.TouchEnd))
            self.assertEqual(device.events,[(1,30,1),('SYN',),(1,30,0),('SYN',)])
            self.assertFalse(manager.pressed); self.assertFalse(key.touch_repeat.isActive())
        finally:key.close()

    def test_touch_cancel_releases_key_and_modifier(self):
        device=input_fixtures.Device(); manager=InputManager(lambda:True,device)
        for label,code,modifier in (('a',30,False),('Shift',42,True)):
            key=button(label,code,manager,modifier)
            try:
                key.event(QTouchEvent(QEvent.Type.TouchBegin)); self.assertIn(code,manager.pressed)
                key.event(QTouchEvent(QEvent.Type.TouchCancel)); self.assertNotIn(code,manager.pressed)
            finally:key.close()

    def test_touchpad_native_tap_moves_and_accumulates_scroll(self):
        manager=Mock(); pad=TouchpadWidget(manager)
        # Feed the exact eventFilter input protocol with independent point objects.
        def event(kind,positions):
            return SimpleNamespace(type=lambda:kind,points=lambda:[SimpleNamespace(position=lambda p=p:QPointF(*p)) for p in positions],accept=lambda:None)
        try:
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchBegin,[(10,10)]))
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchEnd,[]))
            self.assertEqual(manager.key.call_args_list[0].args,(272,True))
            self.assertEqual(manager.key.call_args_list[1].args,(272,False))
            manager.reset_mock()
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchBegin,[(10,10)]))
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchUpdate,[(25,20)]))
            manager.relative.assert_called_once_with(15,10)
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchEnd,[])); manager.key.assert_not_called()
            manager.reset_mock()
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchBegin,[(10,10),(20,10)]))
            for y in (12,14,16,18):pad.eventFilter(pad.pad,event(QEvent.Type.TouchUpdate,[(10,y),(20,y)]))
            manager.relative.assert_called_once_with(wheel=-1,horizontal=0)
            pad.eventFilter(pad.pad,event(QEvent.Type.TouchEnd,[])); manager.key.assert_not_called()
        finally:pad.close()

    def test_virtual_capabilities_exclude_gamepad_and_touch_buttons(self):
        dependencies=input_fixtures.InputStartupTests.dependency(None)
        package=dependencies['evdev']; package.ecodes.ecodes.update(KEY_SPACE=57,KEY_UP=103,BTN_TOUCH=330,BTN_GAMEPAD=304)
        package.UInput=Mock(return_value=input_fixtures.Device())
        with patch.dict('sys.modules',dependencies):manager=InputManager(lambda:True)
        try:
            keys=package.UInput.call_args.args[0][1]
            self.assertIn(30,keys); self.assertIn(57,keys); self.assertIn(272,keys)
            self.assertNotIn(304,keys); self.assertNotIn(330,keys)
        finally:manager.close()


    def test_media_touch_dispatches_once_on_release_and_not_on_cancel(self):
        actions=[]; manager=Mock(); panel=MultimediaKeysWidget(manager,actions.append)
        try:
            from PySide6.QtWidgets import QPushButton
            key=next(b for b in panel.findChildren(QPushButton) if b.text()=='▶ / ⏸')
            key.event(QTouchEvent(QEvent.Type.TouchBegin)); self.assertEqual(actions,[])
            key.event(QTouchEvent(QEvent.Type.TouchEnd)); self.assertEqual(actions,[164])
            key.event(QTouchEvent(QEvent.Type.TouchBegin)); key.event(QTouchEvent(QEvent.Type.TouchCancel))
            self.assertEqual(actions,[164]); manager.key.assert_not_called()
        finally:panel.close()
