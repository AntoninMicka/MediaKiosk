"""Explicit system power requests, without shell or interactive password prompts."""
from PySide6.QtCore import QObject,QProcess,QTimer,Signal
from PySide6.QtWidgets import QDialog,QVBoxLayout,QPushButton,QLabel,QMessageBox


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
    def __init__(self,parent=None):
        super().__init__(parent); self.setWindowTitle('Napájení'); self.resize(520,360)
        layout=QVBoxLayout(self); layout.setContentsMargins(20,20,20,20); layout.setSpacing(16)
        self.status=QLabel('Vyber akci pro tento počítač.'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.controller=PowerController(self); self.controller.result.connect(self.result)
        self.buttons=[]
        for text,action in [('Restartovat zařízení','reboot'),('Vypnout zařízení','poweroff')]:
            button=QPushButton(text); button.setMinimumHeight(84); button.setStyleSheet('font-size:22px;'); button.clicked.connect(lambda checked=False,action=action:self.choose(action))
            layout.addWidget(button); self.buttons.append(button)
        cancel=QPushButton('Zpět'); cancel.setMinimumHeight(72); cancel.setStyleSheet('font-size:22px;'); cancel.clicked.connect(self.reject); layout.addWidget(cancel)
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
            button.setMinimumSize(180,72); button.setStyleSheet('font-size:22px;')
        if confirm.exec()!=QMessageBox.StandardButton.Yes:return
        for button in self.buttons:button.setEnabled(False)
        self.status.setText('Odesílám požadavek…'); self.controller.run(action)
    def result(self,success,message):
        self.status.setText(message if success else message+'\nPro relaci bez oprávnění nastav pravidlo přes deploy/setup-power.py.')
        for button in self.buttons:button.setEnabled(True)
