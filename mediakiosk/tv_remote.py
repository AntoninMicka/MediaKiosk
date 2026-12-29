"""A dedicated native TV remote, available even while TV is asleep."""
import re
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QGridLayout,QPushButton,
                              QLabel,QComboBox,QPlainTextEdit,QScrollArea,QWidget)
from .cec import CecController


def physical_address(output):
    match=re.search(r'Physical Address\s*:\s*([0-9a-f](?:\.[0-9a-f]){3})',output,re.I)
    return match.group(1).lower() if match else None


class TvRemoteDialog(QDialog):
    def __init__(self,config,parent=None):
        super().__init__(parent)
        self.setWindowTitle('Dálkový ovladač TV'); self.resize(820,560)
        self.cec=CecController(self,receive_keys=config.get('receiveKeys',False)); self.pending_source=False
        outer=QVBoxLayout(self)
        scroll=QScrollArea(); scroll.setWidgetResizable(True); outer.addWidget(scroll)
        page=QWidget(); scroll.setWidget(page); root=QVBoxLayout(page)
        row=QHBoxLayout(); root.addLayout(row)
        row.addWidget(QLabel('HDMI-CEC adaptér TV'))
        self.device=QComboBox(); self.device.setEditable(True)
        self.device.addItem('Vyber adaptér', '')
        for path in self.cec.adapters():self.device.addItem(path,path)
        self.device.setCurrentText(config.get('device','') or 'Vyber adaptér')
        row.addWidget(self.device,1)
        self.buttons=[]
        power=QHBoxLayout(); root.addLayout(power)
        self.add_button(power,'Probudit TV','on')
        self.add_button(power,'Uspat TV','off')
        self.add_button(power,'Zjistit stav','power')
        self.add_button(power,'HDMI kiosku','own-source')
        inputs=QHBoxLayout(); root.addLayout(inputs)
        self.input=QComboBox(); self.input.setEditable(True)
        for i in range(1,5):self.input.addItem(f'HDMI {i}',f'{i}.0.0.0')
        inputs.addWidget(self.input,1)
        self.add_button(inputs,'Přepnout HDMI','input')
        self.add_button(inputs,'Nabídka vstupů TV','key','inputs')
        note=QLabel('HDMI 1–4 používá obvyklé CEC adresy. Vlastní adresu lze napsat jako 2.1.0.0. Přímé přepnutí závisí na TV a připojeném zdroji; alternativou je nabídka vstupů a šipky.'); note.setWordWrap(True); root.addWidget(note)
        grid=QGridLayout(); root.addLayout(grid)
        for title,key,r,c in [('Menu','menu',0,0),('↑','up',0,1),('Zpět','back',0,2),
                              ('←','left',1,0),('OK','ok',1,1),('→','right',1,2),
                              ('TV −','volume-down',2,0),('↓','down',2,1),('TV +','volume-up',2,2),('TV Mute','mute',3,1)]:
            button=QPushButton(title); button.setMinimumHeight(40)
            button.clicked.connect(lambda checked=False,key=key:self.send('key',key))
            grid.addWidget(button,r,c); self.buttons.append(button)
        self.status=QLabel('Vyber adaptér patřící TV. Příkazy se posílají pouze po stisku tlačítka.'); self.status.setWordWrap(True); root.addWidget(self.status)
        self.output=QPlainTextEdit(); self.output.setReadOnly(True); root.addWidget(self.output,1)
        footer=QHBoxLayout(); root.addLayout(footer)
        self.add_button(footer,'Diagnostika adaptéru','inspect')
        close=QPushButton('Zavřít'); close.setMinimumHeight(40); close.clicked.connect(self.accept); outer.addWidget(close)
        self.cec.result.connect(self.output.setPlainText)
        self.cec.completed.connect(self.completed)
        self.cec.busy.connect(self.set_busy)

    def add_button(self,layout,title,action,value=None):
        button=QPushButton(title); button.setMinimumHeight(40)
        button.clicked.connect(lambda checked=False:self.send(action,value))
        layout.addWidget(button); self.buttons.append(button)

    def set_busy(self,busy):
        for button in self.buttons:button.setEnabled(not busy)
        self.device.setEnabled(not busy); self.input.setEnabled(not busy)

    def send(self,action,value=None):
        if self.cec.running:return
        if action=='own-source':
            self.pending_source=True; action='inspect'
        elif action=='input':
            value=self.input.currentData() if self.input.currentText()==self.input.itemText(self.input.currentIndex()) else self.input.currentText().strip()
        self.status.setText('Probouzím TV a ověřuji stav…' if action=='on' else 'Odesílám CEC příkaz…')
        self.cec.run(self.device.currentText().strip(),action,value)
        if not self.cec.running:
            self.pending_source=False; self.status.setText('Příkaz nebyl odeslán; viz výpis.')

    def completed(self,action,output,success):
        if self.pending_source and action=='inspect':
            self.pending_source=False
            address=physical_address(output) if success else None
            if address and address not in ('f.f.f.f','0.0.0.0'):
                QTimer.singleShot(0,lambda:self.send('source',address))
            else:self.status.setText('HDMI kiosku nelze určit. Ověř adaptér, kabel a jeho fyzickou adresu ve výpisu.')
        elif action=='on':self.status.setText(output.splitlines()[0])
        elif action=='power':
            from .cec import power_state
            self.status.setText({'on':'TV hlásí zapnuto.','standby':'TV hlásí standby.','unknown':'Stav TV nebyl potvrzen.'}[power_state(output) if success else 'unknown'])
        else:self.status.setText('Příkaz odeslán; provedení ověř na TV.' if success else 'CEC příkaz selhal nebo jej TV odmítla; viz výpis.')

    def done(self,result):
        self.cec.stop(); super().done(result)
