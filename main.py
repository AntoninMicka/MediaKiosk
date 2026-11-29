#!/usr/bin/env python3
import argparse,sys,signal
from pathlib import Path
from mediakiosk.config import load

def main():
    parser=argparse.ArgumentParser(description='MediaKiosk – etapa 3')
    parser.add_argument('--windowed',action='store_true',help='Vývojový režim bez fullscreen na malém displeji')
    parser.add_argument('--config',type=Path,help='Alternativní konfigurační soubor')
    opts=parser.parse_args()
    try:cfg=load(opts.config)
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(f'Chyba konfigurace: {e}',file=sys.stderr);return 2
    from PySide6.QtWidgets import QApplication
    from mediakiosk.window import MainWindow
    app=QApplication(sys.argv[:1]); app.setApplicationName('MediaKiosk'); app.setOrganizationName('MediaKiosk')
    from PySide6.QtCore import QTimer
    win=MainWindow(cfg,opts.config,opts.windowed); win.show_local()
    # Let SIGTERM from the session supervisor close virtual inputs and child apps.
    signal.signal(signal.SIGTERM,lambda *_:app.quit())
    signal.signal(signal.SIGINT,lambda *_:app.quit())
    signal_timer=QTimer(); signal_timer.timeout.connect(lambda:None); signal_timer.start(200)
    app.aboutToQuit.connect(win.close)
    return app.exec()
if __name__=='__main__':raise SystemExit(main())
