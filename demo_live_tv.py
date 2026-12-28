#!/usr/bin/env python3
"""Standalone frontend demo: no tuner, audio changes or saved configuration."""
import argparse
import sys
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QStackedWidget
from mediakiosk.live_tv import LiveTvPage, LiveTvControls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--screenshots', type=Path, help='Save both views and exit (supports QT_QPA_PLATFORM=offscreen)')
    args = parser.parse_args()
    app = QApplication(sys.argv[:1])
    window = QWidget()
    window.setWindowTitle('MediaKiosk – demo Živé TV')
    window.resize(1024, 600)
    window.setStyleSheet('''QWidget {background:#181b20;color:#e5e9ef;font-size:15px;}
        QPushButton {background:#303742;border:1px solid #49515d;border-radius:5px;padding:6px;min-height:30px;}
        QPushButton:disabled {color:#777;}
        QPushButton:checked {background:#33577c;}
    ''')
    layout = QVBoxLayout(window)
    note = QLabel('DEMO · ukázkové kanály · bez vysílání a bez změn nastavení')
    layout.addWidget(note)
    stack = QStackedWidget()
    layout.addWidget(stack, 1)
    page = LiveTvPage({'id': 'demo-live-tv', 'name': 'Živá TV'})
    page.video.setStyleSheet('background:qlineargradient(x1:0,y1:0,x2:1,y2:1,stop:0 #142f45,stop:1 #294b44);font-size:26px;')
    remote = LiveTvControls(model=page.selection)
    stack.addWidget(page); stack.addWidget(remote)
    names = ['ČT1', 'ČT2', 'ČT24', 'ČT sport', 'Nova', 'Prima', 'ČT :D / art', 'CNN Prima NEWS', 'Seznam.cz TV']
    page.selection.set_channels([{'id':str(i),'name':name,'now':'Ukázkový pořad · 18:00–19:00',
                                   'next':'Další ukázkový pořad · 19:00–20:00'} for i,name in enumerate(names)], '3')
    def update_title():
        name = page.selection.channels[page.selection.index]['name']
        page.video.setText(f'{name}\n\nUkázková plocha obrazu\nBez živého vysílání')
    page.selection.changed.connect(update_title)
    update_title()
    row = QHBoxLayout(); layout.addLayout(row)
    title = QLabel('▣ Živá TV'); row.addWidget(title); row.addStretch()
    switch = QPushButton('TV →'); row.addWidget(switch)
    def toggle():
        external = stack.currentWidget() is page
        page.set_external(external)
        stack.setCurrentWidget(remote if external else page)
        switch.setText('← Zpět' if external else 'TV →')
        note.setText('DEMO · obraz na TV, zde ovládání kanálů' if external else
                     'DEMO · ukázkové kanály · bez vysílání a bez změn nastavení')
    switch.clicked.connect(toggle)
    window.show()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
        app.processEvents()
        window.grab().save(str(args.screenshots / 'live-tv-local.png'))
        page.overlay_toggle.click(); app.processEvents()
        window.grab().save(str(args.screenshots / 'live-tv-overlay.png'))
        toggle(); app.processEvents()
        window.grab().save(str(args.screenshots / 'live-tv-remote.png'))
        return 0
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
