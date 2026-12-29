"""AppSteward contract tests; optional wrapper interoperability uses a local Git source."""
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


def module(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'deploy' / file)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


integration = module('kiosk_steward', 'appsteward.py')
session = module('kiosk_session_steward', 'session.py')


class AppStewardTests(unittest.TestCase):
    def test_template_is_portable_and_has_no_live_deployment_inventory(self):
        template = json.loads((ROOT / 'deploy/appsteward.template.json').read_text())
        self.assertEqual(template['source'], {'type': 'direct'})
        self.assertEqual(template['deployments'], {})
        self.assertNotIn('/home/', json.dumps(template))
        generated = integration.manifest('/example/repository')
        self.assertEqual(generated['actions'], template['actions'])
        for name in ('system-setup', 'system-refresh', 'system-restore'):
            self.assertTrue(template['actions'][name]['terminal'])
            self.assertTrue(template['actions'][name]['requires_stopped'])
            self.assertEqual(template['actions'][name]['timeout'], 3600)

    def test_regeneration_preserves_deployments_when_writing_manifest_in_place(self):
        with tempfile.TemporaryDirectory() as d:
            deploy = Path(d) / 'deploy'; deploy.mkdir()
            shutil.copy2(ROOT / 'deploy/appsteward.py', deploy / 'appsteward.py')
            target = deploy / 'appsteward.json'
            saved = {'other': {'host': 'user@other', 'instance': '/srv/other'}}
            target.write_text(json.dumps({'deployments': saved}))
            subprocess.run([sys.executable, str(deploy / 'appsteward.py'), 'manifest',
                            '--repository', '/new/source', '--output', str(target)], check=True)
            result = json.loads(target.read_text())
            self.assertEqual(result['deployments'], saved)
            self.assertEqual(result['source']['repository'], '/new/source')

    def test_instance_runtime_is_stable_across_releases_and_separate_from_legacy(self):
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'XDG_RUNTIME_DIR': d}):
            with patch.dict(os.environ, {'APP_INSTANCE': d + '/one', 'APP_RELEASE': '/old'}):
                first = session.runtime_dir()
            with patch.dict(os.environ, {'APP_INSTANCE': d + '/one', 'APP_RELEASE': '/new'}):
                self.assertEqual(session.runtime_dir(), first)
            with patch.dict(os.environ, {'APP_INSTANCE': d + '/two'}):
                self.assertNotEqual(session.runtime_dir(), first)
            with patch.dict(os.environ, {'APP_INSTANCE': ''}):
                self.assertEqual(session.runtime_dir(), Path(d) / 'mediakiosk-session')

    def test_managed_status_and_stop_share_state_across_ssh_and_gui_runtime(self):
        import fcntl
        with tempfile.TemporaryDirectory() as d:
            instance=Path(d)/'instance'
            with patch.dict(os.environ,{'APP_INSTANCE':str(instance),'XDG_RUNTIME_DIR':d+'/gui'}):
                directory=session.runtime_dir()
                with (directory/'session.lock').open('w') as lock:
                    token='a'*32;lock.write(token);lock.flush();fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    with patch.dict(os.environ,{'XDG_RUNTIME_DIR':d+'/ssh'}):
                        self.assertEqual(session.runtime_dir(),directory)
                        self.assertEqual(session.control('status'),'Běží.')
                        self.assertEqual(session.control('stop'),'Ukončuji.')
                        self.assertTrue((directory/('stop-'+token)).is_file())

    def test_idle_does_not_treat_permission_errors_as_safe(self):
        with tempfile.TemporaryDirectory() as d, patch.object(session, 'runtime_dir', return_value=Path(d)), patch.object(Path, 'open', side_effect=PermissionError('denied')):
            with self.assertRaises(PermissionError):
                session.control('status', strict=True)
        with patch.dict(sys.modules, {'session': session}), patch.object(session, 'control', side_effect=PermissionError('denied')):
            self.assertEqual(integration.main(['idle']), 2)

    def test_idle_detects_a_live_supervisor_in_same_instance_only(self):
        import fcntl
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'XDG_RUNTIME_DIR': d, 'APP_INSTANCE': d + '/one'}):
            directory = session.runtime_dir()
            with (directory / 'session.lock').open('w') as lock:
                lock.write('a' * 32); lock.flush()
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                env = dict(os.environ)
                result = subprocess.run([sys.executable, str(ROOT / 'deploy/appsteward.py'), 'idle'], env=env)
                self.assertEqual(result.returncode, 1)
                env['APP_INSTANCE'] = d + '/two'
                result = subprocess.run([sys.executable, str(ROOT / 'deploy/appsteward.py'), 'idle'], env=env)
                self.assertEqual(result.returncode, 0)

    def test_check_dependencies_without_starting_gui_or_changing_config(self):
        from mediakiosk.config import load
        with tempfile.TemporaryDirectory() as d, patch.dict(os.environ, {'XDG_CONFIG_HOME': d}):
            with patch.object(integration.importlib, 'import_module'), patch.object(integration.shutil, 'which', return_value='/test/tool'):
                self.assertEqual(integration.check(), 0)
            self.assertEqual(list(Path(d).iterdir()), [])
            with patch.object(integration.importlib, 'import_module'), patch.object(integration.shutil, 'which', return_value=None):
                with self.assertRaisesRegex(ValueError, 'xset'):
                    integration.check()
            cfg = load(); cfg['audio']['maxVolume'] = 999
            config = Path(d) / 'mediakiosk/config.json'; config.parent.mkdir(); config.write_text(json.dumps(cfg))
            before = config.read_bytes()
            self.assertEqual(integration.main(['check']), 2)
            self.assertEqual(config.read_bytes(), before)

    def test_optional_tv_dependencies_do_not_block_update_but_strict_check_fails(self):
        from mediakiosk.config import load
        cfg=load('/nonexistent/mediakiosk.json');cfg['liveTV']['enabled']=True
        def imported(name):
            if name=='PySide6.QtOpenGLWidgets':raise ImportError('private exception text')
        output=io.StringIO()
        with patch('mediakiosk.config.load',return_value=cfg), patch.object(integration.importlib,'import_module',side_effect=imported), patch.object(integration,'find_library',return_value=None), patch.object(integration.shutil,'which',return_value='/test/tool'), patch.object(sys,'stderr',output):
            self.assertEqual(integration.main(['check']),0)
            self.assertEqual(integration.main(['check','--tv']),2)
        self.assertIn('python3-pyside6.qtopenglwidgets',output.getvalue())
        self.assertIn('libmpv2',output.getvalue())
        self.assertNotIn('private exception text',output.getvalue())
        self.assertNotIn('soubor s přihlášením',output.getvalue())

    def test_private_tv_credentials_failure_is_separate_and_redacted(self):
        from mediakiosk.config import load
        cfg=load('/nonexistent/mediakiosk.json');cfg['liveTV']['enabled']=True
        with tempfile.TemporaryDirectory() as d:
            secret=Path(d)/'tvh.json'
            secret.write_text('{"username":"test","password":"private-test-value"}')
            secret.chmod(0o644)
            cfg['liveTV']['tvheadend']['credentialsFile']=str(secret)
            output=io.StringIO()
            with patch('mediakiosk.config.load',return_value=cfg), patch.object(integration.importlib,'import_module'), patch.object(integration,'find_library',return_value='libmpv-test'), patch.object(integration,'CDLL'), patch.object(integration.shutil,'which',return_value='/test/tool'), patch.object(sys,'stderr',output):
                self.assertEqual(integration.check(),0)
                self.assertEqual(integration.main(['check','--tv']),2)
            self.assertIn('práva 600',output.getvalue())
            self.assertNotIn('private-test-value',output.getvalue())
            self.assertNotIn('qtopenglwidgets',output.getvalue())
            self.assertEqual(secret.stat().st_mode & 0o777,0o644)

    def test_strict_tv_check_succeeds_when_dependencies_and_credentials_are_ready(self):
        from mediakiosk.config import load
        cfg=load('/nonexistent/mediakiosk.json')
        with patch('mediakiosk.config.load',return_value=cfg), patch.object(integration.importlib,'import_module'), patch.object(integration,'find_library',return_value='libmpv-test'), patch.object(integration,'CDLL'), patch.object(integration.shutil,'which',return_value='/test/tool'):
            self.assertEqual(integration.main(['check','--tv']),0)

    def test_launcher_quotes_paths_preserves_arguments_and_refuses_overwrite(self):
        with tempfile.TemporaryDirectory(prefix='steward kiosk ') as d:
            root = Path(d)
            wrapper = root / 'wrapper'; output = root / 'launcher'
            args_file = root / 'args.json'
            wrapper.write_text('#!' + sys.executable + '\nimport json,sys\nfrom pathlib import Path\nPath(' + repr(str(args_file)) + ').write_text(json.dumps(sys.argv[1:]))\n')
            wrapper.chmod(0o700)
            instance = root / 'instance $literal'
            integration.launcher(wrapper, instance, output)
            subprocess.run([str(output), '--windowed', 'literal $(echo nope)'], check=True)
            self.assertEqual(json.loads(args_file.read_text()), ['--instance', str(instance), 'run', '--', '--windowed', 'literal $(echo nope)'])
            with self.assertRaises(FileExistsError):
                integration.launcher(wrapper, instance, output)


