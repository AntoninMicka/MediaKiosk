import contextlib
import io
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from mediakiosk.config import load,save
from mediakiosk.display_power import DisplayPower
from mediakiosk.display_power_config import validate_settings
from mediakiosk.power_button import ShortPress

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('setup_display_power',ROOT/'deploy/setup-display-power.py')
setup=importlib.util.module_from_spec(spec);spec.loader.exec_module(setup)


class DisplayPowerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_idle_sleep_touch_wake_and_restore_without_touching_outputs(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'bl_power';path.write_text('0\n')
            clock=Mock(return_value=100)
            idle=Mock();idle.milliseconds.return_value=0
            with patch('mediakiosk.display_power.validate_settings'),patch('mediakiosk.display_power.QApplication.platformName',return_value='xcb'),patch('mediakiosk.display_power.X11Idle',return_value=idle),patch('mediakiosk.display_power.time.monotonic',clock):
                control=DisplayPower({'backlight':str(path),'idleSeconds':2})
                try:
                    clock.return_value=103;idle.milliseconds.return_value=3000;control.tick()
                    self.assertTrue(control.asleep);self.assertEqual(path.read_text(),'4\n')
                    idle.milliseconds.return_value=4000;control.tick();self.assertTrue(control.asleep)
                    idle.milliseconds.return_value=1;control.tick()
                    self.assertFalse(control.asleep);self.assertEqual(path.read_text(),'0\n')
                    control.toggle();self.assertTrue(control.asleep)
                    idle.milliseconds.return_value=500;control.tick();self.assertTrue(control.asleep)
                    control.toggle();self.assertFalse(control.asleep)
                    control.toggle();self.assertTrue(control.asleep)
                finally:control.stop()
                self.assertEqual(path.read_text(),'0\n');idle.close.assert_called_once()

    def test_manual_wake_gets_full_idle_interval_and_disabled_timeout_stays_awake(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'bl_power';path.write_text('0')
            idle=Mock();idle.milliseconds.return_value=100000
            with patch('mediakiosk.display_power.validate_settings'),patch('mediakiosk.display_power.QApplication.platformName',return_value='xcb'),patch('mediakiosk.display_power.X11Idle',return_value=idle),patch('mediakiosk.display_power.time.monotonic',return_value=100):
                control=DisplayPower({'backlight':str(path),'idleSeconds':2})
                try:
                    control.toggle();control.toggle();control.tick();self.assertFalse(control.asleep)
                    control.config['idleSeconds']=0;control.awake_until=0;control.tick();self.assertFalse(control.asleep)
                    with patch.object(Path,'write_text',side_effect=PermissionError):
                        self.assertFalse(control.set_sleep(True));self.assertFalse(control.asleep)
                finally:control.stop()

    def test_unavailable_panel_does_not_intercept_power_key(self):
        with patch('mediakiosk.display_power.QApplication.platformName',return_value='xcb'):
            control=DisplayPower({'backlight':'/sys/class/backlight/nonexistent-test/bl_power','powerButton':True})
            self.assertIsNone(control.path);self.assertFalse(control.timer.isActive())
            self.assertEqual(control.button.state(),control.button.ProcessState.NotRunning)
            control.stop()

    def test_unconfigured_dsi_discovers_single_backlight(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'bl_power';path.write_text('0')
            with patch('mediakiosk.display_power.QApplication.platformName',return_value='xcb'),patch('mediakiosk.display_power.Path.glob',return_value=[path]),patch('mediakiosk.display_power.X11Idle',return_value=Mock()):
                control=DisplayPower({})
                try:
                    control.configure({},'DSI-1-2')
                    self.assertEqual(control.path,path)
                    self.assertTrue(control.set_sleep(True))
                    self.assertEqual(path.read_text(),'4\n')
                finally:control.stop()

    def test_ambiguous_backlights_are_not_selected(self):
        with patch('mediakiosk.display_power.Path.glob',return_value=[Path('/one'),Path('/two')]):
            control=DisplayPower({})
            try:
                control.configure({},'DSI-1-2')
                self.assertIsNone(control.path)
                self.assertIn('jednoznačně',control.error)
            finally:control.stop()

    def test_config_and_rules_reject_paths_and_injection(self):
        for path in ['/tmp/bl_power','/sys/class/backlight/../bl_power','/sys/class/backlight/a/bl_power/extra']:
            with self.assertRaises(ValueError):validate_settings({'backlight':path})
        with self.assertRaises(ValueError):validate_settings({'idleSeconds':True})
        with self.assertRaises(ValueError):validate_settings({'powerButton':True})
        with self.assertRaisesRegex(ValueError,'Neplatný název podsvitu:'):setup.rules('panel", RUN+="bad')
        content=setup.rules('11-0045')
        self.assertIn('ATTRS{name}=="pwr_button"',content)
        self.assertNotIn('event0',content)
        self.assertNotIn('logind',content)

    def test_panel_unit_address_is_valid_in_rules_and_saved_config(self):
        name='panel_backlight@1'
        content=setup.rules(name)
        self.assertIn('KERNEL=="panel_backlight@1"',content)
        config={'backlight':'/sys/class/backlight/'+name+'/bl_power','powerButton':True}
        validate_settings(config)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'config.json'
            cfg=load(path);cfg['display']['power']=config
            save(cfg,path)
            self.assertEqual(load(path)['display']['power']['backlight'],config['backlight'])
        for invalid in ['panel@1/other','panel@1*','panel@1"','panel@1\\bad']:
            with self.assertRaises(ValueError):setup.rules(invalid)
            with self.assertRaises(ValueError):validate_settings({'backlight':'/sys/class/backlight/'+invalid+'/bl_power'})

    def test_repeated_setup_preserves_instance_and_replaces_same_rule(self):
        with tempfile.TemporaryDirectory() as d:
            config=Path(d)/'config.json'
            cfg=load(config);cfg['display']['local']='DSI-1-2';save(cfg,config)
            contents=[]
            def run(args,**kwargs):
                if 'install' in args:contents.append(Path(args[-2]).read_text())
                return Mock(returncode=0)
            with patch.object(setup,'discover_backlight',return_value=Path('/sys/class/backlight/panel-test')),patch.object(setup,'power_buttons',return_value=['event-test']),patch.object(setup.os,'getuid',return_value=1000),patch.object(setup.pwd,'getpwuid',return_value=Mock(pw_name='kiosk')),patch.object(setup.subprocess,'run',side_effect=run),contextlib.redirect_stdout(io.StringIO()):
                setup.main(['--config',str(config)])
                first=config.read_bytes()
                setup.main(['--config',str(config)])
            self.assertEqual(config.read_bytes(),first)
            self.assertEqual(contents[0],contents[1])
            self.assertEqual(load(config)['display']['power'],{
                'backlight':'/sys/class/backlight/panel-test/bl_power',
                'idleSeconds':300,'powerButton':True})

    def test_setup_discovery_does_not_guess_between_backlights(self):
        with tempfile.TemporaryDirectory() as d:
            for name in ['panel1','panel2']:
                p=Path(d)/name;p.mkdir();(p/'bl_power').write_text('0')
            with self.assertRaises(ValueError):setup.discover_backlight(root=d)
            self.assertEqual(setup.discover_backlight('panel2',d).name,'panel2')


class PowerButtonTests(unittest.TestCase):
    def test_only_short_complete_press_toggles_once(self):
        decoder=ShortPress()
        self.assertFalse(decoder.feed(1,116,0,0))
        self.assertFalse(decoder.feed(1,116,1,1))
        self.assertFalse(decoder.feed(1,116,2,1.1))
        self.assertTrue(decoder.feed(1,116,0,1.2))
        self.assertFalse(decoder.feed(1,116,0,1.3))
        decoder.feed(1,116,1,2)
        self.assertFalse(decoder.feed(1,116,0,4))
        decoder.feed(1,116,1,5);decoder.feed(0,3,0,5.1)
        self.assertFalse(decoder.feed(1,116,1,5.2))
        self.assertFalse(decoder.feed(1,116,0,5.3))
        decoder.feed(0,0,0,6);decoder.feed(1,116,1,7)
        self.assertTrue(decoder.feed(1,116,0,7.1))
        self.assertFalse(decoder.feed(1,30,1,8))

    def test_helper_releases_device_on_parent_eof(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d);marker=directory/'closed'
            (directory/'evdev.py').write_text('''import os
from pathlib import Path
class InputDevice:
    def __init__(self,path):self.name='pwr_button';self.fd,self.writer=os.pipe()
    def capabilities(self):return {1:[116]}
    def grab(self):pass
    def close(self):
        os.close(self.fd);os.close(self.writer)
        Path('''+repr(str(marker))+''').write_text('released')
def list_devices():return ['test-button']
''')
            env={**os.environ,'PYTHONPATH':d}
            process=subprocess.Popen([sys.executable,'-u',str(ROOT/'mediakiosk/power_button.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
            try:
                import select
                self.assertTrue(select.select([process.stdout],[],[],5)[0])
                self.assertEqual(process.stdout.readline(),b'READY\n')
                process.stdin.close();process.wait(timeout=5)
                self.assertEqual(process.returncode,0)
                self.assertEqual(marker.read_text(),'released')
            finally:
                if process.poll() is None:process.kill();process.wait()
                process.stdout.close();process.stderr.close()
