"""Independent DSI backlight sleep; never removes an XRandR output."""
import ctypes as C
from ctypes.util import find_library
import logging
import os
from pathlib import Path
import sys
import time
from PySide6.QtCore import QObject, QProcess, QTimer
from PySide6.QtWidgets import QApplication

LOG = logging.getLogger(__name__)
from .display_power_config import validate_settings
from .external import command

class IdleInfo(C.Structure):
    _fields_ = [('window', C.c_ulong), ('state', C.c_int), ('kind', C.c_int),
                ('since', C.c_ulong), ('idle', C.c_ulong), ('event_mask', C.c_ulong)]


class X11Idle:
    """One private X connection, one allocation, both released on shutdown."""
    def __init__(self):
        self.display = self.info = None
        self.x = C.CDLL(find_library('X11') or 'libX11.so.6')
        self.s = C.CDLL(find_library('Xss') or 'libXss.so.1')
        for lib, name, result, args in [
            (self.x,'XOpenDisplay',C.c_void_p,[C.c_char_p]),
            (self.x,'XDefaultRootWindow',C.c_ulong,[C.c_void_p]),
            (self.x,'XCloseDisplay',C.c_int,[C.c_void_p]),
            (self.x,'XFree',C.c_int,[C.c_void_p]),
            (self.s,'XScreenSaverQueryExtension',C.c_int,[C.c_void_p,C.POINTER(C.c_int),C.POINTER(C.c_int)]),
            (self.s,'XScreenSaverAllocInfo',C.POINTER(IdleInfo),[]),
            (self.s,'XScreenSaverQueryInfo',C.c_int,[C.c_void_p,C.c_ulong,C.POINTER(IdleInfo)]),
        ]:
            fn=getattr(lib,name);fn.restype=result;fn.argtypes=args
        self.display=self.x.XOpenDisplay(None)
        if not self.display:raise OSError('X11 připojení není dostupné.')
        event=C.c_int();error=C.c_int()
        if not self.s.XScreenSaverQueryExtension(self.display,C.byref(event),C.byref(error)):
            self.close();raise OSError('XScreenSaver není dostupný.')
        self.info=self.s.XScreenSaverAllocInfo()
        if not self.info:
            self.close();raise OSError('XScreenSaver alokace selhala.')
        self.root=self.x.XDefaultRootWindow(self.display)

    def milliseconds(self):
        if not self.s.XScreenSaverQueryInfo(self.display,self.root,self.info):
            raise OSError('XScreenSaver dotaz selhal.')
        return int(self.info.contents.idle)

    def wake(self):
        # A grabbed physical PWR key never reaches Xorg. Wake global DPMS once
        # just as real user input would; sleeping DSI itself never uses DPMS.
        command('xset','s','reset')
        command('xset','dpms','force','on')

    def close(self):
        if self.info:self.x.XFree(self.info);self.info=None
        if self.display:self.x.XCloseDisplay(self.display);self.display=None


