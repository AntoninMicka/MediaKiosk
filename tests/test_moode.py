import importlib.util
import os
from pathlib import Path
import pwd
import subprocess
import tempfile
import unittest

spec=importlib.util.spec_from_file_location('moode_deployment',Path(__file__).resolve().parent.parent/'deploy/moode.py')
moode=importlib.util.module_from_spec(spec); spec.loader.exec_module(moode)

class MoodeTests(unittest.TestCase):
    def test_preserves_nocursor_and_checks_user(self):
        service='[Service]\nUser=tonda\nExecStart=/usr/bin/xinit -- -nocursor\n'
        self.assertEqual(moode.validate_service(service,'tonda'),['-nocursor'])
        self.assertRaises(ValueError,moode.validate_service,service,'someoneelse')
        self.assertRaises(ValueError,moode.validate_service,service.replace('/usr/bin/xinit -- -nocursor','/usr/bin/startx'),'tonda')
    def test_client_preserves_setup_and_fallback(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); events=base/'events'; browser=base/'chromium'; launcher=base/'kiosk'
            browser.write_text('#!/bin/sh\nprintf browser >> "$EVENTS"\n'); browser.chmod(0o755)
            launcher.write_text('#!/bin/sh\nprintf kiosk- >> "$EVENTS"\nexit 1\n'); launcher.chmod(0o755)
            source='#!/bin/bash\nset -e\nexport TEST_SETUP=preserved\nif [ "$TEST_SETUP" = preserved ]; then\n chromium \\\n --app="http://localhost/" \\\n --kiosk\nfi\n'
            client=moode.replacement_client(source,launcher)
            self.assertIn('export TEST_SETUP=preserved',client)
            self.assertTrue(client.endswith(source[source.index(' chromium'):]))
            script=base/'client'; script.write_text(client)
            env=dict(os.environ,PATH=d+':'+os.environ.get('PATH',''),EVENTS=str(events))
            subprocess.run(['/bin/bash',str(script)],env=env,check=True)
            self.assertEqual(events.read_text(),'kiosk-browser')
    def test_reject_ambiguous_or_background_browser(self):
        for source in ('echo chromium\n','chromium &\n','chromium --kiosk&\n','chromium; echo bad\n','chromium\nchromium\n'):
            self.assertRaises(ValueError,moode.replacement_client,source,Path('/kiosk'))
    def test_prepare_never_modifies_original_files(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); original=base/'xinitrc'; original.write_text('#!/bin/bash\nchromium --kiosk\n')
            service=base/'localdisplay.service'; service.write_text('[Service]\nUser='+pwd.getpwuid(os.getuid()).pw_name+'\nExecStart=/usr/bin/xinit -- -nocursor\n')
            launcher=base/'kiosk'; launcher.write_text('#!/bin/sh\nexit 0\n'); launcher.chmod(0o755)
            before=(original.read_bytes(),service.read_bytes()); output=base/'profile'
            moode.prepare(original,service,'localdisplay.service',launcher,output)
            self.assertEqual(before,(original.read_bytes(),service.read_bytes()))
            self.assertEqual((output/'xinitrc.original').read_bytes(),before[0])
            self.assertIn('" -- -nocursor',(output/'90-mediakiosk.conf').read_text())
            self.assertRaises(ValueError,moode.prepare,original,service,'localdisplay.service',launcher,output)
