#!/usr/bin/env python3
"""Test host for smart-home/tests/qt-native.py via QT_TEST_COMMAND.

Uses only that test's explicit temporary token and fake HA URL.
"""
import argparse
import json
from pathlib import Path
import signal
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication, Qt, QTimer, QEvent
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication
from mediakiosk.smart_home_embedded import SmartHomeDashboard, embedded_app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True)
    parser.add_argument('--ha-url',required=True)
    parser.add_argument('--token-file',type=Path,required=True)
    parser.add_argument('--terminal',default='test-room')
    parser.add_argument('--screen',default='unlimited')
    parser.add_argument('--windowed',action='store_true')
    options=parser.parse_args()
    app=QApplication([]);app.setApplicationName('MediaKioskTest');app.setOrganizationName('MediaKioskTest')
    with tempfile.TemporaryDirectory(prefix='smart-home-embedded-fake-ha-') as directory:
        root=Path(directory);credentials=root/'credentials';credentials.mkdir(mode=0o700)
        token=credentials/'homeassistant';token.write_bytes(options.token_file.read_bytes());token.chmod(0o600)
        config=root/'config/smart-home/settings.json';config.parent.mkdir(parents=True)
        config.write_text(json.dumps({'ha_url':options.ha_url,'terminal_id':options.terminal}))
        widget=SmartHomeDashboard(embedded_app(options.library.resolve(),directory))
        if widget.native is None:raise RuntimeError(widget.status.text())
        widget.resize(1280,800);widget.show()
        for sig in (signal.SIGTERM,signal.SIGINT):signal.signal(sig,lambda *_:app.quit())
        timer=QTimer();timer.setInterval(100);timer.timeout.connect(lambda:None);timer.start()
        result=app.exec()
        widget.shutdown();QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        return result


if __name__=='__main__':raise SystemExit(main())
