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
        self.assertEqual(run.call_count,1)
        call = run.call_args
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
        self.assertEqual(run.call_count,2)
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
