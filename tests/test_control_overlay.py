"""Independent local dashboard while a different application remains on TV."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import patch, Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtCore import QObject,Signal
    from PySide6.QtWidgets import QApplication,QWidget,QLabel,QVBoxLayout
    from mediakiosk.config import load,new_app,validate
    from mediakiosk.browser import ApplicationManager
    from mediakiosk.live_tv import LiveTvPage
    from mediakiosk.window import MainWindow
    from mediakiosk.smart_home_embedded import embedded_app
    QT=True
except ImportError:
    QT=False


if QT:
    class Audio(QObject):
        changed=Signal(int,bool,bool);available=Signal(bool);status=Signal(str)
        def __init__(self,*args):super().__init__();self.state=None
        def stop(self):pass
        def toggle_mute(self):pass
        def set_volume(self,*args):pass
        def adjust_volume(self,*args):pass
        def configure(self,*args):pass

    class Content(QWidget):
        def __init__(self,spec,parent):
            super().__init__(parent);self.spec=spec;self.placements=[]
            self.view=QLabel(spec['name'],self);QVBoxLayout(self).addWidget(self.view)
        def set_external(self,external):self.placements.append(external)


@unittest.skipUnless(QT,'Qt unavailable')
class ControlOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_tv_menu_activation_reuses_current_application(self):
        window=self.make_window()
        original=window.current
        window.tv_menu_ids=[window.selected]
        window.tv_menu.addItem('Video');window.tv_menu.setCurrentRow(0)
        with patch.object(window,'toggle_display') as transfer:
            window.activate_tv_app()
        transfer.assert_called_once()
        self.assertIs(window.current,original)

    def test_tv_power_item_opens_dialog_on_tv_without_switching_app(self):
        window=self.make_window()
        original=window.current
        window.tv_menu_ids=[window.selected,None]
        window.tv_menu.addItems(['Video','⏻ Vypnout']);window.tv_menu.setCurrentRow(1)
        with patch.object(window,'power_menu') as power,patch.object(window,'toggle_display') as transfer:
            window.activate_tv_app()
        power.assert_called_once_with(on_tv=True)
        transfer.assert_not_called()
        self.assertIs(window.current,original)

    def make_window(self,live=False):
        tv=new_app();tv.update(id='video',name='Video')
        dashboard=embedded_app('/test/library.so','/test/instance');dashboard['id']='dashboard'
        dashboard.pop('canOverlayRemote')  # existing saved dashboard configurations also work
        second=new_app();second.update(id='second',name='Second')
        blocked=new_app();blocked.update(id='blocked',allowExternalDisplay=False)
        cfg=load('/nonexistent/mediakiosk.json');cfg['applications']=[tv,dashboard,second,blocked]
        if live:cfg['liveTV']={'enabled':True}
        def manager(parking,*args):
            result=ApplicationManager.__new__(ApplicationManager)
            result.parking=parking;result.widgets={};result.specs={};result.active=None
            def get(id):
                if id not in result.widgets:
                    spec=result.specs[id]
                    result.widgets[id]=LiveTvPage(spec,parking) if spec['type']=='livetv' else Content(spec,parking)
                result.active=id;return result.widgets[id]
            result.get=get;return result
        fake=SimpleNamespace(device=None,error='',pressed=set(),close=lambda:None,release_all=lambda:None,
                             key=lambda *_:False,relative=lambda *_:False)
        with patch('mediakiosk.window.ApplicationManager',side_effect=manager), \
             patch('mediakiosk.window.AudioManager',Audio),patch('mediakiosk.window.InputManager',return_value=fake):
            window=MainWindow(cfg,windowed=True)
        self.addCleanup(window.close)
        window.external_screen=lambda:None
        window.display_timer.stop();window.cec_timer.stop();window.focus_timer.stop()
        window.show();self.app.processEvents()
        return window

    def on_tv(self,window,id='video'):
        window.select(id);window.external=True;window.place_content();window.tv.show();window.check_buttons()
        return window.current

    def test_logo_can_run_on_touch_without_replacing_tv_application(self):
        window=self.make_window();video=self.on_tv(window)
        logo_id=next(id for id,spec in window.apps.specs.items() if spec['type']=='logo')
        self.assertTrue(window.apps.specs[logo_id]['allowExternalDisplay'])
        window.select(logo_id)
        self.assertIs(window.current,video)
        self.assertEqual(window.control_id,logo_id)
        self.assertTrue(window.external)

    def test_focus_returns_from_touch_to_tv_including_local_overlay(self):
        window=self.make_window();video=self.on_tv(window)
        window.select('dashboard')
        window.activateWindow();window.control_app.view.setFocus();self.app.processEvents()
        window.maintain_tv_focus();self.app.processEvents()
        self.assertIs(QApplication.activeWindow(),window.tv)
        self.assertIs(QApplication.focusWidget(),video.view)

    def test_focus_guard_leaves_dialogs_and_local_only_mode_alone(self):
        window=self.make_window()
        with patch.object(window.tv,'activateWindow') as activate:
            window.maintain_tv_focus();activate.assert_not_called()
        self.on_tv(window)
        for kind in ('activeModalWidget','activePopupWidget'):
            with patch('mediakiosk.window.QApplication.'+kind,return_value=object()),patch.object(window.tv,'activateWindow') as activate:
                window.maintain_tv_focus();activate.assert_not_called()

    def test_dashboard_only_replaces_remote_and_return_preserves_both_instances(self):
        window=self.make_window();video=self.on_tv(window)
        placements=list(video.placements)
        window.select('dashboard');dashboard=window.control_app
        self.assertIs(window.current,video);self.assertEqual(window.selected,'video')
        self.assertEqual(window.control_id,'dashboard');self.assertTrue(window.external)
        self.assertIs(video.parentWidget(),window.tv);self.assertEqual(video.placements,placements)
        self.assertIs(window.content.currentWidget(),window.control_page)
        self.assertIs(dashboard.parentWidget(),window.control_page)
        self.assertTrue(window.buttons['dashboard'].isChecked());self.assertFalse(window.buttons['video'].isChecked())
        self.assertIn('TV',window.buttons['video'].text())
        window.buttons['video'].click()
        self.assertIsNone(window.control_app);self.assertIs(window.current,video)
        self.assertIs(window.content.currentWidget(),window.remote)
        self.assertIs(dashboard.parentWidget(),window.parking)
        window.select('dashboard');self.assertIs(window.control_app,dashboard)
        window.select('video');self.assertIsNone(window.control_app)
        self.assertIs(window.current,video);self.assertEqual(video.placements,placements)

    def test_only_tv_and_opted_in_app_are_enabled_until_tv_returns(self):
        window=self.make_window();video=self.on_tv(window)
        self.assertTrue(window.buttons['video'].isEnabled());self.assertTrue(window.buttons['dashboard'].isEnabled())
        self.assertFalse(window.buttons['second'].isEnabled());self.assertFalse(window.buttons['blocked'].isEnabled())
        window.select('dashboard');dashboard=window.control_app
        window.buttons['second'].click()
        window.select('second')  # programmatic calls cannot bypass the disabled bar either
        window.select('blocked')
        self.assertIs(window.control_app,dashboard);self.assertIs(window.current,video)
        window.return_local()
        self.assertTrue(all(button.isEnabled() for button in window.buttons.values()))
        window.buttons['second'].click()
        self.assertEqual(window.current.spec['id'],'second')
        self.assertIs(window.current.parentWidget(),window.local_page)

    def test_returning_tv_local_closes_overlay_and_keeps_dashboard_session(self):
        window=self.make_window();video=self.on_tv(window)
        window.select('dashboard');dashboard=window.control_app
        window.return_local()
        self.assertFalse(window.external);self.assertIsNone(window.control_app)
        self.assertIs(window.current,video);self.assertIs(video.parentWidget(),window.local_page)
        self.assertIs(window.content.currentWidget(),window.local_page)
        window.select('dashboard')
        self.assertIs(window.current,dashboard);self.assertFalse(window.current.spec['allowExternalDisplay'])

    def test_live_tv_keeps_its_special_remote_and_channel_selection(self):
        window=self.make_window(live=True);video=self.on_tv(window,'live-tv')
        video.selection.set_channels([{'id':'one','name':'One'},{'id':'two','name':'Two'}],'two')
        window.select('dashboard');window.buttons['live-tv'].click()
        self.assertIs(window.content.currentWidget(),window.live_tv_remote)
        self.assertIs(window.live_tv_remote.model,video.selection)
        self.assertEqual(video.selection.index,1)

    def test_settings_preserve_overlay_and_removing_it_restores_remote(self):
        window=self.make_window();video=self.on_tv(window)
        window.select('dashboard');dashboard=window.control_app
        window.apply_apps()
        self.assertTrue(window.external);self.assertIs(window.current,video)
        self.assertIs(window.control_app,dashboard)
        next(a for a in window.cfg['applications'] if a['id']=='dashboard')['enabled']=False
        window.apply_apps()
        self.assertTrue(window.external);self.assertIsNone(window.control_app)
        self.assertIs(window.current,video);self.assertIs(window.content.currentWidget(),window.remote)

    def test_hidden_flag_is_boolean_and_can_be_explicitly_disabled(self):
        window=self.make_window()
        self.assertTrue(window.apps.specs['dashboard']['canOverlayRemote'])
        self.assertFalse(window.apps.specs['video'].get('canOverlayRemote',False))
        dashboard=next(a for a in window.cfg['applications'] if a['id']=='dashboard')
        dashboard['canOverlayRemote']='yes'
        self.assertRaises(ValueError,validate,window.cfg)
        dashboard['canOverlayRemote']=False;validate(window.cfg);window.apply_apps()
        self.on_tv(window)
        self.assertFalse(window.buttons['dashboard'].isEnabled())
        window.select('dashboard')
        self.assertIsNone(window.control_app)

    def test_overlay_blocks_virtual_tv_input(self):
        window=self.make_window();self.on_tv(window);window.select('dashboard')
        self.assertIsNone(window.target_id())
        self.assertFalse(window.focus_target())
        self.assertFalse(window.move_remote_pointer(10,10))
