import importlib.util
import io
from pathlib import Path
import subprocess
import sys
import tarfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
with patch.object(sys, 'path', [str(ROOT/'deploy'), *sys.path]):
    spec = importlib.util.spec_from_file_location('installer', ROOT/'deploy/installer.py')
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)


class InstallerTests(unittest.TestCase):
    def test_local_install_and_explicit_autostart(self):
        with patch.object(installer.os, 'getuid', return_value=1000), patch.object(installer.subprocess, 'run') as run:
            installer.main(['--skip-deps','--autostart','--prefix','/tmp/prefix with spaces'])
        calls = [c.args[0] for c in run.call_args_list]
        self.assertIn('install', calls[1])
        self.assertEqual(calls[1][-1], '/tmp/prefix with spaces')
        self.assertIn('enable-autostart',calls[2])
        self.assertFalse(any('sudo' in c for c in calls))

    def test_remote_archive_contains_installer_and_sources(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--skip-deps','--prefix','/tmp/prefix with spaces'])
        self.assertEqual(run.call_count,3)
        call = run.call_args_list[0]
        self.assertTrue(run.call_args_list[-1].args[0][-1].endswith(' refresh'))
        self.assertEqual(call.args[0][:4], ['ssh','-p','22','user@host'])
        self.assertIn("'/tmp/prefix with spaces'",call.args[0][-1])
        with tarfile.open(fileobj=io.BytesIO(call.kwargs['input']), mode='r:gz') as archive:
            self.assertIn('deploy/installer.py',archive.getnames())
            self.assertIn('mediakiosk/routing.py',archive.getnames())

    def test_dependency_failure_does_not_install_application(self):
        with patch.object(installer.os,'getuid',return_value=1000), patch.object(installer.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'apt-get')) as run:
            with self.assertRaises(subprocess.CalledProcessError): installer.main([])
        self.assertEqual(run.call_count,1)

    def test_drm_package_and_remote_flag_are_forwarded(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--with-drm'])
        self.assertEqual(run.call_count,4)
        self.assertIn('libwidevinecdm0',run.call_args_list[0].args[0][-1])
        self.assertIn('--with-drm',run.call_args_list[1].args[0][-1])
        self.assertIn('--skip-deps',run.call_args_list[1].args[0][-1])

    def test_drm_library_checked_before_installing_application(self):
        def fail_check(argv, **kwargs):
            if 'from mediakiosk.drm import find_widevine' in ' '.join(argv):
                raise subprocess.CalledProcessError(2,argv)
        with patch.object(installer.os,'getuid',return_value=1000), patch.object(installer.subprocess,'run',side_effect=fail_check) as run:
            with self.assertRaises(subprocess.CalledProcessError):
                installer.main(['--skip-deps','--with-drm'])
        self.assertFalse(any('install' in c.args[0] for c in run.call_args_list))


    def test_local_reboot_follows_install_and_autostart(self):
        with patch.object(installer.os,'getuid',return_value=1000), patch.object(installer.subprocess,'run') as run:
            installer.main(['--skip-deps','--autostart','--reboot'])
        calls = [c.args[0] for c in run.call_args_list]
        self.assertIn('enable-autostart',calls[-4])
        self.assertEqual(calls[-2][-1],'refresh')
        self.assertEqual(calls[-1],['sudo','shutdown','-r','+1'])

    def test_remote_reboot_uses_separate_terminal_after_transfer(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--port','2222','--skip-deps','--reboot'])
        calls = run.call_args_list
        self.assertEqual(len(calls),4)
        self.assertTrue(calls[2].args[0][-1].endswith(' refresh'))
        self.assertNotIn('--reboot',calls[0].args[0][-1])
        self.assertIn('input',calls[0].kwargs)
        self.assertEqual(calls[3].args[0],['ssh','-t','-p','2222','user@host','sudo shutdown -r +1'])

    def test_failed_install_never_schedules_reboot(self):
        for options in (['--skip-deps','--reboot'],['--remote','user@host','--skip-deps','--reboot']):
            with self.subTest(options=options), patch.object(installer.os,'getuid',return_value=1000), patch.object(installer.subprocess,'run',side_effect=subprocess.CalledProcessError(1,'install')) as run:
                with self.assertRaises(subprocess.CalledProcessError):installer.main(options)
                self.assertEqual(run.call_count,1)
                self.assertFalse(any('shutdown' in str(c.args[0]) for c in run.call_args_list))

    def test_remote_boot_splash_uses_terminal_after_install_before_reboot(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--boot-splash','--reboot','--skip-deps'])
        calls=run.call_args_list
        self.assertEqual(len(calls),4)
        self.assertIn('input',calls[0].kwargs)
        self.assertNotIn('--boot-splash',calls[0].args[0][-1])
        self.assertIn('boot-splash.py',calls[2].args[0][-1]); self.assertIn('-t',calls[2].args[0])
        self.assertIn('shutdown',calls[3].args[0][-1])

    def test_failed_boot_splash_blocks_reboot(self):
        def fail(argv,**kwargs):
            if any('boot-splash.py' in a for a in argv):raise subprocess.CalledProcessError(1,argv)
        with patch.object(installer.os,'getuid',return_value=1000),patch.object(installer.subprocess,'run',side_effect=fail) as run:
            with self.assertRaises(subprocess.CalledProcessError):installer.main(['--skip-deps','--boot-splash','--reboot'])
        self.assertFalse(any('shutdown' in str(c.args[0]) for c in run.call_args_list))

    def test_remote_power_setup_uses_terminal_after_install(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--power-controls','--skip-deps'])
        calls=run.call_args_list
        self.assertEqual(len(calls),3)
        self.assertIn('input',calls[0].kwargs)
        self.assertIn('setup-power.py',calls[1].args[0][-1]); self.assertIn('-t',calls[1].args[0])

    def test_remote_input_setup_is_explicit_and_runs_on_terminal(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--input-controls','--skip-deps'])
        calls=run.call_args_list
        self.assertIn('input',calls[0].kwargs)
        self.assertIn('setup-input.sh',calls[1].args[0][-1])
        self.assertIn('-t',calls[1].args[0]); self.assertTrue(calls[1].args[0][-1].startswith('/bin/sh '))
        self.assertNotIn('--input-controls',calls[0].args[0][-1])

    def test_show_cursor_is_separate_privileged_step_on_remote(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','user@host','--show-cursor','--skip-deps','--reboot'])
        calls=run.call_args_list
        self.assertIn('setup-cursor.py',calls[1].args[0][-1]); self.assertIn('-t',calls[1].args[0])
        self.assertNotIn('--show-cursor',calls[0].args[0][-1])
        self.assertIn('shutdown',calls[-1].args[0][-1])
