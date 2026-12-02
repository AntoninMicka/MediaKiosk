import os
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtWidgets import QApplication,QWidget,QMessageBox
    from mediakiosk.power import PowerDialog,power_command
    QT=True
except ImportError:QT=False


@unittest.skipUnless(QT,'Qt unavailable')
class PowerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_only_allowlisted_actions_without_shell(self):
        self.assertEqual(power_command('reboot')[-3:],['Reboot','b','false'])
        self.assertIn('org.freedesktop.login1',power_command('reboot'))
        self.assertNotIn('sudo',power_command('reboot'))
        with self.assertRaises(ValueError):power_command('reboot; echo bad')

    def test_cancelled_confirmation_never_requests_poweroff(self):
        parent=QWidget(); dialog=PowerDialog(parent)
        try:
            with patch('mediakiosk.power.QMessageBox.question',return_value=QMessageBox.StandardButton.No),patch.object(dialog.controller,'run') as run:
                dialog.choose('poweroff'); run.assert_not_called()
            with patch('mediakiosk.power.QMessageBox.question',return_value=QMessageBox.StandardButton.Yes),patch.object(dialog.controller,'run') as run:
                dialog.choose('reboot'); run.assert_called_once_with('reboot')
        finally:dialog.reject(); parent.close()

    def test_polkit_is_limited_to_named_account_and_power_actions(self):
        spec=importlib.util.spec_from_file_location('setup_power',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        value=module.rule('tonda')
        self.assertIn('subject.user === "tonda"',value)
        self.assertNotIn('ignore-inhibit',value); self.assertNotIn('exec',value)

    def test_setup_checks_capabilities_without_issuing_power_action(self):
        import subprocess
        spec=importlib.util.spec_from_file_location('setup_power_check',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with patch.object(module.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'s "yes"\n')) as run:
            module.check_authorization()
        self.assertEqual([c.args[0][-1] for c in run.call_args_list],['CanReboot','CanPowerOff'])
        with patch.object(module.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'s "challenge"\n','')):
            with self.assertRaises(ValueError):module.check_authorization()
