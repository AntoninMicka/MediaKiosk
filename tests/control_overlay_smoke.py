#!/usr/bin/env python3
"""Actual library + kiosk UI, with TV placement simulated in a second test window.

No broadcast, audio, HA connection, persistent user data or real HDMI changes.
"""
import argparse
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication,Qt,QTimer,QEvent
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication
from smart_home_kiosk_smoke import TestAudio
from mediakiosk.config import load,new_app
from mediakiosk.smart_home_embedded import embedded_app
from mediakiosk.window import MainWindow


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True)
    options=parser.parse_args()
    app=QApplication([]);app.setApplicationName('MediaKioskOverlayTest')
    with tempfile.TemporaryDirectory(prefix='kiosk-overlay-test-') as directory:
        tv=new_app();tv['id']='video'
        other=new_app();other['id']='other'
        dashboard=embedded_app(options.library.resolve(),directory+'/smart-home');dashboard['offline']=True
        cfg=load('/nonexistent/mediakiosk.json');cfg['applications']=[tv,dashboard,other];cfg['liveTV']={'enabled':True}
        fake=SimpleNamespace(device=None,error='',pressed=set(),close=lambda:None,release_all=lambda:None,
                             key=lambda *_:False,relative=lambda *_:False)
        with patch.dict(os.environ,{'XDG_DATA_HOME':directory+'/data'}), \
             patch('mediakiosk.window.AudioManager',TestAudio),patch('mediakiosk.window.InputManager',return_value=fake):
            window=MainWindow(cfg,windowed=True)
        window.external_screen=lambda:None;window.display_timer.stop()
        window.show_local()
        def move_to_test_tv():
            window.external=True;window.place_content();window.tv.resize(640,360);window.tv.show();window.update_switch()
        def activate():
            move_to_test_tv();window.buttons[dashboard['id']].click()
        def verify():
            assert window.selected=='video' and window.current.spec['id']=='video'
            assert window.current.parentWidget() is window.tv
            control=window.control_app
            assert control is not None and control.native is not None
            assert control.native.window() is window
            assert {id for id,button in window.buttons.items() if button.isEnabled()}=={'video',dashboard['id']}
            window.buttons['other'].click();assert window.selected=='video'
            window.buttons['video'].click();assert window.control_app is None
            assert window.content.currentWidget() is window.remote
            window.buttons[dashboard['id']].click();assert window.control_app is control
            window.return_local()
            assert all(button.isEnabled() for button in window.buttons.values())
            window.buttons['live-tv'].click();move_to_test_tv()
            window.buttons[dashboard['id']].click();assert window.control_app is control
            window.buttons['live-tv'].click()
            assert window.content.currentWidget() is window.live_tv_remote
            window.return_local();window.close()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
            print('PASS: '+app.platformName()+'; independent native dashboard, preserved TV widget, restricted tabs, tab-only return, Live TV remote and clean shutdown (TV placement simulated)',flush=True)
            app.exit(0)
        QTimer.singleShot(500,activate);QTimer.singleShot(2500,verify)
        QTimer.singleShot(12000,lambda:app.exit(1))
        result=app.exec();window.close();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        return result


if __name__=='__main__':raise SystemExit(main())
