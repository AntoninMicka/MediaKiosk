import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from mediakiosk.displays import drm_connectors, output_loss_reason
from mediakiosk.config import load,validate

ROOT=Path(__file__).resolve().parent.parent

class DisplayTests(unittest.TestCase):
    def test_drm_identity_and_loss(self):
        with tempfile.TemporaryDirectory() as d:
            output=Path(d)/'card0-HDMI-A-1'; output.mkdir()
            (output/'status').write_text('connected'); (output/'edid').write_bytes(b'original TV')
            before=drm_connectors(d)
            self.assertEqual(output_loss_reason('HDMI-1',before,before),'')
            (output/'edid').write_bytes(b'other TV')
            self.assertIn('EDID',output_loss_reason('HDMI-1',before,drm_connectors(d)))
            (output/'status').write_text('disconnected')
            self.assertIn('odpojen',output_loss_reason('HDMI-1',before,drm_connectors(d)))
            self.assertTrue(output_loss_reason('HDMI-1',before,{}))
    def test_missing_evidence_is_not_disconnection(self):
        self.assertEqual(output_loss_reason('unknown',{},{}),'')
    def test_unreadable_drm_snapshot_is_not_disconnection(self):
        baseline={'HDMI-1':{'status':'connected','edid':'abc'}}
        with patch('mediakiosk.displays.os.listdir',side_effect=OSError(24,'Too many open files')):
            snapshot=drm_connectors()
        self.assertIsNone(snapshot)
        self.assertEqual(output_loss_reason('HDMI-1',baseline,snapshot),'')
        with tempfile.TemporaryDirectory() as d:
            (Path(d)/'card0-HDMI-A-1').mkdir()
            self.assertEqual(output_loss_reason('HDMI-1',baseline,drm_connectors(d)),'')

    def test_ambiguous_cards(self):
        with tempfile.TemporaryDirectory() as d:
            for card in (0,1):
                output=Path(d)/f'card{card}-HDMI-A-1'; output.mkdir(); (output/'status').write_text('connected')
            self.assertIsNone(drm_connectors(d)['HDMI-1'])

class OperationsConfigTests(unittest.TestCase):
    def test_legacy_config_is_supported(self):
        cfg=load('/nonexistent/mediakiosk.json'); cfg.pop('hardware',None); cfg.pop('cec',None); validate(cfg)
    def test_reject_invalid_hardware_and_cec(self):
        for device in ['/tmp/file','/dev/input/../other','/dev/input/bad\0']:
            cfg=load('/nonexistent/mediakiosk.json'); cfg['hardware']={'device':device}
            self.assertRaises(ValueError,validate,cfg)
        cfg=load('/nonexistent/mediakiosk.json'); cfg['cec']={'device':'/dev/cec0; reboot'}
        self.assertRaises(ValueError,validate,cfg)

