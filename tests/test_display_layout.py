import subprocess
import unittest
from unittest.mock import Mock
from mediakiosk.displays import display_layout_command, configure_x11_layout

PROFILE={'layout':'pi-touch-display-2'}
MIRROR='''Screen 0: minimum 8 x 8, current 1920 x 1920, maximum 32767 x 32767
DSI-1-2 connected 1200x1920+0+0 left (normal left inverted right x axis y axis)
   1920x1200 60.00*+
HDMI-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis)
   1920x1080 50.00*+
'''
EXTENDED=MIRROR.replace('DSI-1-2 connected ', 'DSI-1-2 connected primary ').replace('HDMI-1 connected primary 1920x1080+0+0','HDMI-1 connected 1920x1080+1200+0')


class DisplayLayoutTests(unittest.TestCase):
    def test_mirror_becomes_extended_without_fixed_hdmi_coordinates(self):
        command=display_layout_command(MIRROR,PROFILE['layout'])
        self.assertIn('--primary',command)
        self.assertEqual(command[-2:],['--right-of','DSI-1-2'])
        self.assertIn('left',command)
        self.assertNotIn('1200x0',command)
        self.assertEqual(display_layout_command(EXTENDED,PROFILE['layout']),[])

    def test_actual_pi_portrait_native_mode_is_rotated_to_landscape(self):
        query="""Screen 0: minimum 320 x 200, current 1920 x 1200, maximum 8192 x 8192
HDMI-1 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis)
   1920x1080 50.00*+ 60.00
HDMI-2 disconnected (normal left inverted right x axis y axis)
DSI-1-2 connected 1920x1200+0+0 left (normal left inverted right x axis y axis)
   1200x1920 60.02*+
"""
        command=display_layout_command(query,PROFILE['layout'])
        self.assertEqual(command[command.index('--mode')+1],'1200x1920')
        self.assertEqual(command[-2:],['--right-of','DSI-1-2'])
        extended=query.replace('HDMI-1 connected primary 1920x1080+0+0','HDMI-1 connected 1920x1080+1920+0').replace('DSI-1-2 connected ','DSI-1-2 connected primary ')
        self.assertEqual(display_layout_command(extended,PROFILE['layout']),[])

    def test_disconnected_hdmi_is_not_enabled_or_required(self):
        query=MIRROR.split('HDMI-1')[0]+'HDMI-1 disconnected (normal left inverted right x axis y axis)\n'
        self.assertNotIn('HDMI-1',display_layout_command(query,PROFILE['layout']))
        ready=query.replace('DSI-1-2 connected ','DSI-1-2 connected primary ')
        self.assertEqual(display_layout_command(ready,PROFILE['layout']),[])

    def test_missing_dsi_or_unsupported_mode_is_not_changed(self):
        for query in (MIRROR.replace('DSI-1-2 connected','DSI-1-2 disconnected'),MIRROR.replace('   1920x1200','   800x480')):
            with self.assertRaises(ValueError):display_layout_command(query,PROFILE['layout'])

    def test_startup_queries_sets_verifies_then_repeated_start_only_queries(self):
        runner=Mock(side_effect=[subprocess.CompletedProcess([],0,MIRROR),subprocess.CompletedProcess([],0,''),subprocess.CompletedProcess([],0,EXTENDED)])
        self.assertTrue(configure_x11_layout(PROFILE,environ={'DISPLAY':':0'},runner=runner))
        self.assertEqual(runner.call_count,3)
        self.assertEqual(runner.call_args_list[1].args[0],display_layout_command(MIRROR,PROFILE['layout']))
        self.assertEqual(runner.call_args.kwargs['env']['LC_ALL'],'C')
        runner=Mock(return_value=subprocess.CompletedProcess([],0,EXTENDED))
        self.assertTrue(configure_x11_layout(PROFILE,environ={'DISPLAY':':0'},runner=runner))
        self.assertEqual(runner.call_count,1)

    def test_missing_xorg_wayland_windowed_and_default_profile_do_not_run_xrandr(self):
        for cfg,windowed,env in (({},False,{'DISPLAY':':0'}),(PROFILE,True,{'DISPLAY':':0'}),(PROFILE,False,{}),(PROFILE,False,{'DISPLAY':':0','XDG_SESSION_TYPE':'wayland'})):
            runner=Mock()
            self.assertFalse(configure_x11_layout(cfg,windowed=windowed,environ=env,runner=runner))
            runner.assert_not_called()

    def test_xrandr_error_or_timeout_does_not_abort_application_start(self):
        for error in (FileNotFoundError(),subprocess.TimeoutExpired('xrandr',5),subprocess.CalledProcessError(1,'xrandr')):
            runner=Mock(side_effect=error)
            self.assertFalse(configure_x11_layout(PROFILE,environ={'DISPLAY':':0'},runner=runner))
