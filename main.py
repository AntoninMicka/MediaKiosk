#!/usr/bin/env python3
import argparse,sys,signal
from pathlib import Path
from mediakiosk.config import load

def main():
    import logging
    import faulthandler
    faulthandler.enable(all_threads=True)
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(name)s: %(message)s')
    parser=argparse.ArgumentParser(description='MediaKiosk – etapa 3')
    parser.add_argument('--windowed',action='store_true',help='Vývojový režim bez fullscreen na malém displeji')
    parser.add_argument('--config',type=Path,help='Alternativní konfigurační soubor')
    opts=parser.parse_args()
    try:
        cfg=load(opts.config)

    except (OSError,ValueError,KeyError,TypeError) as e:
        print(f'Chyba konfigurace: {e}',file=sys.stderr);return 2
    from mediakiosk.displays import configure_x11_layout
    configure_x11_layout(cfg['display'], windowed=opts.windowed)
    from PySide6.QtWidgets import QApplication, QMessageBox
    from PySide6.QtCore import Qt, QCoreApplication
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
    from mediakiosk.splash import startup_splash
    app=QApplication(sys.argv[:1]); app.setApplicationName('MediaKiosk'); app.setOrganizationName('MediaKiosk')
    # Do this after Qt selects the process locale and before starting worker threads.
    from mediakiosk.mpv_core import ensure_numeric_locale
    ensure_numeric_locale()
    screens=app.screens(); local=cfg['display'].get('local','')
    screen=next((s for s in screens if s.name()==local),app.primaryScreen())
    splash=startup_splash(screen,opts.windowed) if screen else None
    app.processEvents()
    from mediakiosk.routing import configure_browser_audio
    audio_error = None
    try: configure_browser_audio(cfg['audio'])
    except (OSError, ValueError) as exc:
        import os
        audio_error = str(exc)
        os.environ['QTWEBENGINE_CHROMIUM_FLAGS'] = os.environ.get('QTWEBENGINE_CHROMIUM_FLAGS', '') + ' --mute-audio'
    from mediakiosk.drm import configure_widevine
    try:
        widevine = configure_widevine(cfg.get('drm', {}))
        print('Widevine CDM:', widevine or 'nenalezen; použij instalátor --with-drm', flush=True)
    except (OSError, ValueError) as exc:
        print('Widevine CDM: '+str(exc), file=sys.stderr, flush=True)
    from mediakiosk.window import MainWindow
    from PySide6.QtCore import QTimer
    win=MainWindow(cfg,opts.config,opts.windowed); win.show_local()
    if splash:splash.finish(win)
    if audio_error:
        QMessageBox.warning(win, 'Webový zvuk je vypnutý', audio_error+' Oprav nastavení a restartuj kiosk.')
    # Let SIGTERM from the session supervisor close virtual inputs and child apps.
    signal.signal(signal.SIGTERM,lambda *_:app.quit())
    signal.signal(signal.SIGINT,lambda *_:app.quit())
    signal_timer=QTimer(); signal_timer.timeout.connect(lambda:None); signal_timer.start(200)
    app.aboutToQuit.connect(win.close)
    return app.exec()
if __name__=='__main__':raise SystemExit(main())
