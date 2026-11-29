#!/usr/bin/env python3
import argparse,sys
from pathlib import Path
from mediakiosk.config import load

def main():
    parser=argparse.ArgumentParser(description='MediaKiosk – etapa 1')
    parser.add_argument('--windowed',action='store_true',help='Vývojový režim bez fullscreen na malém displeji')
    parser.add_argument('--config',type=Path,help='Alternativní konfigurační soubor')
    opts=parser.parse_args()
    try:cfg=load(opts.config)
    except (OSError,ValueError,KeyError,TypeError) as e:
        print(f'Chyba konfigurace: {e}',file=sys.stderr);return 2
    from PySide6.QtWidgets import QApplication
    from mediakiosk.window import MainWindow
    app=QApplication(sys.argv[:1]); app.setApplicationName('MediaKiosk'); app.setOrganizationName('MediaKiosk')
    win=MainWindow(cfg,opts.config,opts.windowed); win.show_local()
    return app.exec()
if __name__=='__main__':raise SystemExit(main())
