"""Explicit system power requests, without shell or interactive password prompts."""
from PySide6.QtCore import QObject,QProcess,QTimer,Signal
import time
from .cec import CecController
from PySide6.QtWidgets import QDialog,QVBoxLayout,QPushButton,QLabel,QMessageBox,QGridLayout


def power_command(action):
    if action not in ('poweroff','reboot'):raise ValueError('Neznámá akce napájení.')
    return ['sudo','-n','/usr/bin/systemctl','--no-ask-password',action]


class PowerController(QObject):
    result=Signal(bool,str)
    def __init__(self,parent=None):
        super().__init__(parent); self.proc=QProcess(self); self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.timer=QTimer(self); self.timer.setSingleShot(True); self.timer.setInterval(10000); self.timer.timeout.connect(self.proc.kill)
    def run(self,action):
        if self.proc.state()!=QProcess.ProcessState.NotRunning:return
        command=power_command(action); self.proc.start(command[0],command[1:]); self.timer.start()
    def finished(self,code,status):
        self.timer.stop()
        message=bytes(self.proc.readAllStandardError()).decode(errors='replace').strip()
        ok=code==0 and status==QProcess.ExitStatus.NormalExit
        self.result.emit(ok,'Systém přijal požadavek.' if ok else message or 'Systém požadavek odmítl nebo neodpověděl.')
    def error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            self.timer.stop(); self.result.emit(False,'Nelze spustit sudo. Oprávnění nastav instalační volbou --power-controls.')


class PowerDialog(QDialog):
    def __init__(self,parent=None,owner=None):
        super().__init__(parent); self.owner=owner or parent
        self.setStyleSheet("QDialog{background:#181b20;color:#e5e9ef;} QLabel{color:#e5e9ef;font-size:24px;} QPushButton{font-size:24px;min-height:60px;}")
        self.setWindowTitle('Napájení'); self.resize(720,460)
        layout=QVBoxLayout(self); layout.setContentsMargins(20,20,20,20); layout.setSpacing(16)
        self.status=QLabel('Napájení zařízení a displejů.'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.controller=PowerController(self); self.controller.result.connect(self.result)
        self.buttons=[]
        self.finished_menu=False
        self.cec=CecController(self.owner,receive_keys=getattr(self.owner,'cfg',{}).get('cec',{}).get('receiveKeys',False))
        self.cec.result.connect(self.tv_status)
        self.cec.completed.connect(self.tv_result)
        self.cec.busy.connect(self.tv_busy)
        grid=QGridLayout(); layout.addLayout(grid)
        self.tv_buttons=[]
        for column,(text,action) in enumerate([('Zapnout TV','on'),('Vypnout TV','off')]):
            button=QPushButton(text); button.clicked.connect(lambda checked=False,action=action:self.tv_power(action))
            button.setEnabled(bool(getattr(self.owner,'cfg',{}).get('cec',{}).get('device')))
            grid.addWidget(button,0,column); self.tv_buttons.append(button)
        for column,(text,asleep) in enumerate([('Zapnout Touch displej',False),('Vypnout Touch displej',True)]):
            button=QPushButton(text); button.clicked.connect(lambda checked=False,asleep=asleep:self.touch_power(asleep))
            button.setEnabled(getattr(self.owner,'display_power',None) is not None)
            grid.addWidget(button,1,column)
        for text,action in [('Restartovat zařízení','reboot'),('Vypnout zařízení','poweroff')]:
            button=QPushButton(text); button.setMinimumHeight(72); button.clicked.connect(lambda checked=False,action=action:self.choose(action))
            grid.addWidget(button,2,len(self.buttons)); self.buttons.append(button)
        cancel=QPushButton('Zpět'); cancel.setMinimumHeight(72); cancel.setStyleSheet('font-size:24px;'); cancel.clicked.connect(self.reject); layout.addWidget(cancel)
    def tv_busy(self,busy):
        for button in self.tv_buttons:button.setEnabled(not busy and bool(getattr(self.owner,'cfg',{}).get('cec',{}).get('device')))
    def tv_power(self,action):
        self.status.setText('Odesílám požadavek TV…')
        self.cec.run(self.owner.cfg.get('cec',{}).get('device',''),action)
        if self.cec.running:self.accept()
    def tv_status(self,text):
        if self.cec.running or not text.startswith('cec-ctl:'):
            self.status.setText(text.splitlines()[0] if text else 'TV neodpověděla.')
    def tv_result(self,action,output,success):
        if action=='off':self.status.setText('Požadavek na vypnutí TV odeslán.' if success else 'Vypnutí TV selhalo.')
    def touch_power(self,asleep):
        power=self.owner.display_power
        if power.set_sleep(asleep):
            if not asleep:power.awake_until=time.monotonic()+power.config.get('idleSeconds',300)
            self.accept()
        else:self.status.setText('Touch displej nelze ovládat: '+getattr(power,'error','')+'\nOprávnění připraví system-setup --display-power; poté obnov grafickou relaci.')
    def done(self,result):
        if self.finished_menu:return
        self.finished_menu=True
        self.cec.result.disconnect(self.tv_status)
        self.cec.completed.disconnect(self.tv_result)
        self.cec.busy.disconnect(self.tv_busy)
        if self.cec.running:
            # Keep the wake verification alive after the modal menu closes.
            if hasattr(self.owner,'statusBar'):
                status=self.owner.statusBar()
                self.cec.result.connect(lambda text:status.showMessage(text.splitlines()[0] if text else '',15000))
            controller=self.cec
            self.cec.completed.connect(lambda *_:controller.deleteLater())
        else:
            self.cec.stop(); self.cec.deleteLater()
        super().done(result)
    def reject(self):
        if self.controller.proc.state()==QProcess.ProcessState.NotRunning:super().reject()
    def choose(self,action):
        power_command(action)  # Reject any action outside restart/poweroff.
        title='Vypnout zařízení?' if action=='poweroff' else 'Restartovat zařízení?'
        confirm=QMessageBox(self); confirm.setWindowTitle(title)
        confirm.setText('Ukončí se přehrávání i ostatní služby na tomto počítači.')
        confirm.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)
        confirm.setDefaultButton(QMessageBox.StandardButton.No)
        confirm.button(QMessageBox.StandardButton.Yes).setText('Vypnout' if action=='poweroff' else 'Restartovat')
        confirm.button(QMessageBox.StandardButton.No).setText('Zpět')
        for button in confirm.buttons():
            button.setMinimumSize(180,72); button.setStyleSheet('font-size:24px;')
        if confirm.exec()!=QMessageBox.StandardButton.Yes:return
        for button in self.buttons:button.setEnabled(False)
        self.status.setText('Odesílám požadavek…'); self.controller.run(action)
    def result(self,success,message):
        self.status.setText(message if success else message+'\nPro relaci bez oprávnění nastav pravidlo přes deploy/setup-power.py.')
        for button in self.buttons:button.setEnabled(True)
