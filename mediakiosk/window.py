from pathlib import Path
import os
from PySide6.QtCore import Qt,QTimer,QSignalBlocker
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QGridLayout,QVBoxLayout,QHBoxLayout,
    QStackedWidget,QLabel,QPushButton,QSlider,QScrollArea,QMessageBox,QDialog,QSizePolicy,QFrame)
from .browser import ApplicationManager
from .audio import AudioManager
from .settings import SettingsDialog
from .config import save

class ExternalWindow(QWidget):
    def __init__(self,on_close):
        super().__init__(None); self.on_close=on_close; self.setWindowTitle('MediaKiosk – TV')
        self.layout=QVBoxLayout(self); self.layout.setContentsMargins(0,0,0,0)
    def closeEvent(self,event):
        event.ignore(); self.on_close()

class MainWindow(QMainWindow):
    def __init__(self,cfg,path=None,windowed=False):
        super().__init__(); self.cfg=cfg; self.path=path; self.windowed=windowed
        self.setWindowTitle('MediaKiosk'); self.resize(1024,600)
        self.external=False; self.current=None; self.selected=None; self.shutting=False
        self.host=QWidget(); self.setCentralWidget(self.host); grid=QGridLayout(self.host)
        grid.setContentsMargins(4,4,4,4); grid.setSpacing(4)
        grid.setColumnStretch(0,1); grid.setRowStretch(0,1)
        self.content=QStackedWidget(); grid.addWidget(self.content,0,0)
        self.local_page=QWidget(); self.local_layout=QVBoxLayout(self.local_page); self.local_layout.setContentsMargins(0,0,0,0)
        self.empty=QLabel('Vyber nebo přidej aplikaci v Nastavení.'); self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter); self.empty.setWordWrap(True); self.local_layout.addWidget(self.empty)
        self.content.addWidget(self.local_page)
        self.remote=QWidget(); remote=QVBoxLayout(self.remote); remote.addStretch()
        self.remote_title=QLabel('Obsah na televizoru'); self.remote_title.setAlignment(Qt.AlignmentFlag.AlignCenter); self.remote_title.setStyleSheet('font-size:24px; font-weight:bold'); remote.addWidget(self.remote_title)
        desc=QLabel('Etapa 1: ovládání fyzickou klávesnicí a myší.\nVirtuální klávesnice, touchpad a multimediální klávesy jsou v TODO.'); desc.setWordWrap(True); desc.setAlignment(Qt.AlignmentFlag.AlignCenter); remote.addWidget(desc); remote.addStretch(); self.content.addWidget(self.remote)
        self.parking=QWidget(self); self.parking.hide()
        data_dir=Path(os.environ.get('XDG_DATA_HOME',str(Path.home()/'.local/share')))/'mediakiosk'/'browser'
        self.apps=ApplicationManager(self.parking,data_dir)
        self.tv=ExternalWindow(self.return_local)
        # Right column (master volume) remains native and permanently visible.
        vp=QWidget(); vp.setFixedWidth(80); vl=QVBoxLayout(vp); vl.setContentsMargins(4,6,4,6)
        title=QLabel('MASTER'); title.setAlignment(Qt.AlignmentFlag.AlignCenter); vl.addWidget(title)
        self.plus=QPushButton('+'); self.minus=QPushButton('−'); self.mute=QPushButton('Mute'); self.value=QLabel('—'); self.value.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.slider=QSlider(Qt.Orientation.Vertical); self.slider.setRange(0,100); self.slider.setTracking(True); self.slider.setTickPosition(QSlider.TickPosition.NoTicks)
        vl.addWidget(self.plus); vl.addWidget(self.slider,1,Qt.AlignmentFlag.AlignHCenter); vl.addWidget(self.value); vl.addWidget(self.minus); vl.addWidget(self.mute)
        self.audio_info=QLabel('ALSA'); self.audio_info.setAlignment(Qt.AlignmentFlag.AlignCenter); self.audio_info.setWordWrap(True); vl.addWidget(self.audio_info)
        grid.addWidget(vp,0,1)
        self.audio=AudioManager(cfg['audio'],self)
        self.audio.changed.connect(self.update_volume); self.audio.available.connect(self.enable_volume); self.audio.status.connect(self.audio_status)
        self.slider.valueChanged.connect(self.slider_changed); self.plus.clicked.connect(lambda:self.step_volume(5)); self.minus.clicked.connect(lambda:self.step_volume(-5)); self.mute.clicked.connect(self.audio.toggle_mute)
        self.enable_volume(False)
        # Bottom bar scrolls, settings and TV switch remain fixed.
        bottom=QWidget(); bottom.setFixedHeight(64); bl=QHBoxLayout(bottom); bl.setContentsMargins(0,0,0,0); bl.setSpacing(4)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame); scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bar=QWidget(); self.bar_layout=QHBoxLayout(self.bar); self.bar_layout.setContentsMargins(0,0,0,0); self.bar_layout.setSpacing(4); scroll.setWidget(self.bar); bl.addWidget(scroll,1)
        settings=QPushButton('⚙ Nastavení'); settings.setFixedWidth(112); settings.clicked.connect(self.settings); bl.addWidget(settings)
        grid.addWidget(bottom,1,0)
        self.switch=QPushButton('TV →'); self.switch.setFixedSize(80,64); self.switch.clicked.connect(self.toggle_display); grid.addWidget(self.switch,1,1)
        self.buttons={}
        self.apply_apps()
        QApplication.instance().screenAdded.connect(self.screens_changed); QApplication.instance().screenRemoved.connect(self.screen_removed)
        self.setStyleSheet('''QMainWindow,QWidget{background:#181b20;color:#e5e9ef;font-size:15px;} QPushButton{background:#303742;border:1px solid #49515d;border-radius:5px;padding:6px;min-height:30px;} QPushButton:checked{background:#33577c;} QPushButton:disabled{color:#777;background:#24272c;} QLineEdit,QComboBox,QSpinBox,QListWidget{background:#222832;border:1px solid #49515d;padding:4px;} QSlider::groove:vertical{background:#353e49;width:10px;border-radius:5px;} QSlider::handle:vertical{background:#89b7e5;height:22px;margin:0 -7px;border-radius:7px;}''')
    def enable_volume(self,enabled):
        for w in (self.plus,self.minus,self.slider,self.mute):w.setEnabled(enabled)
        if not enabled:self.value.setText('—')
    def audio_status(self,msg):
        self.audio_info.setToolTip(msg); self.audio_info.setText('⚠ ALSA' if 'Pozor' in msg or self.audio.state is None else 'ALSA'); self.audio_info.setStyleSheet('font-size:11px')
    def update_volume(self,value,muted,native):
        self.value.setText(f'{value}%'); self.mute.setText('Unmute' if muted else 'Mute')
        self.mute.setToolTip('Hardwarové ztlumení' if native else 'Náhradní ztlumení na minimum; ticho není zaručeno')
        if not self.slider.isSliderDown():
            with QSignalBlocker(self.slider): self.slider.setValue(value)
    def slider_changed(self,value):
        limit=self.cfg['audio']['maxVolume']
        if value>limit:
            with QSignalBlocker(self.slider): self.slider.setValue(limit)
        self.audio.set_volume(value)
    def step_volume(self,d):
        if self.audio.state is not None:self.audio.set_volume(self.audio.state.volume+d)
    def apply_apps(self):
        old=self.selected; was_external=self.external
        if self.current:
            self.apps.park(self.current,retain=True); self.current=None
        self.apps.configure(self.cfg['applications'])
        while self.bar_layout.count():
            item=self.bar_layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.buttons={}
        for id,spec in self.apps.specs.items():
            b=QPushButton(f"{spec.get('icon','◎')} {spec['name']}"); b.setCheckable(True); b.setMinimumWidth(90); b.setSizePolicy(QSizePolicy.Policy.Minimum,QSizePolicy.Policy.Expanding)
            b.clicked.connect(lambda checked=False,id=id:self.select(id)); self.bar_layout.addWidget(b); self.buttons[id]=b
        self.bar_layout.addStretch()
        id=old if old in self.apps.specs else next(iter(self.apps.specs),None)
        self.selected=None
        if id is not None:
            if was_external and not self.apps.specs[id]['allowExternalDisplay']:
                self.external=False; self.tv.hide(); self.content.setCurrentWidget(self.local_page)
            self.select(id)
        else:
            self.external=False; self.tv.hide(); self.empty.show(); self.content.setCurrentWidget(self.local_page)
        self.update_switch()
    def select(self,id):
        if id==self.selected and self.current is not None:
            self.buttons[id].setChecked(True);return
        if self.external and not self.apps.specs[id]['allowExternalDisplay']:
            QMessageBox.information(self,'Výstup','Tato aplikace nepovoluje TV. Nejdříve vrať obsah na malý displej.'); self.check_buttons();return
        if self.current is not None:self.apps.park(self.current,retain=False)
        self.current=self.apps.get(id); self.selected=id
        self.place_content(); self.check_buttons(); self.update_switch()
    def check_buttons(self):
        for id,b in self.buttons.items():b.setChecked(id==self.selected)
    def place_content(self):
        if self.current is None:return
        self.empty.hide(); self.current.hide()
        if self.external:
            self.tv.layout.addWidget(self.current); self.current.set_external(True)
            self.remote_title.setText(f"{self.current.spec['name']} · TV"); self.content.setCurrentWidget(self.remote)
        else:
            self.local_layout.addWidget(self.current,1); self.current.set_external(False); self.content.setCurrentWidget(self.local_page)
        self.current.show()
    def local_screen(self):
        screens=QApplication.screens(); name=self.cfg['display'].get('local','')
        return next((s for s in screens if name and s.name()==name),QApplication.primaryScreen())
    def external_screen(self):
        screens=QApplication.screens(); own=self.screen() if self.isVisible() else self.local_screen(); name=self.cfg['display'].get('external','')
        if name:return next((s for s in screens if s.name()==name and s!=own),None)
        return next((s for s in screens if s!=own),None)
    def show_local(self):
        s=self.local_screen(); self.winId()
        if s:self.windowHandle().setScreen(s); self.move(s.geometry().topLeft())
        if self.windowed:self.show()
        else:self.showFullScreen()
        self.windowHandle().screenChanged.connect(lambda _:self.update_switch())
        self.update_switch()
    def toggle_display(self):
        if self.external:self.return_local();return
        if self.current is None or not self.current.spec['allowExternalDisplay']:return
        s=self.external_screen()
        if s is None:return
        self.tv.winId(); self.tv.windowHandle().setScreen(s); self.tv.move(s.geometry().topLeft())
        self.external=True; self.place_content(); self.tv.showFullScreen(); self.update_switch()
        QTimer.singleShot(500,self.check_placement)
    def check_placement(self):
        if self.external and self.tv.screen()==self.screen():
            self.return_local(); QMessageBox.warning(self,'Umístění okna','Compositor neumístil okno na druhý displej. Viz README (pravidla oken / X11).')
    def return_local(self):
        if not self.external:return
        self.external=False; self.place_content(); self.tv.hide(); self.update_switch()
    def update_switch(self):
        self.switch.setText('← Zpět' if self.external else 'TV →'); self.switch.setCheckable(True); self.switch.setChecked(self.external)
        self.switch.setEnabled(self.external or bool(self.current and self.current.spec['allowExternalDisplay'] and self.external_screen()))
    def screens_changed(self,*args):self.update_switch()
    def screen_removed(self,s):
        if self.external:QTimer.singleShot(0,self.ensure_screen)
        QTimer.singleShot(0,self.update_switch)
    def ensure_screen(self):
        if self.external and (self.external_screen() is None or self.tv.screen()==self.screen()):self.return_local()
    def settings(self):
        dlg=SettingsDialog(self.cfg,self)
        if dlg.exec()!=QDialog.DialogCode.Accepted:return
        try:save(dlg.cfg,self.path)
        except (OSError,ValueError) as ex:QMessageBox.warning(self,'Chyba uložení',str(ex));return
        self.cfg=dlg.cfg; self.audio.configure(self.cfg['audio']); self.apply_apps()
        # Display selection only affects next explicit move, local placement next startup.
    def closeEvent(self,event):
        self.shutting=True; self.return_local(); self.audio.stop(); self.apps.shutdown(); self.tv.hide(); self.tv.deleteLater(); super().closeEvent(event)
