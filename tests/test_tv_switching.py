"""Delayed completions from a previous station must not terminate the new one."""
import ctypes as C
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock,patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QWidget
from mediakiosk.tvheadend import StreamRelay

# Test playback orchestration without requiring an OpenGL context/module.
spec=importlib.util.spec_from_file_location('mediakiosk._tv_player_unit',Path(__file__).resolve().parents[1]/'mediakiosk/tv_player.py')
module=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'PySide6.QtOpenGLWidgets':SimpleNamespace(QOpenGLWidget=QWidget)}):
    spec.loader.exec_module(module)


class TvSwitchingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def player(self):
        widget=module.MpvVideo({});widget.timer.stop()
        core=SimpleNamespace(render_context=C.c_void_p(1),properties={},
                             lib=SimpleNamespace(mpv_render_context_update=Mock(return_value=0)),
                             command=Mock(side_effect=range(1,100)),events=Mock(return_value=[]),
                             text=Mock(return_value=None),number=Mock(return_value=None))
        widget.core=core
        def cleanup():widget.core=None;widget.close()
        self.addCleanup(cleanup)
        return widget,core

    def test_failed_old_load_or_stop_does_not_cancel_new_station(self):
        player,core=self.player();failed=Mock();player.failed.connect(failed)
        player.play('http://127.0.0.1/old');old=player.load_ticket
        player.stop();player.play('http://127.0.0.1/new');current=player.load_ticket
        core.events.return_value=[(5,-12,old),(5,-12,current-1),(5,0,current)]
        player.tick()
        failed.assert_not_called()
        self.assertEqual(player.active_url,'http://127.0.0.1/new')

    def test_current_load_failure_is_reported(self):
        player,core=self.player();failed=Mock();player.failed.connect(failed)
        player.play('http://127.0.0.1/current')
        core.events.return_value=[(5,-12,player.load_ticket)]
        player.tick()
        failed.assert_called_once()

    def test_reply_after_stop_does_not_report_playback_error(self):
        player,core=self.player();failed=Mock();player.failed.connect(failed)
        player.play('http://127.0.0.1/current');ticket=player.load_ticket
        player.stop();core.events.return_value=[(5,-12,ticket)]
        player.tick();failed.assert_not_called()

    def test_old_network_objects_do_not_stop_or_consume_new_stream(self):
        relay=StreamRelay(SimpleNamespace())
        old_reply,old_socket,current_reply,current_socket=object(),object(),object(),object()
        relay.reply=current_reply;relay.socket=current_socket
        with patch.object(relay,'stop') as stop:
            relay.finished(old_reply);relay.pump(old_reply)
            relay.disconnected(old_socket);relay.read_request(old_socket)
            stop.assert_not_called()
        self.assertIs(relay.reply,current_reply)
        self.assertIs(relay.socket,current_socket)
        relay.reply=relay.socket=None;relay.stop()
