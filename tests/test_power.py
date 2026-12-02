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

    def test_refresh_handles_protected_rules_directory(self):
        import subprocess,sys
        from types import SimpleNamespace
        spec=importlib.util.spec_from_file_location('setup_power_refresh',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        original=Path.is_file
        def protected(path):
            if str(path).startswith('/etc/polkit-1/rules.d'):raise PermissionError('protected')
            if str(path).endswith('org.freedesktop.login1.policy'):return True
            return original(path)
        for present in (True,False):
            with self.subTest(present=present),patch.object(sys,'argv',['setup-power.py','--refresh']),patch.object(module.os,'getuid',return_value=1000),patch.object(module.pwd,'getpwuid',return_value=SimpleNamespace(pw_name='tonda')),patch.object(Path,'is_file',protected),patch.object(module,'check_authorization') as check,patch.object(module.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'present\n' if present else 'absent\n')) as run:
                module.main()
                first=run.call_args_list[0].args[0]
                self.assertEqual(first[:2],['sudo','/usr/bin/python3'])
                self.assertEqual(first[-1],'/etc/polkit-1/rules.d/60-mediakiosk-power-1000.rules')
                self.assertEqual(check.call_count,1 if present else 0)
                self.assertEqual(run.call_count,3 if present else 1)
                self.assertFalse(any('-m' in call.args[0] and '0755' in call.args[0] for call in run.call_args_list))

    def test_rule_probe_does_not_hide_sudo_failure_as_missing_rule(self):
        import subprocess
        spec=importlib.util.spec_from_file_location('setup_power_probe',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with patch.object(module.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'sudo')):
            with self.assertRaises(subprocess.CalledProcessError):module.installed_rule('/etc/polkit-1/rules.d/test.rules')
