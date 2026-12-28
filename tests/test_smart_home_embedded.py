import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtCore import qVersion
    from PySide6.QtWidgets import QApplication, QWidget
    from mediakiosk.config import load,validate
    from mediakiosk.settings import SettingsDialog
    from mediakiosk.browser import ApplicationManager
    from mediakiosk.smart_home import smart_home_app
    from mediakiosk.smart_home_embedded import embedded_app,resolve_options,load_library,SmartHomeDashboard
    QT=True
except ImportError:
    QT=False


@unittest.skipUnless(QT,'Qt unavailable')
class EmbeddedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_explicit_instance_and_descriptor_resolve_without_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); library=root/'libsmart-home-dashboard.so'; library.touch()
            descriptor=root/'dashboard.json'
            descriptor.write_text(json.dumps({'schema':1,'library':str(library),'instanceDirectory':str(root/'smart-home')}))
            spec=embedded_app(descriptor)
            path,options=resolve_options(spec)
            self.assertEqual(path,library)
            self.assertEqual(options,{'instanceDirectory':str(root/'smart-home'),'screen':'unlimited','offline':False})
            self.assertFalse(spec['allowExternalDisplay'])
            cfg=load('/nonexistent/mediakiosk.json');cfg['applications'].append(spec);validate(cfg)
            descriptor.write_text('{"schema":1,"library":null}')
            self.assertRaises(ValueError,resolve_options,spec)
            descriptor.write_text(json.dumps({'schema':1,'library':str(library),'instanceDirectory':'relative'}))
            self.assertRaises(ValueError,resolve_options,spec)

    def test_incompatible_qt_is_rejected_before_creating_a_widget(self):
        library=Mock()
        library.smart_home_dashboard_abi.return_value=b'1'
        library.smart_home_dashboard_qt_version.return_value=b'0.0.0'
        with patch('mediakiosk.smart_home_embedded._libraries',{}),patch('mediakiosk.smart_home_embedded.ctypes.CDLL',return_value=library):
            self.assertRaisesRegex(ValueError,'kiosk Qt',load_library,Path('/fake/library.so'))
        library.smart_home_dashboard_create.assert_not_called()

    def test_settings_convert_phase1_without_duplicating_application(self):
        cfg=load('/nonexistent/mediakiosk.json');old=smart_home_app('/fake/launch')
        old['allowExternalDisplay']=True  # saved first-phase configurations are still accepted
        cfg['applications'].append(old)
        dialog=SettingsDialog(cfg);self.addCleanup(dialog.close)
        dialog.items.setCurrentRow(len(dialog.apps)-1)
        count=len(dialog.apps)
        with patch('mediakiosk.settings.QFileDialog.getOpenFileName',return_value=('/fake/lib.so','')):
            dialog.add_smart_home()
        self.assertEqual(len(dialog.apps),count)
        self.assertEqual(dialog.apps[-1]['id'],old['id'])
        self.assertEqual(dialog.apps[-1]['type'],'embedded')
        self.assertFalse(dialog.external.isChecked());self.assertFalse(dialog.external.isEnabled())
        dialog.instance.setText('/smart-home-instance');dialog.offline.setChecked(True);dialog.commit()
        self.assertEqual(dialog.apps[-1]['instanceDirectory'],'/smart-home-instance')
        self.assertTrue(dialog.apps[-1]['offline']);validate(dialog.cfg)
        dialog.items.setCurrentRow(0)
        self.assertTrue(dialog.external.isEnabled())

    def test_invalid_library_is_a_visible_error_and_old_tv_permission_is_disabled(self):
        cfg=load('/nonexistent/mediakiosk.json')
        spec=embedded_app('/nonexistent/lib.so','/smart-home-instance');spec['allowExternalDisplay']=True
        parking=QWidget();self.addCleanup(parking.close)
        manager=ApplicationManager.__new__(ApplicationManager)
        manager.parking=parking;manager.widgets={};manager.specs={};manager.active=None
        self.addCleanup(manager.shutdown)
        manager.configure([spec]);widget=manager.get(spec['id'])
        self.assertIsInstance(widget,SmartHomeDashboard)
        self.assertIsNone(widget.native)
        self.assertIn('Domácnost nelze načíst',widget.status.text())
        self.assertFalse(widget.spec['allowExternalDisplay'])
        manager.park(widget,retain=False)
        self.assertIs(manager.get(spec['id']),widget)
        manager.configure([{**spec,'libraryPath':'/another/library.so'}])
        self.assertNotIn(spec['id'],manager.widgets)
