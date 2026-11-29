import unittest,tempfile
from pathlib import Path
from mediakiosk.config import load,save,validate,new_app,catalog,valid_url
from mediakiosk.alsa import parse_mixer,args,clamp

class ConfigTests(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.json'; c=load(p); c['applications'].append(new_app(catalog()[3])); save(c,p); self.assertEqual(c,load(p))
    def test_urls(self):
        for url in ['http://localhost/','https://example.org','about:blank','http://[::1]:8080/']:self.assertTrue(valid_url(url))
        for url in ['javascript:alert(1)','file:///etc/passwd','http://','https://a:abc','http://a:0','https://a b']:self.assertFalse(valid_url(url))
    def test_duplicate(self):
        c=load(Path('/nonexistent/mediakiosk.json')); c['applications'].append(c['applications'][0]); self.assertRaises(ValueError,validate,c)
    def test_limit(self):
        c=load(Path('/nonexistent/mediakiosk.json')); c['audio']['maxVolume']=101; self.assertRaises(ValueError,validate,c)

class AlsaTests(unittest.TestCase):
    def test_stereo(self):
        s=parse_mixer('Front Left: Playback 80 [42%] [-20.00dB] [off]\nFront Right: Playback 81 [43%] [-19dB] [off]'); self.assertEqual((s.volume,s.muted),(43,True))
    def test_no_switch(self):
        s=parse_mixer('Mono: Playback 10 [5%] [-70dB]'); self.assertEqual((s.volume,s.muted),(5,None))
    def test_ignore_capture(self):
        self.assertRaises(ValueError,parse_mixer,'Mono: Capture 60 [60%] [on]')
    def test_args(self):
        self.assertEqual(args('0','DAC','sset','35%'),['-M','-c','0','sset','DAC','35%'])
    def test_clamp(self):
        self.assertEqual(clamp(80,60),60); self.assertEqual(clamp(-5,60),0)
if __name__=='__main__':unittest.main()
