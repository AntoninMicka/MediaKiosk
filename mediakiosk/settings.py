import json
from copy import deepcopy
from PySide6.QtWidgets import (QDialog,QDialogButtonBox,QVBoxLayout,QHBoxLayout,QFormLayout,
    QWidget,QTabWidget,QListWidget,QListWidgetItem,QPushButton,QLineEdit,QCheckBox,QComboBox,
    QSpinBox,QLabel,QMessageBox,QInputDialog,QApplication)
from PySide6.QtCore import Qt
from .config import catalog,new_app,validate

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
        for title,fn in [('Z katalogu',self.add_catalog),('Vlastní URL',self.add_custom),('Externí aplikace',self.add_external),('↑ Nahoru',lambda:self.move(-1)),('↓ Dolů',lambda:self.move(1)),('Odstranit',self.remove)]:
            b=QPushButton(title); b.clicked.connect(fn); left.addWidget(b)
        right=QWidget(); form=QFormLayout(right); layout.addWidget(right,2)
        self.name=QLineEdit(); self.url=QLineEdit(); self.icon=QLineEdit()
        self.executable=QLineEdit(); self.arguments=QLineEdit(); self.arguments.setPlaceholderText('["--argument", "hodnota"]')
        self.enabled=QCheckBox('Zobrazovat v liště'); self.keep=QCheckBox('Ponechat relaci po přepnutí'); self.external=QCheckBox('Povolit přenos na TV')
        for label,field in [('Název',self.name),('URL',self.url),('Executable',self.executable),('Argumenty (JSON)',self.arguments),('Ikona (text/emoji)',self.icon),('',self.enabled),('',self.keep),('',self.external)]: form.addRow(label,field)
        self.fields=right
        self.name.textChanged.connect(self.update_item)
        audio=QWidget(); tabs.addTab(audio,'Zvuk'); f=QFormLayout(audio)
        self.card=QLineEdit(cfg['audio']['card']); self.card.setPlaceholderText('Výchozí karta ALSA')
        self.control=QLineEdit(cfg['audio']['control']); self.limit=QSpinBox(); self.limit.setRange(1,100); self.limit.setSuffix(' %'); self.limit.setValue(cfg['audio']['maxVolume'])
        f.addRow('ALSA karta (číslo nebo ID)',self.card); f.addRow('Playback mixer',self.control); f.addRow('Limit příkazů z kiosku',self.limit)
        info=QLabel('Kartu a prvek zjistíš pomocí aplay -l a amixer -c N scontrols. Limit neblokuje změny provedené jiným programem.'); info.setWordWrap(True); f.addRow(info)
        display=QWidget(); tabs.addTab(display,'Displeje'); f=QFormLayout(display)
        self.local=QComboBox(); self.tv=QComboBox()
        for cb,k in [(self.local,'local'),(self.tv,'external')]:
            cb.addItem('Automatický výběr', '')
            for s in QApplication.screens(): cb.addItem(f'{s.name()} ({s.size().width()}×{s.size().height()})',s.name())
            v=cfg['display'].get(k,'')
            if cb.findData(v)<0: cb.addItem(v+' (odpojeno)',v)
            cb.setCurrentIndex(cb.findData(v))
        f.addRow('Ovládací displej',self.local); f.addRow('Externí displej',self.tv)
        info=QLabel('Volba externího výstupu nikdy sama nepřesune obsah. Na Waylandu umístění oken rozhoduje compositor.'); info.setWordWrap(True); f.addRow(info)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Save|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject); root.addWidget(buttons)
        self.refresh(0)
    @property
    def apps(self): return self.cfg['applications']
    def commit(self):
        if 0<=self.index<len(self.apps):
            self.apps[self.index].update(name=self.name.text().strip(),url=self.url.text().strip(),icon=self.icon.text(),enabled=self.enabled.isChecked(),keepAlive=self.keep.isChecked(),allowExternalDisplay=self.external.isChecked())
            if self.apps[self.index]['type']=='external':
                try:args=json.loads(self.arguments.text())
                except ValueError:args=None
                self.apps[self.index].update(executable=self.executable.text().strip(),arguments=args)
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
        external=a['type']=='external'
        self.executable.setEnabled(external); self.arguments.setEnabled(external); self.url.setEnabled(not external)
        self.executable.setText(a.get('executable','')); self.arguments.setText(json.dumps(a.get('arguments',[]),ensure_ascii=False))
        self.name.setText(a['name']); self.url.setText(a['url']); self.icon.setText(a.get('icon','◎'))
        self.enabled.setChecked(a['enabled']); self.keep.setChecked(a['keepAlive']); self.external.setChecked(a['allowExternalDisplay']); self.loading=False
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
    def accept(self):
        self.commit(); self.cfg['audio']={'card':self.card.text().strip(),'control':self.control.text().strip(),'maxVolume':self.limit.value()}
        self.cfg['display']={'local':self.local.currentData(),'external':self.tv.currentData()}
        try:
            validate(self.cfg)
            if self.cfg['display']['local'] and self.cfg['display']['local']==self.cfg['display']['external']: raise ValueError('Vyber dva různé displeje.')
        except (ValueError,KeyError,TypeError) as e: QMessageBox.warning(self,'Neplatná konfigurace',str(e)); return
        super().accept()
