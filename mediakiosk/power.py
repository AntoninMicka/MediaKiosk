"""Explicit system power requests, without shell or interactive password prompts."""
from PySide6.QtCore import QObject,QProcess,QTimer,Signal
from PySide6.QtWidgets import QDialog,QVBoxLayout,QPushButton,QLabel,QMessageBox


def power_command(action):
    if action not in ('poweroff','reboot'):raise ValueError('Neznámá akce napájení.')
    method={'poweroff':'PowerOff','reboot':'Reboot'}[action]
    return ['busctl','--system','--allow-interactive-authorization=no','call','org.freedesktop.login1','/org/freedesktop/login1','org.freedesktop.login1',method,'b','false']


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
            self.timer.stop(); self.result.emit(False,'Nelze spustit busctl (balíček systemd).')


class PowerDialog(QDialog):
    def __init__(self,parent=None):
        super().__init__(parent); self.setWindowTitle('Napájení'); self.resize(400,340)
        layout=QVBoxLayout(self)
        self.status=QLabel('Vyber akci pro tento počítač.'); self.status.setWordWrap(True); layout.addWidget(self.status)
        self.controller=PowerController(self); self.controller.result.connect(self.result)
        self.buttons=[]
        for text,action in [('Ukončit MediaKiosk','quit'),('Restartovat zařízení','reboot'),('Vypnout zařízení','poweroff')]:
            button=QPushButton(text); button.setMinimumHeight(48); button.clicked.connect(lambda checked=False,action=action:self.choose(action))
            layout.addWidget(button); self.buttons.append(button)
        cancel=QPushButton('Zpět'); cancel.setMinimumHeight(48); cancel.clicked.connect(self.reject); layout.addWidget(cancel)
    def reject(self):
        if self.controller.proc.state()==QProcess.ProcessState.NotRunning:super().reject()
    def choose(self,action):
        if action=='quit':
            # On moOde the existing xinit client may return to Chromium.
            self.accept(); self.parent().close(); return
        title='Vypnout zařízení?' if action=='poweroff' else 'Restartovat zařízení?'
        if QMessageBox.question(self,title,'Ukončí se přehrávání i ostatní služby na tomto počítači.',QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:return
        for button in self.buttons:button.setEnabled(False)
        self.status.setText('Odesílám požadavek…'); self.controller.run(action)
    def result(self,success,message):
        self.status.setText(message if success else message+'\nPro relaci bez oprávnění nastav pravidlo přes deploy/setup-power.py.')
        for button in self.buttons:button.setEnabled(True)
