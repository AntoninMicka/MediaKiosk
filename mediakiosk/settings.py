import json
from copy import deepcopy
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QVBoxLayout,QHBoxLayout,QFormLayout,
    QWidget,QTabWidget,QListWidget,QListWidgetItem,QPushButton,QLineEdit,QCheckBox,QComboBox,
    QSpinBox,QLabel,QMessageBox,QInputDialog,QApplication,QPlainTextEdit,QFileDialog,QScrollArea)
from PySide6.QtCore import Qt
from .config import catalog,new_app,validate
from .cec import CecController
from .smart_home_embedded import embedded_app, suggested_library

class SettingsDialog(QDialog):
    def __init__(self,cfg,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Nastavení MediaKiosk')
        self.resize(820,470)
        self.cfg=deepcopy(cfg)
        self.index=-1
        self.loading=False
        root=QVBoxLayout(self); tabs=QTabWidget(); root.addWidget(tabs)
        apps=QWidget(); tabs.addTab(apps,'Aplikace'); layout=QHBoxLayout(apps)
        left=QVBoxLayout(); layout.addLayout(left,1)
        self.items=QListWidget(); left.addWidget(self.items)
        self.items.currentRowChanged.connect(self.select)
        for title,fn in [('Z katalogu',self.add_catalog),('Vlastní URL',self.add_custom),('Externí aplikace',self.add_external),('Domácnost (Qt)',self.add_smart_home),('↑ Nahoru',lambda:self.move(-1)),('↓ Dolů',lambda:self.move(1)),('Odstranit',self.remove)]:
            b=QPushButton(title); b.clicked.connect(fn); left.addWidget(b)
        right=QWidget(); form=QFormLayout(right); layout.addWidget(right,2)
        self.name=QLineEdit(); self.url=QLineEdit(); self.icon=QLineEdit()
        self.executable=QLineEdit(); self.arguments=QLineEdit(); self.arguments.setPlaceholderText('["--argument", "hodnota"]')
        self.library=QLineEdit(); self.instance=QLineEdit(); self.offline=QCheckBox('Bez připojení k HA')
        self.enabled=QCheckBox('Zobrazovat v liště'); self.keep=QCheckBox('Ponechat relaci po přepnutí'); self.external=QCheckBox('Povolit přenos na TV')
        for label,field in [('Název',self.name),('URL',self.url),('Executable',self.executable),('Argumenty (JSON)',self.arguments),('Qt knihovna / popis instalace',self.library),('Instance Smart Home',self.instance),('',self.offline),('Ikona (text/emoji)',self.icon),('',self.enabled),('',self.keep),('',self.external)]: form.addRow(label,field)
        self.fields=right
        self.name.textChanged.connect(self.update_item)
        live_tv=QWidget(); tv_scroll=QScrollArea(); tv_scroll.setWidgetResizable(True); tv_scroll.setWidget(live_tv)
        tabs.addTab(tv_scroll,'Živá TV'); tv_layout=QVBoxLayout(live_tv)
        self.live_tv_enabled=QCheckBox('Zobrazovat záložku Živá TV')
        self.live_tv_enabled.setChecked(cfg.get('liveTV',{}).get('enabled',False))
        tv_layout.addWidget(self.live_tv_enabled)
        from .tvh_config import settings as tvh_settings, default_credentials_path
        tvh = tvh_settings(cfg.get('liveTV',{}).get('tvheadend',{}))
        tv_form = QFormLayout(); tv_layout.addLayout(tv_form)
        self.tvh_url = QLineEdit(tvh['url'])
        self.tvh_profile = QLineEdit(tvh['profile'])
        self.tvh_credentials = QLineEdit(tvh['credentialsFile'])
        self.tvh_credentials.setPlaceholderText(str(default_credentials_path()))
        self.tvh_store_credentials=QCheckBox('Uložit nové přihlášení')
        self.tvh_username=QLineEdit(); self.tvh_password=QLineEdit()
        self.tvh_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.tvh_username.setEnabled(False); self.tvh_password.setEnabled(False)
        self.tvh_store_credentials.toggled.connect(self.tvh_username.setEnabled)
        self.tvh_store_credentials.toggled.connect(self.tvh_password.setEnabled)
        tv_form.addRow(self.tvh_store_credentials)
        tv_form.addRow('Uživatel Tvheadendu',self.tvh_username)
        tv_form.addRow('Heslo Tvheadendu',self.tvh_password)
        self.tvh_timeout = QSpinBox(); self.tvh_timeout.setRange(2,60); self.tvh_timeout.setValue(tvh['timeout'])
        self.tvh_retries = QSpinBox(); self.tvh_retries.setRange(0,3); self.tvh_retries.setValue(tvh['retries'])
        self.tvh_mpd_host = QLineEdit(tvh['mpdHost'])
        self.tvh_mpd_port = QSpinBox(); self.tvh_mpd_port.setRange(1,65535); self.tvh_mpd_port.setValue(tvh['mpdPort'])
        for label, field in [('Tvheadend HTTP(S)',self.tvh_url),('Streamovací profil',self.tvh_profile),
                             ('Soubor s přihlášením',self.tvh_credentials),('Timeout (s)',self.tvh_timeout),
                             ('Počet opakování',self.tvh_retries),('MPD server',self.tvh_mpd_host),('MPD port',self.tvh_mpd_port)]:
            tv_form.addRow(label,field)
        info=QLabel('Stanice a EPG z Tvheadendu, živý MPEG-TS přes libmpv. Pro vzdálený backend použij HTTPS. Zvuk používá společné nastavení na kartě Zvuk. MPD se před TV zastaví; hudba se sama neobnovuje. Závislosti: instalátor --with-tv.')
        info.setWordWrap(True); tv_layout.addWidget(info); tv_layout.addStretch()
        audio=QWidget(); tabs.addTab(audio,'Zvuk'); f=QFormLayout(audio)
        self.card=QLineEdit(cfg['audio']['card']); self.card.setPlaceholderText('Výchozí karta ALSA')
        self.control=QLineEdit(cfg['audio']['control']); self.limit=QSpinBox(); self.limit.setRange(1,100); self.limit.setSuffix(' %'); self.limit.setValue(cfg['audio']['maxVolume'])
        self.sink=QLineEdit(cfg['audio'].get('pulseSink','')); self.sink.setPlaceholderText('Automaticky podle ALSA karty')
        self.pcm=QLineEdit(cfg['audio'].get('playbackDevice','')); self.pcm.setPlaceholderText('plughw:KARTA,0 podle ALSA karty')
        f.addRow('PulseAudio / PipeWire sink',self.sink); f.addRow('ALSA PCM výstup',self.pcm)
        f.addRow('ALSA karta (číslo nebo ID)',self.card); f.addRow('Playback mixer',self.control); f.addRow('Limit příkazů z kiosku',self.limit)
        info=QLabel('Výstupy: pactl list short sinks / aplay -L. Směrování webového zvuku se použije po restartu kiosku. Kartu a prvek zjistíš pomocí aplay -l a amixer -c N scontrols. Limit neblokuje změny provedené jiným programem.'); info.setWordWrap(True); f.addRow(info)
        drm=QWidget(); tabs.addTab(drm,'DRM'); f=QFormLayout(drm)
        self.widevine=QLineEdit(cfg.get('drm',{}).get('widevinePath',''))
        self.widevine.setPlaceholderText('Automaticky: systémový Widevine CDM')
        f.addRow('Knihovna libwidevinecdm.so',self.widevine)
        info=QLabel('Widevine se načítá při startu. Po změně restartuj kiosk. Balíček doplní instalátor s --with-drm. Test DRM otevřeš tlačítkem DRM v horní liště webového prohlížeče. Samotná knihovna nezaručuje podporu služby.')
        info.setWordWrap(True); f.addRow(info)
        display=QWidget(); tabs.addTab(display,'Displeje'); f=QFormLayout(display)
        self.local=QComboBox(); self.tv=QComboBox()
        for cb,k in [(self.local,'local'),(self.tv,'external')]:
            cb.addItem('Automatický výběr', '')
            for s in QApplication.screens(): cb.addItem(f'{s.name()} ({s.size().width()}×{s.size().height()})',s.name())
            v=cfg['display'].get(k,'')
            if cb.findData(v)<0: cb.addItem(v+' (odpojeno)',v)
            cb.setCurrentIndex(cb.findData(v))
        self.display_layout=QComboBox()
        self.display_layout.addItem('Ponechat rozložení systému','existing')
        self.display_layout.addItem('RPi Touch Display 2 + HDMI vedle sebe','pi-touch-display-2')
        self.display_layout.setCurrentIndex(self.display_layout.findData(cfg['display'].get('layout','existing')))
        self.display_layout.currentIndexChanged.connect(self.choose_display_layout)
        f.addRow('Rozložení při startu',self.display_layout)
        f.addRow('Ovládací displej',self.local); f.addRow('Externí displej',self.tv)
        info=QLabel('Profil RPi při příštím startu Xorg zruší zrcadlení: DSI-1-2 primární, rotace left; HDMI-1 napravo. Rozložení se použije před startem GUI, potom se namapuje dotyk. Přenos obsahu na TV zůstává ruční. Na Waylandu rozložení řídí compositor.'); info.setWordWrap(True); f.addRow(info)
        power_cfg=cfg.get('display',{}).get('power',{})
        self.backlight=QLineEdit(power_cfg.get('backlight',''))
        self.backlight.setPlaceholderText('/sys/class/backlight/<zařízení>/bl_power')
        self.display_idle=QSpinBox();self.display_idle.setRange(0,1440)
        self.display_idle.setSpecialValueText('Nikdy');self.display_idle.setSuffix(' min')
        self.display_idle.setValue((power_cfg.get('idleSeconds',300)+59)//60)
        self.physical_power=QCheckBox('Krátký stisk fyzického PWR přepíná malý displej')
        self.physical_power.setChecked(power_cfg.get('powerButton',False))
        f.addRow('Podsvit DSI',self.backlight);f.addRow('Uspat malý displej po nečinnosti',self.display_idle)
        f.addRow(self.physical_power)
        note=QLabel('TV při přenosu obsahu zůstává vzhůru. Malý displej zhasíná samostatně přes podsvit; dotyk, klávesnice nebo PWR jej probudí. Oprávnění připraví system-setup --display-power. Dlouhé držení PWR není softwarové vypnutí; zařízení vypínej přes nabídku Napájení.')
        note.setWordWrap(True);f.addRow(note)
        hardware=QWidget(); tabs.addTab(hardware,'Enkodér'); f=QFormLayout(hardware)
        h=cfg.get('hardware',{})
        self.encoder_device=QLineEdit(h.get('device','')); self.encoder_device.setPlaceholderText('/dev/input/by-id/… (prázdné = vypnuto)')
        self.encoder_step=QSpinBox(); self.encoder_step.setRange(1,10); self.encoder_step.setValue(h.get('step',2))
        self.encoder_axis=QSpinBox(); self.encoder_axis.setRange(0,15); self.encoder_axis.setValue(h.get('relativeCode',7))
        self.encoder_mute=QSpinBox(); self.encoder_mute.setRange(0,767); self.encoder_mute.setValue(h.get('muteCode',113))
        self.encoder_invert=QCheckBox('Obrátit směr'); self.encoder_invert.setChecked(h.get('invert',False))
        for label,field in [('Zařízení',self.encoder_device),('Krok (%)',self.encoder_step),('REL kód (REL_DIAL = 7)',self.encoder_axis),('KEY kód mute (113)',self.encoder_mute),('',self.encoder_invert)]:f.addRow(label,field)
        info=QLabel('Pouze vyhrazený enkodér s relativní osou a tlačítkem. Zařízení bude výhradně zachyceno; nepoužívej běžnou klávesnici/myš. Oprávnění nastav cíleným udev pravidlem podle skutečného hardwaru. Stav je v Nastavení otevřeném z kiosku a v logu.')
        info.setWordWrap(True); f.addRow(info)
        if parent is not None and hasattr(parent,'hardware_status'):
            label=QLabel(parent.hardware_status); label.setWordWrap(True); f.addRow(label)
        cec=QWidget(); tabs.addTab(cec,'TV / CEC'); f=QVBoxLayout(cec)
        self.cec=CecController(self); self.cec_device=QComboBox(); self.cec_device.setEditable(True)
        def refresh_cec():
            chosen=self.cec_device.currentText(); self.cec_device.clear(); self.cec_device.addItems(self.cec.adapters()); self.cec_device.setCurrentText(chosen)
        refresh_cec(); self.cec_device.setCurrentText(cfg.get('cec',{}).get('device',''))
        f.addWidget(self.cec_device)
        self.cec_monitor=QCheckBox('Hlídání standby: tento CEC adaptér patří vybranému TV výstupu')
        self.cec_monitor.setChecked(cfg.get('cec',{}).get('monitorPower',False)); f.addWidget(self.cec_monitor)
        self.cec_receive=QCheckBox('Ovládat kiosek ovladačem TV přes CEC')
        self.cec_receive.setChecked(cfg.get('cec',{}).get('receiveKeys',False));f.addWidget(self.cec_receive)
        self.cec.receive_keys=self.cec_receive.isChecked()
        self.cec_receive.toggled.connect(lambda enabled:setattr(self.cec,'receive_keys',enabled))
        status=QLabel(getattr(getattr(parent,'cec_input',None),'message','CEC příjem: dosud neaktivován.'))
        status.setWordWrap(True);f.addWidget(status)
        if parent is not None and hasattr(parent,'cec_input'):parent.cec_input.status.connect(status.setText)
        row=QHBoxLayout(); f.addLayout(row)
        refresh=QPushButton('Najít adaptéry'); refresh.clicked.connect(refresh_cec); row.addWidget(refresh)
        self.cec_buttons=[]
        for label,action in [('Adaptér','inspect'),('Připravit','prepare'),('Zjistit TV','query'),('Zapnout TV','on'),('Standby TV','off')]:
            b=QPushButton(label); b.clicked.connect(lambda checked=False,action=action:self.cec.run(self.cec_device.currentText(),action)); row.addWidget(b); self.cec_buttons.append(b)
        self.cec.busy.connect(lambda busy:[b.setEnabled(not busy) for b in self.cec_buttons])
        info=QLabel('Příjem tlačítek po uložení připraví adaptér jako Playback. Ostatní CEC akce jsou ruční. Příjem ovládá šipky, OK, Zpět, nabídku, Play/Pause, Stop, kanály a hlasitost; podporovaná tlačítka závisí na TV. Připravit nastaví adaptér jako Playback. Zapnutí může podle nastavení TV změnit její zdroj; Volba HDMI kiosku a přepínání vstupů jsou dostupné na samostatné stránce Ovladač TV. CEC nepřesouvá obsah kiosku. Podpora Panasonic Viera plazmy musí být ověřena na konkrétním modelu.')
        info.setWordWrap(True); f.addWidget(info)
        self.cec_output=QPlainTextEdit(); self.cec_output.setReadOnly(True); self.cec.result.connect(self.cec_output.setPlainText); f.addWidget(self.cec_output,1)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); root.addWidget(buttons)
        self.refresh(0)
    @property
    def apps(self): return self.cfg['applications']
    def commit(self):
        if 0<=self.index<len(self.apps):
            self.apps[self.index].update(name=self.name.text().strip(),url=self.url.text().strip(),icon=self.icon.text(),enabled=self.enabled.isChecked(),keepAlive=self.keep.isChecked(),allowExternalDisplay=self.external.isChecked())
            if self.apps[self.index]['type']=='embedded':
                self.apps[self.index].update(libraryPath=self.library.text().strip(),instanceDirectory=self.instance.text().strip(),offline=self.offline.isChecked())
            if self.apps[self.index]['type']=='external':
                try:args=json.loads(self.arguments.text())
                except ValueError:args=None
                self.apps[self.index].update(executable=self.executable.text().strip(),arguments=args)
    def add_smart_home(self):
        library,_=QFileDialog.getOpenFileName(self,'Knihovna / popis instalace Smart Home',suggested_library(),'Smart Home (*.json *.so *.so.*);;Všechny soubory (*)')
        if not library:return
        self.commit(); app=embedded_app(library)
        if 0<=self.index<len(self.apps) and self.apps[self.index].get('integration')=='smart-home':
            previous=self.apps[self.index]
            for key in ('id','name','icon','enabled','keepAlive'):app[key]=previous[key]
            self.apps[self.index]=app; self.refresh(self.index)
        else:
            self.apps.append(app); self.refresh(len(self.apps)-1)
    def add_external(self):
        self.commit(); a=new_app(); a.update(type='external',name='Externí aplikace',executable='',arguments=[])
        self.apps.append(a); self.refresh(len(self.apps)-1)
    def refresh(self,index):
        self.loading=True; self.items.clear()
        for a in self.apps: self.items.addItem(a['name'])
        self.index=-1; self.loading=False
        if self.apps: self.items.setCurrentRow(max(0,min(index,len(self.apps)-1)))
        else: self.select(-1)
    def select(self,i):
        if self.loading:return
        self.commit(); self.index=i; self.fields.setEnabled(i>=0)
        if i<0:return
        self.loading=True; a=self.apps[i]
        external=a['type']=='external'; embedded=a['type']=='embedded'
        self.library.setEnabled(embedded); self.instance.setEnabled(embedded); self.offline.setEnabled(embedded)
        self.library.setText(a.get('libraryPath','')); self.instance.setText(a.get('instanceDirectory','')); self.offline.setChecked(a.get('offline',False))
        self.executable.setEnabled(external); self.arguments.setEnabled(external); self.url.setEnabled(not external and not embedded)
        self.executable.setText(a.get('executable','')); self.arguments.setText(json.dumps(a.get('arguments',[]),ensure_ascii=False))
        self.name.setText(a['name']); self.url.setText(a['url']); self.icon.setText(a.get('icon','◎'))
        self.enabled.setChecked(a['enabled']); self.keep.setChecked(a['keepAlive']); self.external.setChecked(False if a.get('integration')=='smart-home' else a['allowExternalDisplay']); self.external.setEnabled(a.get('integration')!='smart-home'); self.loading=False
    def update_item(self,name):
        if not self.loading and self.items.item(self.index): self.items.item(self.index).setText(name)
    def add_catalog(self):
        templates=catalog(); names=[a['name'] for a in templates]
        name,ok=QInputDialog.getItem(self,'Katalog','Předloha',names,0,False)
        if ok: self.commit(); self.apps.append(new_app(templates[names.index(name)])); self.refresh(len(self.apps)-1)
    def add_custom(self):
        self.commit(); self.apps.append(new_app()); self.refresh(len(self.apps)-1)
    def move(self,d):
        i=self.index; j=i+d
        if 0<=i<len(self.apps) and 0<=j<len(self.apps):
            self.commit(); self.apps[i],self.apps[j]=self.apps[j],self.apps[i]; self.refresh(j)
    def remove(self):
        if self.index>=0:
            i=self.index; self.apps.pop(i); self.refresh(i)
    def choose_display_layout(self, index):
        if self.display_layout.currentData() != 'pi-touch-display-2':return
        for combo, name in ((self.local,'DSI-1-2'),(self.tv,'HDMI-1')):
            if combo.findData(name)<0:combo.addItem(name+' (odpojeno)',name)
            combo.setCurrentIndex(combo.findData(name))

    def done(self,result):
        self.tvh_password.clear()
        self.cec.stop(); super().done(result)
    def accept(self):
        self.commit(); self.cfg['audio']={'card':self.card.text().strip(),'control':self.control.text().strip(),'maxVolume':self.limit.value(),'pulseSink':self.sink.text().strip(),'playbackDevice':self.pcm.text().strip()}
        tvh = dict(self.cfg.get('liveTV',{}).get('tvheadend',{}))
        tvh.update(url=self.tvh_url.text().strip(), profile=self.tvh_profile.text().strip(),
                   credentialsFile=self.tvh_credentials.text().strip(), timeout=self.tvh_timeout.value(),
                   retries=self.tvh_retries.value(), mpdHost=self.tvh_mpd_host.text().strip(), mpdPort=self.tvh_mpd_port.value())
        if self.tvh_store_credentials.isChecked():
            from .tvh_config import default_credentials_path
            tvh['credentialsFile']=self.tvh_credentials.text().strip() or str(default_credentials_path())
        self.cfg.setdefault('liveTV',{}).update(enabled=self.live_tv_enabled.isChecked(), tvheadend=tvh)
        self.cfg['drm']={'widevinePath':self.widevine.text().strip()}
        self.cfg['display']={**self.cfg['display'],'local':self.local.currentData(),'external':self.tv.currentData(),'layout':self.display_layout.currentData()}
        self.cfg['display']['power']={'backlight':self.backlight.text().strip(),'idleSeconds':self.display_idle.value()*60,'powerButton':self.physical_power.isChecked()}
        self.cfg['hardware']={'device':self.encoder_device.text().strip(),'step':self.encoder_step.value(),'relativeCode':self.encoder_axis.value(),'muteCode':self.encoder_mute.value(),'invert':self.encoder_invert.isChecked()}
        self.cfg['cec']={'device':self.cec_device.currentText().strip(),'monitorPower':self.cec_monitor.isChecked(),'receiveKeys':self.cec_receive.isChecked()}
        try:
            validate(self.cfg)
            if self.cfg['display']['local'] and self.cfg['display']['local']==self.cfg['display']['external']: raise ValueError('Vyber dva různé displeje.')
        except (ValueError,KeyError,TypeError) as e: QMessageBox.warning(self,'Neplatná konfigurace',str(e)); return
        if self.tvh_store_credentials.isChecked():
            from .tvh_config import store_credentials
            try:
                store_credentials(self.tvh_username.text(),self.tvh_password.text(),tvh['credentialsFile'])
            except ValueError as error:
                QMessageBox.warning(self,'Přihlášení nebylo uloženo',str(error)); return
            self.tvh_password.clear()
        super().accept()
