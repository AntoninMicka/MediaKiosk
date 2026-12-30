from pathlib import Path
import os
import logging
from PySide6.QtCore import Qt,QTimer,QSignalBlocker
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QGridLayout,QVBoxLayout,QHBoxLayout,
    QStackedWidget,QLabel,QPushButton,QSlider,QScrollArea,QMessageBox,QDialog,QSizePolicy,QFrame,QListWidget)
from .browser import ApplicationManager
from .live_tv import LiveTvPage, LiveTvControls
from .audio import AudioManager
from .settings import SettingsDialog
from .config import save
from .hardware import HardwareController
from .tv_session import TvSession
from .cec import CecController
from .cec_input import CecInput
from .displays import drm_connectors, output_loss_reason, connector_name
from .splash import SplashSurface, LogoApplication
from .touch import TouchMapper, TOUCH_DISPLAY_2_OUTPUT
from .input import InputManager
from .smart_home_embedded import SmartHomeDashboard
from .presentation import PresentationGuard, VirtualPointer
from .display_power import DisplayPower
from .remote import RemoteControlWidget
from .remote_input import RemoteInputRouter, context_menu_for_focus
from .external import ExternalApplication, focus_window, focused_window, command

class ExternalWindow(QWidget):
    def __init__(self,on_close):
        super().__init__(None); self.on_close=on_close; self.setWindowTitle('MediaKiosk – TV'); self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.layout=QVBoxLayout(self); self.layout.setContentsMargins(0,0,0,0)
    def closeEvent(self,event):
        event.ignore(); self.on_close()

