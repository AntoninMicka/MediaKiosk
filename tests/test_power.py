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
        self.assertEqual(power_command('reboot'),['sudo','-n','/usr/bin/systemctl','--no-ask-password','reboot'])
        with self.assertRaises(ValueError):power_command('reboot; echo bad')

    def test_cancelled_confirmation_never_requests_poweroff(self):
        parent=QWidget(); dialog=PowerDialog(parent)
        try:
            with patch('mediakiosk.power.QMessageBox.exec',return_value=QMessageBox.StandardButton.No),patch.object(dialog.controller,'run') as run:
                dialog.choose('poweroff'); run.assert_not_called()
            with patch('mediakiosk.power.QMessageBox.exec',return_value=QMessageBox.StandardButton.Yes),patch.object(dialog.controller,'run') as run:
                dialog.choose('reboot'); run.assert_called_once_with('reboot')
        finally:dialog.reject(); parent.close()

    def test_display_actions_use_configured_controllers(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        parent=QWidget()
        parent.cfg={'cec':{'device':'/dev/cec2'}}
        parent.display_power=SimpleNamespace(path='/test/backlight',set_sleep=Mock(return_value=True),config={'idleSeconds':300})
        dialog=PowerDialog(parent)
        try:
            with patch.object(dialog.cec,'run') as run:
                dialog.tv_power('on'); run.assert_called_once_with('/dev/cec2','on')
            with patch.object(dialog,'accept') as close:
                dialog.touch_power(True);close.assert_called_once()
            parent.display_power.set_sleep.assert_called_once_with(True)
            with patch.object(dialog,'accept') as close:
                dialog.touch_power(False);close.assert_called_once()
            self.assertGreater(parent.display_power.awake_until,0)
        finally:dialog.reject(); parent.close()

    def test_tv_closes_menu_without_stopping_pending_cec(self):
        parent=QWidget();parent.cfg={'cec':{'device':'/dev/cec2'}}
        dialog=PowerDialog(parent)
        controller=dialog.cec
        try:
            def run(*args):controller.running=True
            with patch.object(controller,'run',side_effect=run),patch.object(controller,'stop') as stop:
                dialog.tv_power('on')
                self.assertTrue(dialog.finished_menu)
                stop.assert_not_called()
                controller.completed.emit('on','TV potvrdila zapnutý stav.',True)
        finally:controller.running=False;controller.stop();parent.close()

    def test_touch_failure_is_explained_and_keeps_menu_open(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        parent=QWidget();parent.display_power=SimpleNamespace(path=None,set_sleep=Mock(return_value=False),error='Chybí oprávnění')
        dialog=PowerDialog(parent)
        try:
            with patch.object(dialog,'accept') as close:
                dialog.touch_power(True);close.assert_not_called()
            self.assertIn('Chybí oprávnění',dialog.status.text())
        finally:dialog.reject();parent.close()

    def test_sudoers_grants_only_two_fixed_commands_to_numeric_uid(self):
        spec=importlib.util.spec_from_file_location('setup_power',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        value=module.sudoers_rule(1000)
        self.assertIn('#1000 ALL=(root) NOPASSWD:',value)
        self.assertEqual(value.count('/usr/bin/systemctl --no-ask-password'),2)
        self.assertNotIn('*',value); self.assertNotIn('--force',value)
        with self.assertRaises(ValueError):module.sudoers_rule(0)

    def test_setup_only_lists_permissions_and_reports_actual_error(self):
        import subprocess
        spec=importlib.util.spec_from_file_location('setup_power_check',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with patch.object(module.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'allowed')) as run:
            module.check_authorization()
        for call in run.call_args_list:
            self.assertEqual(call.args[0][:4],['sudo','-n','-l','--'])
        with patch.object(module.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','specific policy failure')):
            with self.assertRaisesRegex(ValueError,'specific policy failure'):module.check_authorization()

    def test_refresh_handles_protected_rules_directory(self):
        import subprocess,sys
        from types import SimpleNamespace
        spec=importlib.util.spec_from_file_location('setup_power_refresh',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        original=Path.is_file
        def protected(path):
            if str(path).startswith(('/etc/polkit-1/rules.d','/etc/sudoers.d')):raise PermissionError('protected')
            if str(path)=='/usr/bin/systemctl':return True
            return original(path)
        for present in (True,False):
            with self.subTest(present=present),patch.object(sys,'argv',['setup-power.py','--refresh']),patch.object(module.os,'getuid',return_value=1000),patch.object(module.pwd,'getpwuid',return_value=SimpleNamespace(pw_name='tonda')),patch.object(Path,'is_file',protected),patch.object(module,'check_authorization') as check,patch.object(module.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'present\n' if present else 'absent\n')) as run:
                module.main()
                first=run.call_args_list[0].args[0]
                self.assertEqual(first[:2],['sudo','/usr/bin/python3'])
                self.assertEqual(first[-1],'/etc/sudoers.d/mediakiosk-power-1000')
                self.assertEqual(check.call_count,1 if present else 0)
                self.assertEqual(run.call_count,5 if present else 2)
                self.assertFalse(any('-m' in call.args[0] and '0755' in call.args[0] for call in run.call_args_list))

    def test_rule_probe_does_not_hide_sudo_failure_as_missing_rule(self):
        import subprocess
        spec=importlib.util.spec_from_file_location('setup_power_probe',Path(__file__).resolve().parent.parent/'deploy/setup-power.py')
        module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        with patch.object(module.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'sudo')):
            with self.assertRaises(subprocess.CalledProcessError):module.installed_rule('/etc/polkit-1/rules.d/test.rules')