@unittest.skipUnless(os.environ.get('APPSTEWARD_TEST_PROGRAM'), 'Set APPSTEWARD_TEST_PROGRAM to test local wrapper interoperability')
class WrapperInteroperabilityTests(unittest.TestCase):
    def test_init_install_catalog_update_and_rollback_preserve_instance_data(self):
        wrapper = Path(os.environ['APPSTEWARD_TEST_PROGRAM']).resolve()
        with tempfile.TemporaryDirectory(prefix='kiosk steward ') as d:
            root = Path(d); source = root / 'source'; source.mkdir()
            for name in ('mediakiosk', 'config', 'deploy'):
                shutil.copytree(ROOT / name, source / name, ignore=shutil.ignore_patterns('__pycache__','appsteward.json'))
            shutil.copy2(ROOT / 'main.py', source / 'main.py')
            def git(*args):
                return subprocess.run(['git', *args], cwd=source, check=True, capture_output=True)
            git('init', '-b', 'main'); git('config', 'user.name', 'Test'); git('config', 'user.email', 'test@example.invalid')
            git('add', '.'); git('commit', '-m', 'Initial candidate')
            spec = integration.manifest(str(source))
            # This host need not have GUI/input dependencies. The real check is
            # tested above; this check exercises config loading across releases.
            spec['commands']['check'] = [sys.executable, '-c', 'from mediakiosk.config import load; load()']
            # This interoperability fixture manages code/config only, not the real desktop.
            spec['commands'].pop('activate',None); spec['commands'].pop('deactivate',None)
            manifest = root / 'manifest.json'; manifest.write_text(json.dumps(spec))
            instance = root / 'instance'
            env = dict(os.environ, XDG_RUNTIME_DIR=str(root / 'runtime'))
            def steward(*args):
                return subprocess.run([sys.executable, str(wrapper), '--instance', str(instance), *args],
                                      env=env, capture_output=True, text=True, check=True, timeout=30)
            steward('init', str(manifest)); steward('install')
            self.assertTrue(json.loads(steward('action', 'catalog').stdout))
            status = json.loads(steward('action', 'system-status').stdout)
            self.assertIn('uinput', status)
            planned = json.loads(steward('action', 'system-setup', '--', '--input-controls', '--dry-run').stdout)
            self.assertEqual(Path(planned[0][1]).name, 'setup-input.sh')
            self.assertIn('Neběží.', steward('app-status').stdout)
            from mediakiosk.config import load
            config = instance / 'config/mediakiosk/config.json'; config.parent.mkdir(); config.write_text(json.dumps(load('/nonexistent/kiosk.json')))
            cookies = instance / 'data/mediakiosk/browser/cookies'; cookies.parent.mkdir(parents=True); cookies.write_text('keep-login')
            initial = json.loads((instance / 'state/installed.json').read_text())['current']
            (source / 'revision.txt').write_text('second'); git('add', '.'); git('commit', '-m', 'Second candidate')
            steward('agent', '--once', '--apply')
            self.assertNotEqual(json.loads((instance / 'state/installed.json').read_text())['current'], initial)
            steward('rollback')
            self.assertEqual(json.loads((instance / 'state/installed.json').read_text())['current'], initial)
            self.assertEqual(cookies.read_text(), 'keep-login')
            self.assertEqual(json.loads(config.read_text())['version'], 1)
