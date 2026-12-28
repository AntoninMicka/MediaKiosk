#!/usr/bin/env python3
"""Run a real, offline library/PySide integration test on Wayland or offscreen.

Usage: python3 tests/smart_home_library_smoke.py --library /path/libsmart-home-dashboard.so
No Home Assistant connection, credentials or application configuration is used.
"""
import argparse
import json
from pathlib import Path
import sys
import tempfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from PySide6.QtCore import QCoreApplication, Qt, QTimer, QEvent
QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout
from shiboken6 import getCppPointer, isValid
from mediakiosk.smart_home_embedded import SmartHomeDashboard, embedded_app


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library',type=Path,required=True)
    options=parser.parse_args()
    app=QApplication([]);app.setApplicationName('MediaKioskLibraryTest');app.setOrganizationName('MediaKioskTest')
    with tempfile.TemporaryDirectory(prefix='smart-home-library-test-') as directory:
        spec=embedded_app(options.library.resolve(),directory);spec['offline']=True
        host=QWidget();layout=QVBoxLayout(host)
        widget=SmartHomeDashboard(spec);layout.addWidget(widget)
        assert widget.native is not None, widget.status.text()
        assert not spec['allowExternalDisplay']
        pointer=getCppPointer(widget.native)[0]
        assert widget.library.smart_home_dashboard_threaded(pointer)
        host.resize(1024,600);host.show()
        def inspect():
            widget.view.page().runJavaScript("JSON.stringify({host:typeof HOST_MODE!=='undefined'?HOST_MODE:null,channel:!!globalThis.qt?.webChannelTransport})",received)
        def received(value):
            result=json.loads(value)
            assert result=={'host':'qt','channel':True},result
            # Never destroy a WebEngine page from inside its JS callback.
            QTimer.singleShot(0,lambda:finish(result))
        def finish(result):
            assert app.applicationName()=='MediaKioskLibraryTest'
            assert app.organizationName()=='MediaKioskTest'
            widget.hide();widget.show()
            assert getCppPointer(widget.native)[0]==pointer
            native=widget.native
            destroyed=[]
            native.destroyed.connect(lambda:destroyed.append(True))
            widget.shutdown()
            QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
            assert destroyed, 'Qt did not destroy the library widget'
            assert not isValid(native)
            host.close()
            print('PASS: embedded Qt dashboard, QWebChannel, backend QThread, retained widget, isolated host identity and clean shutdown; platform='+app.platformName(),flush=True)
            app.exit(0)
        QTimer.singleShot(2000,inspect)
        QTimer.singleShot(15000,lambda:app.exit(1))
        result=app.exec()
        widget.shutdown()
        QCoreApplication.sendPostedEvents(None,QEvent.Type.DeferredDelete)
        return result


if __name__=='__main__':raise SystemExit(main())