class MainWindow(QMainWindow):
    def __init__(self,cfg,path=None,windowed=False):
        super().__init__(); self.cfg=cfg; self.path=path; self.windowed=windowed
        self.setWindowTitle('MediaKiosk'); self.resize(1024,600)
        if not windowed:self.setWindowFlag(Qt.WindowType.FramelessWindowHint)
        self.output_screen=None; self.output_baseline={}; self.output_identity=None; self.output_epoch=0; self.cec_context=None
        self.watched_screens=set()
        self.control_screen = None
        self.touch_output_known = False
        self.touch_mapper = None
        self.external=False; self.current=None; self.selected=None; self.shutting=False
        self.control_app=None; self.control_id=None
        self.host=QWidget(); self.setCentralWidget(self.host); grid=QGridLayout(self.host)
        grid.setContentsMargins(4,4,4,4); grid.setSpacing(4)
        grid.setColumnStretch(0,1); grid.setRowStretch(0,1)
        self.content=QStackedWidget(); grid.addWidget(self.content,0,0)
        self.local_page=QWidget(); self.local_layout=QVBoxLayout(self.local_page); self.local_layout.setContentsMargins(0,0,0,0)
        self.empty=QLabel('Vyber nebo přidej aplikaci v Nastavení.'); self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter); self.empty.setWordWrap(True); self.local_layout.addWidget(self.empty)
        self.content.addWidget(self.local_page)
        self.presentation=PresentationGuard(self)
        self.display_power=DisplayPower(cfg.get('display',{}).get('power',{}),self)
        self.virtual_pointer=VirtualPointer()
        self.pointer_position=None; self.pointer_context=None; self.pointer_bounds=None
        self.input=InputManager(self.focus_target,pointer=self.pointer_target,motion=self.move_remote_pointer)
        self.remote=RemoteControlWidget(self.input,self.media_command); self.remote_title=self.remote.title
        self.content.addWidget(self.remote)
        self.live_tv_remote=LiveTvControls()
        self.content.addWidget(self.live_tv_remote)
        self.control_page=QWidget(); self.control_layout=QVBoxLayout(self.control_page)
        self.control_layout.setContentsMargins(0,0,0,0)
        self.content.addWidget(self.control_page)
        self.parking=QWidget(self); self.parking.hide()
        data_dir=Path(os.environ.get('XDG_DATA_HOME',str(Path.home()/'.local/share')))/'mediakiosk'/'browser'
        self.apps=ApplicationManager(self.parking,data_dir)
        self.tv=ExternalWindow(self.return_local)
        self.idle_tv=SplashSurface()
        self.tv_menu=QListWidget(self.tv)
        self.tv_menu.setStyleSheet('background:rgba(20,28,40,220);font-size:28px;padding:20px;')
        self.tv_menu.hide()
        self.tv_menu.itemActivated.connect(lambda item:self.activate_tv_app())
        self.tv_session=TvSession(self)
        self.tv_session.ready.connect(self.move_to_tv)
        self.tv_session.status.connect(self.show_tv_status)
        self.tv_session.warning.connect(self.tv_idle_warning)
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
        self.hardware_status='Enkodér: vypnutý'
        self.hardware=HardwareController(cfg.get('hardware',{}),self)
        self.hardware.turn.connect(self.audio.adjust_volume); self.hardware.mute.connect(self.audio.toggle_mute)
        self.hardware.status.connect(self.set_hardware_status)
        self.enable_volume(False)
        # Bottom bar scrolls, settings and TV switch remain fixed.
        bottom=QWidget(); bottom.setFixedHeight(64); bl=QHBoxLayout(bottom); bl.setContentsMargins(0,0,0,0); bl.setSpacing(4)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); scroll.setFrameShape(QFrame.Shape.NoFrame); scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.bar=QWidget(); self.bar_layout=QHBoxLayout(self.bar); self.bar_layout.setContentsMargins(0,0,0,0); self.bar_layout.setSpacing(4); scroll.setWidget(self.bar); bl.addWidget(scroll,1)
        tv_remote=QPushButton('Ovladač TV'); tv_remote.clicked.connect(self.tv_remote); bl.addWidget(tv_remote)
        settings=QPushButton('⚙ Nastavení'); settings.setFixedWidth(112); settings.clicked.connect(self.settings); bl.addWidget(settings)
        power=QPushButton('⏻'); power.setToolTip('Napájení'); power.setFixedWidth(64); power.clicked.connect(self.power_menu); bl.addWidget(power)
        grid.addWidget(bottom,1,0)
        self.switch=QPushButton('TV →'); self.switch.setFixedSize(80,64); self.switch.clicked.connect(self.toggle_display); grid.addWidget(self.switch,1,1)
        self.buttons={}
        self.focus_timer=QTimer(self); self.focus_timer.setInterval(200)
        self.focus_timer.timeout.connect(self.check_input_focus); self.focus_timer.start()
        self.cec=CecController(self,receive_keys=cfg.get('cec',{}).get('receiveKeys',False)); self.cec.power.connect(self.cec_power)
        self.cec_timer=QTimer(self); self.cec_timer.setInterval(10000)
        self.cec_timer.timeout.connect(self.poll_tv_power); self.cec_timer.start()
        self.display_timer=QTimer(self); self.display_timer.setInterval(1000)
        self.display_timer.timeout.connect(self.ensure_screen); self.display_timer.start()
        for screen in QApplication.screens():self.watch_screen(screen)
        self.apply_apps()
        QApplication.instance().screenAdded.connect(self.screens_changed); QApplication.instance().screenRemoved.connect(self.screen_removed)
        self.setStyleSheet('''QMainWindow,QWidget{background:#181b20;color:#e5e9ef;font-size:17px;} QPushButton{background:#303742;border:1px solid #49515d;border-radius:5px;padding:6px;min-height:30px;} QPushButton:checked{background:#33577c;} QPushButton:disabled{color:#777;background:#24272c;} QLineEdit,QComboBox,QSpinBox,QListWidget{background:#222832;border:1px solid #49515d;padding:4px;} QSlider::groove:vertical{background:#353e49;width:10px;border-radius:5px;} QSlider::handle:vertical{background:#89b7e5;height:22px;margin:0 -7px;border-radius:7px;}''')
        self.remote_input=RemoteInputRouter(self,self.remote_action,cfg.get("remoteInput",{}),self.remote_navigation)
        self.cec_input=CecInput(cfg.get("cec",{}),self)
        self.cec_input.key.connect(self.remote_input.inject)
    def show_tv_status(self, text):
        self.statusBar().show()
        self.statusBar().showMessage(text)

    def tv_idle_warning(self, visible):
        self.idle_tv.message = ('TV se za 5 minut uspí. Vyber aplikaci ovladačem.'
                                if visible else 'Připraveno k přehrávání')
        self.idle_tv.update()
        if visible:self.statusBar().showMessage(self.idle_tv.message)
        else:self.statusBar().clearMessage()

    def show_tv_menu(self):
        screen=self.external_screen()
        if screen is None:return
        self.tv_menu_ids=[id for id,spec in self.apps.specs.items() if spec.get('allowExternalDisplay',False)]
        self.tv_menu.clear()
        self.tv_menu.addItems([self.apps.specs[id]['name'] for id in self.tv_menu_ids])
        self.tv_menu_ids.append(None)
        self.tv_menu.addItem('⏻ Vypnout')
        if self.tv_menu_ids:self.tv_menu.setCurrentRow(self.tv_menu_ids.index(self.selected) if self.selected in self.tv_menu_ids else 0)
        if not self.external:
            self.idle_tv.hide()
            self.tv.winId(); self.tv.windowHandle().setScreen(screen)
            self.tv.setGeometry(screen.geometry()); self.tv.showFullScreen()
        self.tv_menu.setGeometry(30,30,min(600,screen.geometry().width()-60),screen.geometry().height()-60)
        self.tv_menu.show(); self.tv_menu.raise_()

    def activate_tv_app(self):
        row=self.tv_menu.currentRow()
        if row<0:return
        id=self.tv_menu_ids[row]
        self.tv_menu.hide()
        if id is None:
            self.power_menu(on_tv=True)
            if not self.external:self.tv.hide(); self.update_idle_tv()
            return
        if id!=self.selected:
            if self.external:self.return_local()
            self.select(id)
        if not self.external:self.toggle_display()

    def tv_remote_key(self, action):
        if action=='home':self.show_tv_menu(); return True
        if self.tv_menu.isVisible():
            if action in ('up','down','left','right') and self.tv_menu.count():
                delta=-1 if action in ('up','left') else 1
                self.tv_menu.setCurrentRow((self.tv_menu.currentRow()+delta)%self.tv_menu.count())
            elif action=='activate':self.activate_tv_app()
            elif action=='back':
                self.tv_menu.hide()
                if not self.external:self.tv.hide(); self.update_idle_tv()
            return True
        if not self.external:
            self.show_tv_menu(); return True
        if action in ('up','down','left','right','activate'):
            if isinstance(self.current,LiveTvPage):self.current.remote_navigation(action)
            elif action in ('left','right'):self.step_volume(-5 if action=='left' else 5)
            else:
                from PySide6.QtGui import QKeyEvent
                from PySide6.QtCore import QEvent
                target=self.tv.focusWidget() or getattr(self.current,'view',self.current)
                key={'up':Qt.Key.Key_Up,'down':Qt.Key.Key_Down,'activate':Qt.Key.Key_Return}[action]
                self.remote_input.tv_forwarding=True
                try:
                    for kind in (QEvent.Type.KeyPress,QEvent.Type.KeyRelease):
                        QApplication.sendEvent(target,QKeyEvent(kind,key,Qt.KeyboardModifier.NoModifier))
                finally:self.remote_input.tv_forwarding=False
        elif action=='back':
            if isinstance(self.current,LiveTvPage):
                if not self.current.remote_navigation('back'):self.current.show_controls(False)
            elif hasattr(self.current,'view'):self.current.view.back()
        elif action=='context_menu':
            if isinstance(self.current,LiveTvPage):self.current.remote_navigation(action)
            else:self.show_tv_menu()
        else:
            control=self.control_app; self.control_app=None
            try:self.remote_action(action)
            finally:self.control_app=control
        return True

    def remote_navigation(self,action):
        focus=QApplication.focusWidget()
        if focus is None:return False
        if action in ('left','right') and self.control_app is None:
            view=getattr(self.current,'view',None)
            if (focus is self or focus is self.current or focus is view or
                    (view is not None and focus is view.focusProxy())):
                self.step_volume(-5 if action=='left' else 5)
                return True
        # Return/Enter does not click ordinary non-default QPushButtons in Qt.
        # The router already excludes text input, modal dialogs and autorepeat.
        if action=='activate' and isinstance(focus,QPushButton):
            focus.click()
            return True
        if not isinstance(self.current,LiveTvPage) or self.control_app is not None:return False
        if not (focus is self.current or self.current.isAncestorOf(focus) or
                (self.external and (focus is self.live_tv_remote or self.live_tv_remote.isAncestorOf(focus)))):return False
        if not self.external and action=='activate' and focus is not self.current:return False
        return self.current.remote_navigation(action)
    def remote_action(self,action):
        if action in ("play_pause","stop"):
            self.media_command(164 if action=="play_pause" else 166,local=True)
        elif action in ('volume_up','volume_down'):
            self.step_volume(5 if action=='volume_up' else -5)
        elif action=='mute':self.audio.toggle_mute()
        elif action in ('channel_up','channel_down'):
            if isinstance(self.current,LiveTvPage):self.media_command(163 if action=='channel_up' else 165,local=True)
        elif action=="home":
            self.activateWindow()
            button=self.buttons.get(self.selected) or next(iter(self.buttons.values()),None)
            if button:button.setFocus()
        elif action=="back":
            if self.control_app is not None:self.show_remote_controls()
            elif isinstance(self.current,LiveTvPage):self.current.show_controls(False)
            elif self.current is not None and hasattr(self.current,"view"):
                if self.current.view.history().canGoBack():self.current.view.back()
        elif action=="context_menu":
            context_menu_for_focus()
    def moveEvent(self,event):
        super().moveEvent(event)
        current=getattr(self,'current',None)
        if isinstance(current,ExternalApplication):QTimer.singleShot(0,current.place_window)
    def poll_tv_power(self):
        cec=self.cfg.get('cec',{})
        if not self.shutting and self.external and cec.get('monitorPower') and cec.get('device'):
            if self.cec.running:return
            self.cec_context=(cec['device'],self.output_epoch)
            self.cec.run(cec['device'],'power')
    def cec_power(self,state):
        cfg=self.cfg.get('cec',{})
        if self.external and cfg.get('monitorPower') and self.cec_context==(cfg.get('device'),self.output_epoch) and state=='standby':
            self.fallback_local('TV hlásí standby přes vybraný CEC adaptér.')
    def set_hardware_status(self,message):
        self.hardware_status=message; logging.getLogger(__name__).info(message)
    def watch_screen(self,screen):
        if screen in self.watched_screens:return
        self.watched_screens.add(screen)
        screen.geometryChanged.connect(self.display_geometry_changed)
        screen.availableGeometryChanged.connect(self.display_geometry_changed)
    def display_geometry_changed(self,*args):
        self.virtual_pointer.hide()
        self.pointer_context=None; self.pointer_bounds=None; self.pointer_position=None
        self.update_idle_tv()
        self.reposition_control()
        if self.touch_mapper:self.touch_mapper.invalidate()
        QTimer.singleShot(0,self.ensure_screen)
        if self.external and self.current and self.output_screen in QApplication.screens():
            self.remote.reset()
            self.tv.setGeometry(self.output_screen.geometry())
            if isinstance(self.current,ExternalApplication):self.current.set_external(True)
    def media_command(self,code,local=False):
        if (not self.external and not local) or self.current is None or self.control_app is not None:return
        target=self.current
        if isinstance(target,LiveTvPage):
            target.media_command(code); return
        if isinstance(target,(SmartHomeDashboard,LogoApplication)):return
        if isinstance(target,ExternalApplication):
            self.input.key(code,True); self.input.key(code,False)
        else:
            self.remote.status.setText('Ovládám webový přehrávač…')
            target.media.run(code,self.remote.status.setText,
                allowed=lambda:not self.shutting and (self.external or local) and self.current is target and self.control_app is None)
    def target_id(self):
        if not self.external or self.current is None or getattr(self,'control_app',None) is not None:return None
        return self.current.target if isinstance(self.current,ExternalApplication) else int(self.tv.winId())
    def pointer_target(self):
        if isinstance(self.current,(ExternalApplication,LiveTvPage,LogoApplication)):return False
        if not self.focus_target():return False
        target=self.target_id()
        geometry=command('xdotool','getwindowgeometry','--shell',str(target))
        location=command('xdotool','getmouselocation','--shell')
        try:
            g=dict(line.split('=',1) for line in geometry.splitlines())
            p=dict(line.split('=',1) for line in location.splitlines())
            x,y=int(p['X']),int(p['Y']); gx,gy=int(g['X']),int(g['Y'])
            width,height=int(g['WIDTH']),int(g['HEIGHT'])
            if width<=0 or height<=0:return False
            bounds=(gx,gy,width,height); context=(target,bounds,self.output_epoch)
            if context!=self.pointer_context:
                self.pointer_context=context; self.pointer_bounds=bounds
                self.pointer_position=(x,y) if gx<=x<gx+width and gy<=y<gy+height else (gx+width//2,gy+height//2)
            # Touch on the control screen must not reset the virtual TV position.
            if (x,y)!=self.pointer_position:
                if command('xdotool','mousemove',*(str(v) for v in self.pointer_position)) is None:return False
            self.virtual_pointer.display_at(self.pointer_position,self.pointer_bounds)
            return True
        except (AttributeError,KeyError,ValueError):return False
    def move_remote_pointer(self,dx,dy):
        if getattr(self,'control_app',None) is not None:return False
        if isinstance(self.current,(ExternalApplication,LiveTvPage,LogoApplication)):return False
        if self.pointer_bounds is None or self.pointer_position is None:return False
        gx,gy,width,height=self.pointer_bounds; x,y=self.pointer_position
        position=(max(gx,min(gx+width-1,x+dx)),max(gy,min(gy+height-1,y+dy)))
        if command('xdotool','mousemove',*(str(v) for v in position)) is None:return False
        self.pointer_position=position
        self.virtual_pointer.display_at(position,self.pointer_bounds)
        return True
    def maintain_tv_focus(self):
        if self.shutting or not self.external or self.current is None:return
        if QApplication.activeModalWidget() or QApplication.activePopupWidget():return
        if isinstance(self.current,ExternalApplication):
            target=self.current.target
            if not target or self.current.visible_windows()!={target}:return
            if QApplication.platformName()=='xcb' and focused_window()!=str(target):
                # Reuse the existing placement and process ownership checks.
                control=self.control_app; self.control_app=None
                try:self.focus_target()
                finally:self.control_app=control
            return
        if not self.tv.isVisible():return
        target=self.tv_menu if self.tv_menu.isVisible() else getattr(self.current,'view',self.current)
        if QApplication.activeWindow() is not self.tv:
            self.tv.activateWindow()
        focus=QApplication.focusWidget()
        if focus is None or (focus is not target and not target.isAncestorOf(focus)):
            target.setFocus(Qt.FocusReason.OtherFocusReason)
        if QApplication.platformName()=='xcb':
            window=int(self.tv.winId())
            if focused_window()!=str(window):focus_window(window)
    def check_input_focus(self):
        self.maintain_tv_focus()
        if isinstance(self.current,SmartHomeDashboard):return
        if not self.input.pressed:return
        active=focused_window()
        if active not in (str(int(self.winId())),str(self.target_id())):self.remote.reset()
    def focus_target(self):
        if not self.external or self.current is None or self.shutting or self.control_app is not None:return False
        target=self.target_id()
        if isinstance(self.current,(LiveTvPage,LogoApplication)):return False
        if not isinstance(self.current,ExternalApplication):self.current.view.setFocus()
        if isinstance(self.current,ExternalApplication):
            windows=self.current.visible_windows()
            if not target or windows!={target}:
                self.remote.status.setText('Cílení pozastaveno: proces nemá právě jedno viditelné okno.'); return False
        if isinstance(self.current,ExternalApplication):
            geometry=command('xdotool','getwindowgeometry','--shell',str(target))
            try:
                values=dict(line.split('=',1) for line in geometry.splitlines())
                from PySide6.QtCore import QPoint
                center=QPoint(int(values['X'])+int(values['WIDTH'])//2,int(values['Y'])+int(values['HEIGHT'])//2)
                if not self.tv.screen().geometry().contains(center):
                    self.remote.status.setText('Vstup zablokován: okno není na vybraném TV výstupu.'); return False
            except (AttributeError,ValueError,KeyError):return False
        ok=focus_window(target)
        self.remote.status.setText('Cílové okno ověřeno' if ok else 'Vstup zablokován: nelze ověřit focus cílového okna (X11 + xdotool).')
        return ok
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
        self.audio.adjust_volume(d)
    def apply_apps(self):
        old=self.selected; was_external=self.external
        old_control=self.control_id
        self.hide_control_app(retain=True)
        if self.current:
            self.apps.park(self.current,retain=True); self.current=None
        specs=list(self.cfg['applications'])
        logo_id='logo'
        while any(a['id']==logo_id for a in specs):logo_id+='_'
        specs.append({'id':logo_id,'name':'Logo','icon':'◉','type':'logo',
                      'enabled':True,'keepAlive':True,'allowExternalDisplay':True,'canOverlayRemote':True})
        if self.cfg.get('liveTV',{}).get('enabled',False):
            tv_id='live-tv'
            while any(a['id']==tv_id for a in specs):tv_id+='_'
            specs.append({'id':tv_id,'name':'Živá TV','icon':'▣','type':'livetv',
                          'enabled':True,'keepAlive':True,'allowExternalDisplay':True,
                          'tvheadend':self.cfg.get('liveTV',{}).get('tvheadend',{}), 'audio':dict(self.cfg['audio'])})
        default_id=next((a['id'] for a in specs if a['enabled']),None)
        # Stable ordering keeps the configured order within optional applications.
        specs.sort(key=lambda a:0 if a['type']=='logo' else 1 if a['type']=='livetv' else
                   3 if a.get('integration')=='smart-home' else 2)
        self.apps.configure(specs)
        while self.bar_layout.count():
            item=self.bar_layout.takeAt(0)
            if item.widget():item.widget().deleteLater()
        self.buttons={}
        for id,spec in self.apps.specs.items():
            b=QPushButton(f"{spec.get('icon','◎')} {spec['name']}"); b.setCheckable(True); b.setMinimumWidth(90); b.setSizePolicy(QSizePolicy.Policy.Minimum,QSizePolicy.Policy.Expanding)
            b.clicked.connect(lambda checked=False,id=id:self.select(id)); self.bar_layout.addWidget(b); self.buttons[id]=b
        self.bar_layout.addStretch()
        id=old if old in self.apps.specs else default_id
        self.selected=None
        if id is not None:
            if was_external and not self.apps.specs[id]['allowExternalDisplay']:
                self.external=False; self.tv.hide(); self.content.setCurrentWidget(self.local_page)
            self.select(id)
        else:
            self.external=False; self.tv.hide(); self.empty.show(); self.content.setCurrentWidget(self.local_page)
        if self.external and old_control in self.apps.specs and old_control!=self.selected and self.apps.specs[old_control].get('canOverlayRemote',False):
            self.show_control_app(old_control)
        self.update_switch()
    def select(self,id):
        self.remote.reset()
        if self.external and self.current is not None:
            if id==self.selected:
                self.show_remote_controls();return
            if self.apps.specs[id].get('canOverlayRemote',False):
                self.show_control_app(id);return
            self.check_buttons();return
        if id==self.selected and self.current is not None:
            self.buttons[id].setChecked(True);return
        if self.external and not self.apps.specs[id]['allowExternalDisplay']:
            QMessageBox.information(self,'Výstup','Tato aplikace nepovoluje TV. Nejdříve vrať obsah na malý displej.'); self.check_buttons();return
        self.hide_control_app()
        if self.current is not None:self.apps.park(self.current,retain=False)
        self.current=self.apps.get(id); self.selected=id
        self.place_content(); self.check_buttons(); self.update_switch()
    def show_control_app(self,id):
        if not self.external or self.current is None or id==self.selected or not self.apps.specs[id].get('canOverlayRemote',False):return
        self.remote.reset(); self.virtual_pointer.hide()
        self.pointer_context=None; self.pointer_position=None; self.pointer_bounds=None
        if id!=self.control_id or self.control_app is None:
            self.hide_control_app()
            self.control_app=self.apps.get(id); self.control_id=id
            self.control_app.set_external(False)
            self.control_layout.addWidget(self.control_app,1)
        self.content.setCurrentWidget(self.control_page); self.control_app.show()
        self.check_buttons(); self.update_switch()
    def hide_control_app(self,retain=False):
        if self.control_app is not None:self.apps.park(self.control_app,retain=retain)
        self.control_app=None; self.control_id=None
    def show_remote_controls(self):
        if not self.external or self.current is None:return
        self.remote.reset(); self.hide_control_app()
        self.content.setCurrentWidget(self.live_tv_remote if isinstance(self.current,LiveTvPage) else self.remote)
        self.check_buttons(); self.update_switch()
    def check_buttons(self):
        active=self.control_id if self.control_app is not None else self.selected
        for id,b in self.buttons.items():
            spec=self.apps.specs[id]
            on_tv=self.external and id==self.selected
            b.setChecked(id==active)
            b.setEnabled(not self.external or on_tv or spec.get('canOverlayRemote',False))
            b.setText(f"{spec.get('icon','◎')} {spec['name']}"+(' · TV' if on_tv else ''))
            b.setToolTip('Běží na TV · zobrazit ovládání' if on_tv else '')
    def place_content(self):
        self.virtual_pointer.hide()
        self.pointer_context=None; self.pointer_position=None; self.pointer_bounds=None
        if self.current is None:return
        self.remote.set_touchpad_enabled(not isinstance(self.current,ExternalApplication))
        if isinstance(self.current,LiveTvPage):
            self.live_tv_remote.set_model(self.current.selection)
        self.empty.hide(); self.current.hide()
        if self.external:
            self.tv.layout.addWidget(self.current); self.current.set_external(True)
            self.remote_title.setText(f"{self.current.spec['name']} · TV"); self.content.setCurrentWidget(self.live_tv_remote if isinstance(self.current,LiveTvPage) else self.remote)
        else:
            self.local_layout.addWidget(self.current,1); self.current.set_external(False); self.content.setCurrentWidget(self.local_page)
        self.current.show()
        if isinstance(self.current,LiveTvPage):self.current.setFocus()
        if self.external and not isinstance(self.current,ExternalApplication):getattr(self.current,'view',self.current).setFocus()
    def local_screen(self):
        screens=QApplication.screens(); name=self.cfg['display'].get('local','')
        if name:return next((s for s in screens if s.name()==name), None)
        if self.control_screen in screens:return self.control_screen
        return QApplication.primaryScreen()
    def external_screen(self):
        screens=QApplication.screens(); own=self.screen() if self.isVisible() else self.local_screen(); name=self.cfg['display'].get('external','')
        if name:return next((s for s in screens if s.name()==name and s!=own),None)
        return next((s for s in screens if s!=own),None)
    def touch_topology(self):
        if QApplication.platformName() != 'xcb' or self.shutting:return None
        if not self.touch_output_known:return None
        screen = self.control_screen
        if screen not in QApplication.screens():return None
        # All geometry matters: adding TV can enlarge the X root without moving DSI.
        layout = tuple(sorted((s.name(), s.geometry().x(), s.geometry().y(),
                               s.geometry().width(), s.geometry().height())
                              for s in QApplication.screens()))
        return (screen.name(), layout)
    def reposition_control(self):
        if self.shutting or self.windowed:return
        screen = self.local_screen()
        if screen is not None and self.windowHandle():
            self.windowHandle().setScreen(screen)
            self.setGeometry(screen.geometry())
    def show_local(self):
        s=self.local_screen(); self.control_screen=s; self.winId()
        self.touch_output_known = bool(s and (self.cfg['display'].get('local') or len(QApplication.screens()) == 1
                                             or s.name() == TOUCH_DISPLAY_2_OUTPUT))
        if not self.touch_output_known:
            logging.getLogger(__name__).warning('Dotyk: vyber ovládací displej v Nastavení → Displeje a restartuj kiosk; při startu s více displeji jej nelze bezpečně určit.')
        if s:self.windowHandle().setScreen(s); self.move(s.geometry().topLeft())
        if self.windowed:self.show()
        else:
            if s:self.setGeometry(s.geometry())
            self.showFullScreen()
        self.windowHandle().screenChanged.connect(lambda _:self.update_switch())
        self.update_switch()
        if QApplication.platformName() == 'xcb' and self.touch_mapper is None:
            self.touch_mapper = TouchMapper(self.touch_topology, self)
    def toggle_display(self):
        if self.external:self.return_local();return
        if self.current is None or not self.current.spec['allowExternalDisplay']:return
        self.transfer_selected=self.selected
        self.tv_session.request(self.cfg.get('cec',{}))
    def move_to_tv(self):
        if self.shutting or self.external or self.current is None or not self.current.spec['allowExternalDisplay']:return
        if self.selected!=self.transfer_selected:return
        s=self.external_screen()
        if s is None:
            self.statusBar().showMessage('TV výstup není dostupný.'); return
        self.tv_session.cancel_idle()
        evidence=drm_connectors(); entry=(evidence or {}).get(connector_name(s.name()))
        if entry and entry['status']=='disconnected':
            QMessageBox.information(self,'Výstup','Vybraný fyzický výstup je odpojen.'); return
        self.statusBar().hide()
        self.output_epoch+=1
        self.output_screen=s; self.output_baseline=evidence
        self.output_identity=(s.manufacturer(),s.model(),s.serialNumber())
        self.tv.winId(); self.tv.windowHandle().setScreen(s); self.tv.move(s.geometry().topLeft())
        self.tv.setGeometry(s.geometry())
        self.external=True; self.place_content(); self.tv.showFullScreen(); self.update_switch(); self.maintain_tv_focus()
        QTimer.singleShot(500,self.check_placement)
    def check_placement(self):
        if self.external and self.tv.screen()==self.screen():
            self.return_local(); QMessageBox.warning(self,'Umístění okna','Compositor neumístil okno na druhý displej. Viz README (pravidla oken / X11).')
    def return_local(self):
        if not self.external:return
        self.remote.reset()
        self.hide_control_app()
        self.output_epoch+=1
        self.external=False; self.output_screen=None; self.output_identity=None; self.output_baseline={}
        self.place_content(); self.tv.hide(); self.check_buttons(); self.update_switch()
        if not self.shutting:self.tv_session.idle(self.cfg.get('cec',{}))
    def update_idle_tv(self):
        screen=self.external_screen() if self.isVisible() and not self.shutting else None
        if self.external or screen is None or self.tv_menu.isVisible():
            self.idle_tv.hide(); return
        if screen.geometry().intersects(self.screen().geometry()):
            self.idle_tv.hide(); return
        self.idle_tv.winId()
        self.idle_tv.windowHandle().setScreen(screen)
        self.idle_tv.setGeometry(screen.geometry())
        if not self.idle_tv.isVisible():self.idle_tv.showFullScreen()
        # A compositor may reject placement. Never cover the local controls.
        QTimer.singleShot(100,self.check_idle_placement)
    def check_idle_placement(self):
        if self.idle_tv.isVisible() and (self.external or self.idle_tv.screen()==self.screen()):
            self.idle_tv.hide()
    def update_switch(self):
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating,self.external)
        self.check_buttons()
        if self.external:self.presentation.start()
        else:
            self.presentation.stop()
            self.virtual_pointer.hide()
        self.update_idle_tv()
        self.switch.setText('← Zpět' if self.external else 'TV →'); self.switch.setCheckable(True); self.switch.setChecked(self.external)
        self.switch.setToolTip('Vrátit obsah TV na malý displej' if self.external else 'Přesunout obsah na TV')
        self.switch.setEnabled(self.external or bool(self.current and self.current.spec['allowExternalDisplay'] and self.external_screen()))
    def screens_changed(self,screen):
        self.watch_screen(screen); self.update_switch()
        self.display_geometry_changed()
    def screen_removed(self,screen):
        self.watched_screens.discard(screen)
        if self.touch_mapper:self.touch_mapper.invalidate()
        if self.external and screen==self.output_screen:self.fallback_local('TV výstup zmizel z grafické relace.')
        QTimer.singleShot(0,self.ensure_screen); QTimer.singleShot(0,self.update_switch)
    def fallback_local(self,reason):
        logging.getLogger(__name__).warning('Návrat na lokální výstup: %s',reason)
        self.return_local(); self.statusBar().show(); self.statusBar().showMessage(reason,15000)
    def ensure_screen(self):
        if self.shutting or not self.external:return
        if self.output_screen not in QApplication.screens():
            self.fallback_local('Vybraný TV výstup není dostupný.'); return
        screen=self.output_screen
        if screen==self.screen() or self.tv.screen()!=screen or screen.geometry().isEmpty():
            self.fallback_local('TV okno již není na vybraném samostatném výstupu.'); return
        identity=(screen.manufacturer(),screen.model(),screen.serialNumber())
        reason=output_loss_reason(screen.name(),self.output_baseline,drm_connectors())
        if reason or identity!=self.output_identity:
            self.fallback_local(reason or 'Změnila se identita TV.'); return
        if screen.geometry().intersects(self.screen().geometry()):
            self.fallback_local('Výstupy se překrývají; použij rozšířenou plochu.')
    def power_menu(self, checked=False, on_tv=False):
        from .power import PowerDialog
        self.remote.reset(); self.cec_timer.stop(); self.cec_context=None
        dialog=PowerDialog(self.tv if on_tv else self, owner=self)
        try:dialog.exec()
        finally:
            dialog.deleteLater()
            self.cec_timer.start()
    def tv_remote(self):
        from .tv_remote import TvRemoteDialog
        self.remote.reset(); self.cec_timer.stop(); self.cec_context=None
        try:TvRemoteDialog(self.cfg.get('cec',{}),self).exec()
        finally:
            if not self.shutting:self.cec_timer.start()
    def settings(self):
        self.remote.reset()
        dlg=SettingsDialog(self.cfg,self)
        if dlg.exec()!=QDialog.DialogCode.Accepted:return
        try:save(dlg.cfg,self.path)
        except (OSError,ValueError) as ex:QMessageBox.warning(self,'Chyba uložení',str(ex));return
        drm_changed = self.cfg.get('drm', {}) != dlg.cfg.get('drm', {})
        routing_changed = any(self.cfg['audio'].get(k, '') != dlg.cfg['audio'].get(k, '') for k in ('card','pulseSink','playbackDevice'))
        self.remote_input.configure(dlg.cfg.get("remoteInput",{}))
        self.display_power.configure(dlg.cfg.get('display',{}).get('power',{}),dlg.cfg.get('display',{}).get('local',''))
        self.cec.receive_keys=dlg.cfg.get('cec',{}).get('receiveKeys',False)
        self.cec_input.configure(dlg.cfg.get('cec',{}))
        self.cfg=dlg.cfg; self.audio.configure(self.cfg['audio']); self.hardware.configure(self.cfg.get('hardware',{})); self.apply_apps()
        if drm_changed:
            QMessageBox.information(self, 'DRM nastavení uloženo', 'Pro načtení Widevine restartuj MediaKiosk.')
        if routing_changed:
            QMessageBox.information(self, 'Zvukový výstup uložen', 'Pro změnu výstupu webového zvuku restartuj MediaKiosk.')
        # Display selection only affects next explicit move, local placement next startup.
    def closeEvent(self,event):
        if self.shutting:event.accept(); return
        self.shutting=True
        self.tv_session.stop()
        self.cec_input.stop()
        self.remote_input.stop()
        self.display_power.stop()
        self.presentation.stop()
        self.virtual_pointer.hide()
        self.idle_tv.hide(); self.idle_tv.deleteLater()
        if self.touch_mapper:self.touch_mapper.stop()
        self.display_timer.stop(); self.cec_timer.stop(); self.cec.stop(); self.hardware.stop(); self.focus_timer.stop(); self.remote.reset(); self.input.close(); self.return_local(); self.audio.stop(); self.apps.shutdown(); self.tv.hide(); self.tv.deleteLater(); self.virtual_pointer.deleteLater(); super().closeEvent(event)
