import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QDialog,QLineEdit
from mediakiosk.config import load
from mediakiosk.settings import SettingsDialog
from mediakiosk.tvh_config import default_credentials_path,store_credentials,credentials


class TvCredentialsSettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_instance_secret_path_private_permissions_and_atomic_replace(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'APP_CREDENTIALS_DIR':d+'/instance/credentials'}):
            path=default_credentials_path()
            store_credentials('test-user','test-password')
            self.assertEqual(path,Path(d)/'instance/credentials/tvheadend.json')
            self.assertEqual(path.stat().st_mode & 0o777,0o600)
            self.assertEqual(credentials({'credentialsFile':str(path)}),('test-user','test-password'))
            store_credentials('new-user','new-password')
            self.assertEqual(credentials({'credentialsFile':str(path)}),('new-user','new-password'))
            self.assertEqual(list(path.parent.iterdir()),[path])

    def test_symlink_is_rejected_without_overwriting_target(self):
        with tempfile.TemporaryDirectory() as d:
            target=Path(d)/'original';target.write_text('keep')
            link=Path(d)/'credentials';link.symlink_to(target)
            with self.assertRaises(ValueError):store_credentials('test','test-password',link)
            self.assertEqual(target.read_text(),'keep')

    def test_settings_save_secret_separately_and_cancel_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{'APP_CREDENTIALS_DIR':d+'/credentials'}):
            cfg=load('/nonexistent/mediakiosk.json')
            dialog=SettingsDialog(cfg);self.addCleanup(dialog.close)
            self.assertEqual(dialog.tvh_password.echoMode(),QLineEdit.EchoMode.Password)
            dialog.tvh_store_credentials.setChecked(True)
            dialog.tvh_username.setText('test-user');dialog.tvh_password.setText('test-password')
            dialog.reject()
            self.assertFalse(default_credentials_path().exists())
            dialog=SettingsDialog(cfg);self.addCleanup(dialog.close)
            dialog.tvh_store_credentials.setChecked(True)
            dialog.tvh_username.setText('test-user');dialog.tvh_password.setText('test-password')
            dialog.accept()
            self.assertEqual(dialog.result(),QDialog.DialogCode.Accepted)
            path=dialog.cfg['liveTV']['tvheadend']['credentialsFile']
            self.assertEqual(credentials({'credentialsFile':path}),('test-user','test-password'))
            self.assertNotIn('test-password',json.dumps(dialog.cfg))
            self.assertNotIn('test-user',json.dumps(dialog.cfg))
            self.assertEqual(dialog.tvh_password.text(),'')

    def test_display_profile_selects_dsi_and_hdmi_and_survives_settings_save(self):
        cfg=load('/nonexistent/mediakiosk.json')
        dialog=SettingsDialog(cfg);self.addCleanup(dialog.close)
        dialog.display_layout.setCurrentIndex(dialog.display_layout.findData('pi-touch-display-2'))
        self.assertEqual(dialog.local.currentData(),'DSI-1-2')
        self.assertEqual(dialog.tv.currentData(),'HDMI-1')
        dialog.accept()
        self.assertEqual(dialog.cfg['display'],{'local':'DSI-1-2','external':'HDMI-1','layout':'pi-touch-display-2',
            'power':{'backlight':'','idleSeconds':300,'powerButton':False}})

    def test_cec_receiver_is_opt_in_and_saved_with_selected_adapter(self):
        cfg=load('/nonexistent/mediakiosk.json')
        dialog=SettingsDialog(cfg);self.addCleanup(dialog.close)
        self.assertFalse(dialog.cec_receive.isChecked())
        dialog.cec_device.setCurrentText('/dev/cec2');dialog.cec_receive.setChecked(True)
        self.assertTrue(dialog.cec.receive_keys)
        dialog.accept()
        self.assertEqual(dialog.cfg['cec'],{'device':'/dev/cec2','monitorPower':False,'receiveKeys':True})

    def test_empty_new_username_keeps_existing_credentials_and_dialog_open(self):
        with tempfile.TemporaryDirectory() as d:
            path=store_credentials('old','old-password',Path(d)/'tvh.json')
            cfg=load('/nonexistent/mediakiosk.json');cfg['liveTV']['tvheadend']['credentialsFile']=str(path)
            dialog=SettingsDialog(cfg);self.addCleanup(dialog.close)
            dialog.tvh_store_credentials.setChecked(True);dialog.tvh_password.setText('new-password')
            with patch('mediakiosk.settings.QMessageBox.warning') as warning:dialog.accept()
            warning.assert_called_once()
            self.assertNotEqual(dialog.result(),QDialog.DialogCode.Accepted)
            self.assertEqual(credentials({'credentialsFile':str(path)}),('old','old-password'))
