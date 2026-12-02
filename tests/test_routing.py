import json
import shlex
import subprocess
import unittest
from unittest.mock import patch
from mediakiosk.routing import configure_browser_audio


class RoutingTests(unittest.TestCase):
    def test_card_maps_to_pulse_and_alsa_without_changing_system_default(self):
        env = {'QTWEBENGINE_CHROMIUM_FLAGS': '--foo --alsa-output-device=old'}
        result = subprocess.CompletedProcess([], 0, json.dumps([{'name':'dac', 'properties':{'alsa.card':'2'}}]))
        with patch('mediakiosk.routing.subprocess.run', return_value=result) as run:
            configure_browser_audio({'card':'2'}, env)
        self.assertEqual(env['PULSE_SINK'], 'dac')
        self.assertEqual(shlex.split(env['QTWEBENGINE_CHROMIUM_FLAGS']), ['--foo', '--alsa-output-device=plughw:2,0'])
        self.assertEqual(run.call_args.args[0], ['pactl', '--format=json', 'list', 'sinks'])

    def test_ambiguous_or_missing_sink_is_rejected(self):
        for sinks in ([], [{'name':'a','properties':{'alsa.card':'2'}}, {'name':'b','properties':{'alsa.card':'2'}}]):
            with patch('mediakiosk.routing.subprocess.run', return_value=subprocess.CompletedProcess([],0,json.dumps(sinks))):
                with self.assertRaises(ValueError): configure_browser_audio({'card':'2'}, {})

    def test_explicit_sink_and_pcm(self):
        with patch('mediakiosk.routing.subprocess.run', return_value=subprocess.CompletedProcess([],0,'[{"name":"hdmi"}]')):
            env = {}
            configure_browser_audio({'card':'', 'pulseSink':'hdmi', 'playbackDevice':'dmix:CARD=DAC'}, env)
            self.assertEqual(env['PULSE_SINK'],'hdmi')
            self.assertIn('--alsa-output-device=dmix:CARD=DAC',env['QTWEBENGINE_CHROMIUM_FLAGS'])

    def test_alsa_only_and_unavailable_explicit_pulse(self):
        with patch('mediakiosk.routing.subprocess.run', side_effect=FileNotFoundError):
            env = {}
            configure_browser_audio({'card':'DAC'},env)
            self.assertIn('plughw:DAC,0',env['QTWEBENGINE_CHROMIUM_FLAGS'])
            with self.assertRaises(ValueError): configure_browser_audio({'card':'', 'pulseSink':'missing'}, {})

    def test_default_preserves_session_output(self):
        env = {'PULSE_SINK':'session'}
        with patch('mediakiosk.routing.subprocess.run') as run:
            configure_browser_audio({'card':''},env)
        run.assert_not_called()
        self.assertEqual(env['PULSE_SINK'],'session')
