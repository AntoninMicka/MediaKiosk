"""Native migration and activation, isolated from the real desktop and profiles."""
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from mediakiosk.config import load

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('managed_kiosk',ROOT/'deploy/managed.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class ManagedTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.home=Path(temporary.name)/'home';self.home.mkdir()
        self.instance=Path(temporary.name)/'instance'
        for name in ('config','data','state','credentials'):(self.instance/name).mkdir(parents=True,mode=0o700)
        self.wrapper=self.home/'.local/bin/appsteward';self.wrapper.parent.mkdir(parents=True)
        self.wrapper.write_text('#!/bin/sh\nexit 0\n');self.wrapper.chmod(0o700)
        self.launcher=self.wrapper.with_name('mediakiosk')
        self.launcher.write_text('#!/bin/sh\n# MediaKiosk managed launcher\nexec /old/kiosk\n');self.launcher.chmod(0o755)
        self.original=self.launcher.read_bytes()
        self.config=self.home/'.config/mediakiosk/config.json';self.config.parent.mkdir(parents=True)
        self.config.write_text(json.dumps(load('/nonexistent/mediakiosk.json')))
        self.cookie=self.home/'.local/share/mediakiosk/browser/storage/test-cookie'
        self.cookie.parent.mkdir(parents=True);self.cookie.write_text('private-test-login')
        self.autostart=self.home/'.config/autostart/mediakiosk.desktop';self.autostart.parent.mkdir()
        self.autostart.write_text('[Desktop Entry]\n# MediaKiosk managed autostart\nExec=/old/kiosk\n')
        for p in (patch.dict(os.environ,{'APP_INSTANCE':str(self.instance)}),patch.object(m.Path,'home',return_value=self.home),
                  patch.object(m.shutil,'which',return_value=str(self.wrapper)),patch.object(m,'legacy_busy',return_value=False)):
            p.start();self.addCleanup(p.stop)

    def test_import_preserves_legacy_and_updates_do_not_overwrite_new_settings(self):
        (self.cookie.parent/'SingletonSocket').symlink_to('/nonexistent/socket')
        m.activate()
        copied=self.instance/'data/mediakiosk/browser/storage/test-cookie'
        self.assertEqual(copied.read_text(),'private-test-login')
        self.assertFalse((copied.parent/'SingletonSocket').exists())
        self.assertEqual(self.cookie.read_text(),'private-test-login')
        self.assertIn(str(self.instance),self.launcher.read_text())
        target=self.instance/'config/mediakiosk/config.json'
        config=json.loads(target.read_text());config['audio']['maxVolume']=43;target.write_text(json.dumps(config))
        copied.write_text('updated-session')
        m.activate()
        self.assertEqual(json.loads(target.read_text())['audio']['maxVolume'],43)
        self.assertEqual(copied.read_text(),'updated-session')
        self.assertTrue((self.instance/'state/legacy-import.json').is_file())

    def test_deactivation_restores_launcher_but_keeps_both_copies_of_data(self):
        old_autostart=self.autostart.read_bytes()
        m.activate();m.activate();m.deactivate()
        self.assertEqual(self.launcher.read_bytes(),self.original)
        self.assertEqual(self.autostart.read_bytes(),old_autostart)
        self.assertFalse((self.home/'.local/share/applications/mediakiosk.desktop').exists())
        self.assertTrue((self.instance/'data/mediakiosk/browser/storage/test-cookie').is_file())
        self.assertTrue(self.cookie.is_file())
        m.deactivate()

    def test_running_legacy_is_not_copied(self):
        with patch.object(m,'legacy_busy',return_value=True):
            self.assertRaisesRegex(ValueError,'ukonči původní kiosk',m.activate)
        self.assertEqual(self.launcher.read_bytes(),self.original)
        self.assertFalse((self.instance/'state/legacy-import.json').exists())

    def test_existing_target_data_or_unknown_launcher_are_not_overwritten(self):
        target=self.instance/'data/mediakiosk';target.mkdir();(target/'existing').write_text('keep')
        self.assertRaisesRegex(ValueError,'Cílová data již existují',m.activate)
        self.assertEqual((target/'existing').read_text(),'keep')
        self.assertEqual(self.launcher.read_bytes(),self.original)
        (target/'existing').unlink();target.rmdir()
        self.launcher.write_text('#!/bin/sh\nexec /unrelated/app\n')
        self.assertRaisesRegex(ValueError,'Cizí spouštěč',m.activate)
        self.assertFalse((self.instance/'state/legacy-import.json').exists())

    def test_activation_failure_restores_all_changed_entrypoints(self):
        atomic=m.atomic
        def fail(path,*args,**kwargs):
            if path==self.home/'.local/share/applications/mediakiosk.desktop':raise PermissionError('fixture failure')
            return atomic(path,*args,**kwargs)
        with patch.object(m,'atomic',side_effect=fail):self.assertRaises(PermissionError,m.activate)
        self.assertEqual(self.launcher.read_bytes(),self.original)
        self.assertFalse((self.instance/'state/native-activation.json').exists())

    def test_manual_changes_prevent_deactivation(self):
        m.activate();self.launcher.write_text('# manual change\n')
        self.assertRaisesRegex(ValueError,'se změnil',m.deactivate)
        self.assertEqual(self.launcher.read_text(),'# manual change\n')

    def test_plan_is_read_only(self):
        with patch('builtins.print') as output:m.plan()
        plan=json.loads(output.call_args.args[0])
        self.assertFalse(plan['system_services_changed'])
        self.assertEqual(self.launcher.read_bytes(),self.original)
        self.assertEqual(list((self.instance/'state').iterdir()),[])
