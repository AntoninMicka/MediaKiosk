"""External processes stay top-level; never reparent a foreign Wayland window."""
import subprocess
from PySide6.QtCore import QProcess, QTimer, QPoint
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel, QPushButton, QApplication


def command(*args):
    try:
        return subprocess.run(args,check=True,capture_output=True,text=True,timeout=0.4).stdout.strip()
    except (OSError,subprocess.SubprocessError):
        return None


def focused_window():
    # Bare xinit has no EWMH window manager and thus no _NET_ACTIVE_WINDOW.
    return command('xdotool','getactivewindow') or command('xdotool','getwindowfocus')


def focus_window(window):
    if QApplication.platformName() != 'xcb' or not window:return False
    managed = command('xdotool','getactivewindow') is not None
    action = 'windowactivate' if managed else 'windowfocus'
    if command('xdotool',action,'--sync',str(window)) is None:return False
    return focused_window() == str(int(window))


def place_window(window, geometry):
    if command('xdotool','getactivewindow') is not None:
        command('wmctrl','-ir',hex(window),'-b','remove,fullscreen')
        return command('wmctrl','-ir',hex(window),'-e',f'0,{geometry.x()},{geometry.y()},{geometry.width()},{geometry.height()}') is not None
    moved=command('xdotool','windowmove',str(window),str(geometry.x()),str(geometry.y()))
    sized=command('xdotool','windowsize',str(window),str(geometry.width()),str(geometry.height()))
    return moved is not None and sized is not None


def park_window(window):
    if command('xdotool','getactivewindow') is None:
        return command('xdotool','windowunmap',str(window)) is not None
    return command('xdotool','windowminimize',str(window)) is not None


class ExternalApplication(QWidget):
    def __init__(self,spec,parent=None):
        super().__init__(parent); self.spec=spec; self.target=None; self.want_restart=False
        self.process=QProcess(self)
        self.process.setStandardOutputFile('/dev/null'); self.process.setStandardErrorFile('/dev/null')
        root=QVBoxLayout(self); self.status=QLabel(); self.status.setWordWrap(True); root.addWidget(self.status)
        from PySide6.QtWidgets import QHBoxLayout
        controls=QHBoxLayout(); root.addLayout(controls)
        for label,fn in [('Spustit',self.start),('Ukončit',self.stop),('Restartovat',self.restart)]:
            b=QPushButton(label); b.clicked.connect(fn); controls.addWidget(b)
        self.help=QLabel('Externí okno spravuje správce oken. DRM ověř přímo v prohlížeči; dostupnost není garantována.')
        self.help.setWordWrap(True); root.addWidget(self.help)
        root.addStretch()
        self.process.errorOccurred.connect(self.failed)
        self.process.started.connect(lambda:self.status.setText('Spuštěno; čekám na okno aplikace.'))
        self.process.finished.connect(self.finished)
        self.kill_timer=QTimer(self); self.kill_timer.setSingleShot(True); self.kill_timer.timeout.connect(self.process.kill)
        self.window_timer=QTimer(self); self.window_timer.setInterval(500); self.window_timer.timeout.connect(self.discover)
        self.start()
    def failed(self,error):
        self.status.setText(self.process.errorString())
        if error==QProcess.ProcessError.FailedToStart:
            self.window_timer.stop(); self.kill_timer.stop(); self.target=None
    def start(self):
        if self.process.state()!=QProcess.ProcessState.NotRunning:return
        self.target=None; self.process.start(self.spec['executable'],self.spec['arguments']); self.window_timer.start()
    def discover(self):
        if self.process.state()!=QProcess.ProcessState.Running:return
        if QApplication.platformName()!='xcb':
            self.status.setText('Wayland: umísti okno pravidly compositoru. Automatické cílení vstupu není dostupné.'); self.window_timer.stop(); return
        output=command('xdotool','search','--onlyvisible','--pid',str(self.process.processId()))
        ids=output.splitlines() if output else []
        if len(ids)==1:
            self.target=int(ids[0]); self.status.setText('Běží · okno nalezeno'); self.window_timer.stop()
            if self.isVisible():self.set_external(bool(self.property('external')))
        elif len(ids)>1:self.status.setText('Více oken: cílení je pozastaveno. Zavři vedlejší okna.')
        else:self.status.setText('Čekám na vlastní okno procesu. U prohlížeče použij samostatný profil.')
    def visible_windows(self):
        output=command('xdotool','search','--onlyvisible','--pid',str(self.process.processId()))
        return {int(value) for value in output.splitlines() if value.isdecimal()} if output else set()
    def park(self):
        if self.target:park_window(self.target)
    def resizeEvent(self,event):
        super().resizeEvent(event)
        QTimer.singleShot(0,self.place_window)
    def moveEvent(self,event):
        super().moveEvent(event)
        QTimer.singleShot(0,self.place_window)
    def set_external(self,external):
        self.setProperty('external',external)
        QTimer.singleShot(0,self.place_window)
    def place_window(self):
        if not self.target or not self.isVisible():return
        external=bool(self.property('external'))
        owner=self.window(); screen=owner.screen()
        if screen:
            g=screen.availableGeometry()
            if not external:
                g=self.rect(); g.setTop(min(150,max(0,g.height()-50)))
                g.moveTopLeft(self.mapToGlobal(g.topLeft()))
            if not place_window(self.target,g):self.status.setText('Přesun X11 okna selhal.')
        command('xdotool','windowmap',str(self.target))
        focus_window(self.target)
    def stop(self):
        self.want_restart=False
        if self.process.state()!=QProcess.ProcessState.NotRunning:
            self.process.terminate(); self.kill_timer.start(2500)
    def restart(self):
        self.stop()
        if self.process.state()==QProcess.ProcessState.NotRunning:self.start()
        else:self.want_restart=True
    def finished(self,code,status):
        self.target=None; self.window_timer.stop(); self.kill_timer.stop(); self.status.setText(f'Ukončeno ({code}, {status.name})')
        if self.want_restart:self.want_restart=False; self.start()
    def shutdown(self):
        self.stop(); self.window_timer.stop()
        if not self.process.waitForFinished(1000):self.process.kill(); self.process.waitForFinished(1000)
