import os
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch
from mediakiosk.drm import configure_widevine, elf_identity, find_widevine, DRM_TEST_HTML
from mediakiosk.config import load, validate


class DrmTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='widevine test ')
        self.addCleanup(self.tmp.cleanup)
        self.library = Path(self.tmp.name)/'libwidevinecdm.so'
        with open('/proc/self/exe', 'rb') as exe:
            self.library.write_bytes(exe.read(64))

    def test_native_candidate_selected_and_incompatible_skipped(self):
        wrong = self.library.with_name('wrong.so')
        data = bytearray(self.library.read_bytes()); data[18:20] = b'\x00\x00'; wrong.write_bytes(data)
        self.assertEqual(find_widevine(candidates=[wrong,self.library]),self.library)
        self.assertIsNone(find_widevine(candidates=[wrong]))
        with self.assertRaises(ValueError): find_widevine(str(wrong))

    def test_unreadable_or_invalid_explicit_path_rejected(self):
        with self.assertRaises(OSError): find_widevine(str(self.library.with_name('missing.so')))
        self.library.write_text('not a shared object')
        with self.assertRaises(ValueError): find_widevine(str(self.library))

    def test_flags_preserve_audio_and_use_one_widevine_override(self):
        env={'QTWEBENGINE_CHROMIUM_FLAGS':'--alsa-output-device=plughw:DAC,0 --widevine-path=/old'}
        configure_widevine({'widevinePath':str(self.library)},env)
        flags=shlex.split(env['QTWEBENGINE_CHROMIUM_FLAGS'])
        self.assertEqual(flags,['--alsa-output-device=plughw:DAC,0','--widevine-path='+str(self.library)])

    def test_existing_admin_override_is_respected(self):
        env={'QTWEBENGINE_CHROMIUM_FLAGS':shlex.join(['--widevine-path='+str(self.library)])}
        self.assertEqual(configure_widevine({},env),self.library)

    def test_missing_optional_plugin_leaves_browser_flags_alone(self):
        env={'QTWEBENGINE_CHROMIUM_FLAGS':'--foo'}
        with patch('mediakiosk.drm.find_widevine',return_value=None):
            self.assertIsNone(configure_widevine({},env))
        self.assertEqual(env['QTWEBENGINE_CHROMIUM_FLAGS'],'--foo')

    def test_config_legacy_supported_and_path_validation(self):
        cfg=load('/nonexistent/mediakiosk.json'); validate(cfg)
        for value in ('relative.so','/tmp/bad\n.so',3):
            cfg['drm']={'widevinePath':value}
            with self.assertRaises(ValueError):validate(cfg)
        cfg['drm']={'widevinePath':str(self.library)}; validate(cfg)
