import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(ROOT/'deploy'))
import installer
import system
spec=importlib.util.spec_from_file_location('setup_tv',ROOT/'deploy/setup-tv.py')
setup_tv=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup_tv)
spec=importlib.util.spec_from_file_location('setup_display',ROOT/'deploy/setup-display.py')
setup_display=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup_display)


class TvInstallationTests(unittest.TestCase):
    def test_hat_overlay_preserves_dac_dsi_sections_and_is_idempotent(self):
        source='dtoverlay=vc4-kms-v3d\ndtoverlay=iqaudio-dacplus\n[pi5]\ndisplay_auto_detect=1\n[none]\ndtoverlay=rpi-tv\n'
        changed=setup_tv.hat_config(source)
        self.assertTrue(changed.startswith(source))
        self.assertEqual(changed.count('dtoverlay=rpi-tv'),2) # inactive old entry stays untouched
        self.assertEqual(setup_tv.hat_config(changed),changed)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'config.txt';path.write_text(source)
            self.assertTrue(setup_tv.enable_hat(path))
            self.assertFalse(setup_tv.enable_hat(path))
            self.assertEqual(path.with_name('config.txt.mediakiosk-tv-hat.bak').read_text(),source)

    def test_display_setup_saves_correct_instance_profile_without_changing_other_settings(self):
        from mediakiosk.config import load,save
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'instance/config/mediakiosk/config.json'
            cfg=load('/nonexistent/mediakiosk.json');cfg['liveTV']['tvheadend']['credentialsFile']='/private/keep.json'
            cfg['display']['power']={'backlight':'/sys/class/backlight/keep-panel/bl_power','idleSeconds':900,'powerButton':False}
            save(cfg,path)
            result=setup_display.enable_profile(path)
            self.assertEqual(result['display'],{**cfg['display'],'layout':'pi-touch-display-2','local':'DSI-1-2','external':'HDMI-1'})
            self.assertEqual(result['audio'],cfg['audio'])
            self.assertEqual(result['liveTV'],cfg['liveTV'])
            before=path.read_bytes()
            self.assertEqual(setup_display.enable_profile(path),result)
            self.assertEqual(path.read_bytes(),before)
        output=io.StringIO()
        with patch('sys.stdout',output),patch.object(system.subprocess,'run') as run:
            self.assertEqual(system.main(['setup','--display-layout','--dry-run']),0)
        run.assert_not_called()
        self.assertIn('setup-display.py',output.getvalue())
        self.assertNotIn('apt-get',output.getvalue())
        self.assertNotIn('sudo',output.getvalue())

    def test_installer_tv_is_opt_in_remote_steps_before_reboot(self):
        with patch.object(installer.subprocess,'run') as run:
            installer.main(['--remote','test@host','--with-tv','--with-tvheadend','--tv-hat','--reboot'])
        commands=[c.args[0] for c in run.call_args_list]
        self.assertIn('libmpv2',commands[0][-1])
        self.assertIn('tvheadend',commands[0][-1])
        self.assertIn('--with-tv',commands[1][-1])
        self.assertNotIn('--tv-hat',commands[1][-1])
        self.assertIn('setup-tv.py',commands[2][-1])
        self.assertIn('--permissions',commands[2][-1])
        self.assertIn('--tv-hat',commands[2][-1])
        self.assertIn('shutdown',commands[-1][-1])

    def test_appsteward_tv_setup_does_not_install_legacy_copy_or_modify_layout(self):
        output=io.StringIO()
        with patch('sys.stdout',output),patch.object(system.subprocess,'run') as run:
            self.assertEqual(system.main(['setup','--with-tv','--tvheadend-permissions','--dry-run']),0)
        run.assert_not_called()
        self.assertIn('libmpv2',output.getvalue())
        self.assertNotIn('"tvheadend"',output.getvalue()) # existing backend, no server install requested
        self.assertIn('setup-tv.py',output.getvalue())
        self.assertNotIn('xrandr',output.getvalue())
        self.assertNotIn('manage.py',output.getvalue())