class DisplayPower(QObject):
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.path=self.original=self.idle=None
        self.asleep=False;self.previous_idle=None;self.awake_until=0
        self.buffer=b'';self.stopped=True
        self.timer=QTimer(self);self.timer.setInterval(1000);self.timer.timeout.connect(self.tick)
        self.button=QProcess(self)
        self.button.readyReadStandardOutput.connect(self.button_output)
        self.button.finished.connect(self.button_finished)
        self.button.errorOccurred.connect(self.button_error)
        self.configure(config)

    def configure(self, config, control_output=None):
        self.stop();validate_settings(config)
        self.error=''
        if control_output is None:
            control_output=getattr(self.parent(),'cfg',{}).get('display',{}).get('local','')
        config=dict(config)
        if not config.get('backlight') and control_output.startswith('DSI'):
            candidates=sorted(Path('/sys/class/backlight').glob('*/bl_power'))
            if len(candidates)==1:config['backlight']=str(candidates[0])
            else:self.error='Podsvit Touch displeje nelze jednoznačně určit. Nastav jej v Nastavení → Displeje.'
        self.config=dict(config);self.stopped=False
        if not config.get('backlight'):
            if not self.error:self.error='Není nastaven podsvit Touch displeje. Použij system-setup --display-power.'
            return
        if QApplication.platformName() != 'xcb':
            self.error='Řízení podsvitu je dostupné pouze v Xorg.'
            LOG.warning(self.error);return
        try:
            self.path=Path(config['backlight'])
            self.original=int(self.path.read_text().strip())
            if not os.access(self.path,os.W_OK):raise OSError('Chybí oprávnění zápisu podsvitu; spusť system-setup --display-power.')
            self.asleep=self.original != 0
        except (OSError,ValueError) as error:
            self.error=str(error)
            LOG.warning('Podsvit není dostupný: %s',error);self.path=None;return
        try:self.idle=X11Idle();self.previous_idle=self.idle.milliseconds()
        except OSError as error:LOG.warning('Automatické uspávání není dostupné: %s',error)
        self.awake_until=time.monotonic()+config.get('idleSeconds',300)
        self.timer.start()
        if config.get('powerButton'):
            # Inhibitor is held only by a live helper. EOF on the parent pipe
            # releases the grab and lock even after a GUI crash.
            self.button.start('systemd-inhibit',[
                '--no-ask-password','--what=handle-power-key','--mode=block','--who=MediaKiosk',
                '--why=Krátký stisk ovládá podsvit DSI',
                sys.executable,'-u',str(Path(__file__).with_name('power_button.py'))])

    def set_sleep(self, asleep):
        if self.path is None:return False
        try:self.path.write_text('4\n' if asleep else '0\n')
        except OSError as error:
            self.error=str(error)
            LOG.warning('Podsvit: změna stavu selhala: %s',error);return False
        self.asleep=asleep
        if not asleep and self.idle:
            self.idle.wake()
            try:self.previous_idle=self.idle.milliseconds()
            except OSError:pass
        LOG.info('Malý displej: %s','uspán' if asleep else 'probuzen')
        return True

    def toggle(self):
        if self.idle:
            try:self.previous_idle=self.idle.milliseconds()
            except OSError:pass
        if self.set_sleep(not self.asleep) and not self.asleep:
            self.awake_until=time.monotonic()+self.config.get('idleSeconds',300)

    def tick(self):
        if self.idle is None:return
        try:idle=self.idle.milliseconds()
        except OSError:return
        activity=self.previous_idle is not None and idle+50 < self.previous_idle
        self.previous_idle=idle
        if activity:
            self.awake_until=0
            if self.asleep:self.set_sleep(False)
        seconds=self.config.get('idleSeconds',300)
        if not self.asleep and seconds and idle >= seconds*1000 and time.monotonic() >= self.awake_until:
            self.set_sleep(True)

    def button_output(self):
        self.buffer+=bytes(self.button.readAllStandardOutput())
        while b'\n' in self.buffer:
            line,self.buffer=self.buffer.split(b'\n',1)
            if line==b'TOGGLE':self.toggle()
            elif line==b'READY':LOG.info('Fyzické PWR: připraveno; krátký stisk přepíná podsvit DSI.')
        self.buffer=self.buffer[-1024:]

    def button_finished(self,code,status):
        if not self.stopped:
            detail=bytes(self.button.readAllStandardError()).decode(errors='replace')[-1000:].strip()
            LOG.warning('Fyzické PWR není aktivní (kód %s): %s',code,detail)

    def button_error(self,error):
        if error==QProcess.ProcessError.FailedToStart:
            LOG.warning('Fyzické PWR: nelze spustit systemd-inhibit: %s',self.button.errorString())

    def stop(self):
        self.stopped=True;self.timer.stop()
        if self.button.state()!=QProcess.ProcessState.NotRunning:
            self.button.closeWriteChannel()
            if not self.button.waitForFinished(1500):
                self.button.terminate()
                if not self.button.waitForFinished(500):self.button.kill();self.button.waitForFinished(500)
        self.buffer=b''
        if self.idle:self.idle.close();self.idle=None
        if self.path is not None and self.original is not None:
            try:self.path.write_text(str(self.original)+'\n')
            except OSError:LOG.warning('Podsvit: nelze obnovit původní stav.')
        self.path=self.original=None;self.previous_idle=None
