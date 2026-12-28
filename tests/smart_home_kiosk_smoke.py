#!/usr/bin/env python3
"""Full-kiosk regression: activate an unauthenticated dashboard without blocking the shell.

Use QT_QPA_PLATFORM=wayland (or offscreen) and --library /path/to/the/shared/library.
Uses temporary application data, no HA account, and fake audio/input drivers.
"""
import argparse
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication,Qt,QTimer,QObject,Signal,QEvent
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication
from mediakiosk.config import load,new_app
from mediakiosk.smart_home_embedded import embedded_app
from mediakiosk.window import MainWindow


class TestAudio(QObject):
    changed=Signal(int,bool,bool);available=Signal(bool);status=Signal(str)
    def __init__(self,*args):super().__init__();self.state=None
    def stop(self):pass
    def toggle_mute(self):pass
    def set_volume(self,*args):pass
    def adjust_volume(self,*args):pass
    def configure(self,*args):pass


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True)
    options=parser.parse_args()
    app=QApplication([]);app.setApplicationName('MediaKioskTest');app.setOrganizationName('MediaKioskTest')
    with tempfile.TemporaryDirectory(prefix='kiosk-library-login-test-') as directory:
        spec=embedded_app(options.library.resolve(),directory+'/smart-home')
        web=new_app();web['id']='web'
        cfg=load('/nonexistent/mediakiosk.json');cfg['applications']=[web,spec]
        fake=SimpleNamespace(device=None,error='Test input',pressed=set(),close=lambda:None,
                             release_all=lambda:None,key=lambda *_:False,relative=lambda *_:False)
        with patch.dict(os.environ,{'XDG_DATA_HOME':directory+'/kiosk-data'}), \
             patch('mediakiosk.window.AudioManager',TestAudio),patch('mediakiosk.window.InputManager',return_value=fake):
            window=MainWindow(cfg,windowed=True)
        window.external_screen=lambda:None
        window.show_local()
        heartbeats=[]
        timer=QTimer();timer.setInterval(50);timer.timeout.connect(lambda:heartbeats.append(True));timer.start()
        def activate():window.buttons[spec['id']].click()
        def verify():
            assert len(heartbeats)>10,'GUI timer stopped'
            assert app.activeModalWidget() is None,'Dashboard opened a modal dialog'
            current=window.current
            assert current.native is not None,current.status.text()
            assert not current.native.isWindow(),'Dashboard became a top-level window'
            assert current.native.window() is window
            assert current.native.property('loginEmbedded') is True,'Missing embedded login widget'
            assert not current.spec['allowExternalDisplay']
            assert not window.switch.isEnabled()
            assert not [w for w in app.topLevelWidgets() if w.isVisible() and w is not window]
            window.buttons['web'].click();assert window.selected=='web'
            window.buttons[spec['id']].click();assert window.current is current
            window.close();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
            print('PASS: full kiosk on '+app.platformName()+'; embedded login, no top-level/modal window, responsive navigation and TV disabled',flush=True)
            app.exit(0)
        QTimer.singleShot(500,activate)
        QTimer.singleShot(2500,verify)
        QTimer.singleShot(12000,lambda:app.exit(1))
        result=app.exec()
        window.close();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        return result


if __name__=='__main__':raise SystemExit(main())
