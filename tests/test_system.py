"""System provisioning is tested with subprocesses replaced, never on this host."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('kiosk_system', ROOT / 'deploy/system.py')
system = importlib.util.module_from_spec(spec)
spec.loader.exec_module(system)


class SystemTests(unittest.TestCase):
    def run_setup(self, *arguments):
        with patch.object(system.os, 'getuid', return_value=1000), patch.object(system.subprocess, 'run') as run:
            code = system.main(list(arguments))
        return code, [call.args[0] for call in run.call_args_list]

    def test_setup_preserves_legacy_capabilities_without_installing_another_copy(self):
        code, commands = self.run_setup('setup', '--dependencies', '--with-drm', '--input-controls',
                                        '--power-controls', '--show-cursor', '--boot-splash')
        self.assertEqual(code, 0)
        self.assertEqual(commands[0], ['sudo', 'apt-get', 'update'])
        for package in ('libwidevinecdm0', 'python3-pyside6.qtwebenginewidgets', 'plymouth', 'initramfs-tools'):
            self.assertIn(package, commands[1])
        self.assertIn('find_widevine', commands[2][-1])
        self.assertEqual([Path(c[1]).name for c in commands[3:]],
                         ['setup-input.sh', 'setup-power.py', 'setup-cursor.py', 'boot-splash.py'])
        self.assertFalse(any('manage.py' in ' '.join(c) or 'installer.py' in ' '.join(c) for c in commands))
        self.assertFalse(any('shutdown' in c or 'reboot' in c for c in commands))

    def test_display_power_has_explicit_idempotent_setup_after_layout(self):
        code, commands=self.run_setup('setup','--display-layout','--display-power')
        self.assertEqual(code,0)
        self.assertIn('python3-evdev',commands[1]);self.assertIn('libxss1',commands[1])
        self.assertEqual(commands[-2:],[system.helper('setup-display.py'),system.helper('setup-display-power.py')])

    def test_unselected_steps_are_never_enabled(self):
        code, commands = self.run_setup('setup', '--input-controls')
        self.assertEqual(code, 0)
        self.assertEqual(commands, [system.helper('setup-input.sh')])
        code, commands = self.run_setup('setup')
        self.assertEqual(code, 2)
        self.assertEqual(commands, [])
        code, commands = self.run_setup('refresh')
        self.assertEqual(code, 0)
        self.assertEqual(commands, [system.helper('setup-power.py', '--refresh'),
                                    system.helper('boot-splash.py', 'refresh')])

    def test_failures_stop_later_system_steps(self):
        with patch.object(system.os, 'getuid', return_value=1000), patch.object(system.subprocess, 'run',
                side_effect=subprocess.CalledProcessError(1, 'apt-get')) as run:
            self.assertEqual(system.main(['setup', '--dependencies', '--boot-splash']), 2)
            self.assertEqual(run.call_count, 1)

    def test_dry_run_and_help_do_not_call_system_helpers(self):
        with patch.object(system.subprocess, 'run') as run, contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(system.main(['setup', '--boot-splash', '--dry-run']), 0)
            commands = json.loads(out.getvalue())
            self.assertEqual(commands[-1], system.helper('boot-splash.py', 'install'))
            with self.assertRaises(SystemExit) as result:
                system.main(['setup', '--help'])
            self.assertEqual(result.exception.code, 0)
            run.assert_not_called()

    def test_restore_uses_existing_backup_aware_helpers(self):
        for component, arguments in [('power', ('setup-power.py', '--remove')),
                                     ('cursor', ('setup-cursor.py', 'restore')),
                                     ('boot-splash', ('boot-splash.py', 'restore'))]:
            with self.subTest(component=component):
                code, commands = self.run_setup('restore', component)
                self.assertEqual(code, 0)
                self.assertEqual(commands, [system.helper(*arguments)])
        with patch.object(system.os, 'getuid', return_value=0), patch.object(system.subprocess, 'run') as run:
            self.assertEqual(system.main(['setup', '--input-controls']), 2)
            run.assert_not_called()

    def test_status_is_readonly_and_distinguishes_unreadable_state(self):
        with patch.object(system.subprocess, 'run') as run, patch.object(system.Path, 'stat',
                side_effect=PermissionError('unreadable')), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(system.main(['status']), 0)
            result = json.loads(out.getvalue())
            self.assertEqual(result['boot_splash_backup']['state'], 'unknown')
            self.assertEqual(result['cursor_backup']['state'], 'unknown')
            self.assertEqual(result['uinput']['state'], 'unknown')
            run.assert_not_called()

    def test_boot_backup_detects_changes_without_exposing_original_contents(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            boot = root / 'cmdline.txt'; boot.write_text('configured')
            backup = root / 'backup.json'
            backup.write_text(json.dumps({'originals': {str(boot): 'private original'},
                'installed': {str(boot): hashlib.sha256(boot.read_bytes()).hexdigest()}}))
            result = system.backup_status(backup)
            self.assertEqual(result['files'][str(boot)], 'matches')
            self.assertNotIn('private original', json.dumps(result))
            boot.write_text('manual edit')
            self.assertEqual(system.backup_status(backup)['files'][str(boot)], 'changed')
            boot.unlink()
            self.assertEqual(system.backup_status(backup)['files'][str(boot)], 'missing')