class DeploymentTests(unittest.TestCase):
    def test_install_autostart_upgrade_uninstall_preserves_data(self):
        with tempfile.TemporaryDirectory(prefix='kiosk test ') as d:
            env=dict(os.environ,XDG_CONFIG_HOME=d+'/config',XDG_STATE_HOME=d+'/state',XDG_RUNTIME_DIR=d+'/runtime')
            prefix=Path(d)/'prefix with spaces'
            def run(action):
                return subprocess.run([sys.executable,str(ROOT/'deploy/manage.py'),action,'--prefix',str(prefix)],env=env,capture_output=True,text=True,check=True)
            cfg=Path(d)/'config/mediakiosk/config.json'; cfg.parent.mkdir(parents=True); cfg.write_text('keep data')
            browser=prefix/'share/mediakiosk/browser/storage/cookies'; browser.parent.mkdir(parents=True); browser.write_text('session')
            run('install'); run('enable-autostart'); run('install')
            desktop=Path(d)/'config/autostart/mediakiosk.desktop'
            self.assertIn('Exec="'+str(prefix/'bin/mediakiosk')+'"',desktop.read_text())
            self.assertTrue((prefix/'lib/mediakiosk/main.py').exists())
            self.assertTrue((prefix/'lib/mediakiosk/deploy/appsteward.template.json').exists())
            self.assertFalse((prefix/'lib/mediakiosk/deploy/appsteward.json').exists())
            run('uninstall')
            self.assertEqual(browser.read_text(),'session')
            self.assertEqual(cfg.read_text(),'keep data'); self.assertFalse(desktop.exists())
            self.assertFalse((prefix/'bin/mediakiosk').exists())
    def test_supervisor_start_status_stop_singleton_and_logs(self):
        with tempfile.TemporaryDirectory() as d:
            env=dict(os.environ,DISPLAY=':test',XDG_STATE_HOME=d+'/state',XDG_RUNTIME_DIR=d+'/runtime')
            script="import sys; sys.path.insert(0,sys.argv[1]); import session; raise SystemExit(session.supervise([],command=[sys.executable,'-c','import time; print(123,flush=True); time.sleep(30)']))"
            proc=subprocess.Popen([sys.executable,'-c',script,str(ROOT/'deploy')],env=env,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
            def control(arg):return subprocess.run([sys.executable,str(ROOT/'deploy/session.py'),arg],env=env,capture_output=True,text=True,check=True).stdout.strip()
            try:
                deadline=time.monotonic()+4
                while time.monotonic()<deadline and control('--status')!='Běží.':time.sleep(.05)
                self.assertEqual(control('--status'),'Běží.')
                second=subprocess.run([sys.executable,str(ROOT/'deploy/session.py')],env=env,capture_output=True,text=True,timeout=3)
                self.assertEqual(second.returncode,0); self.assertIn('už běží',second.stdout)
                self.assertEqual(control('--stop'),'Ukončuji.')
                out,err=proc.communicate(timeout=7)
                self.assertEqual(proc.returncode,0,err.decode())
                self.assertEqual(control('--status'),'Neběží.')
                self.assertTrue((Path(d)/'state/mediakiosk/session.log').exists())
            finally:
                if proc.poll() is None:
                    control('--stop'); proc.wait(timeout=7)
                proc.stdout.close(); proc.stderr.close()

    def test_supervisor_restarts_a_failed_process_but_stops_after_normal_exit(self):
        with tempfile.TemporaryDirectory() as d:
            env=dict(os.environ,DISPLAY=':test',XDG_STATE_HOME=d+'/state',XDG_RUNTIME_DIR=d+'/runtime')
            marker=Path(d)/'attempts'
            child="from pathlib import Path; import sys; p=Path(sys.argv[1]); first=not p.exists(); p.write_text(p.read_text()+'x' if p.exists() else 'x'); sys.exit(1 if first else 0)"
            script="import sys; sys.path.insert(0,sys.argv[1]); import session; raise SystemExit(session.supervise([],command=[sys.executable,'-c',sys.argv[2],sys.argv[3]]))"
            result=subprocess.run([sys.executable,'-c',script,str(ROOT/'deploy'),child,str(marker)],env=env,capture_output=True,text=True,timeout=7)
            self.assertEqual(result.returncode,0,result.stderr); self.assertEqual(marker.read_text(),'xx')
            self.assertIn('GUI skončilo: 1',(Path(d)/'state/mediakiosk/session.log').read_text())

    def test_final_traceback_is_drained_without_waiting_for_eof(self):
        spec=importlib.util.spec_from_file_location('kiosk_session',ROOT/'deploy/session.py')
        session=importlib.util.module_from_spec(spec); spec.loader.exec_module(session)
        import logging
        from unittest.mock import Mock
        read_fd,write_fd=os.pipe()
        try:
            os.set_blocking(read_fd,False)
            # Keep writer open: draining must return on EAGAIN, not wait for EOF.
            os.write(write_fd,b'context\n'*500+b'FINAL_ERROR_SENTINEL\n')
            with os.fdopen(read_fd,'rb',closefd=False) as reader:
                logger=Mock(); session.drain_output(reader,logger)
                logged=''.join(call.args[1] for call in logger.info.call_args_list)
                self.assertIn('FINAL_ERROR_SENTINEL',logged)
        finally:
            os.close(read_fd); os.close(write_fd)
