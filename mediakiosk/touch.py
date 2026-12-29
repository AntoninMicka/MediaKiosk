"""Keep a single direct X11 touchscreen on the control output after hotplug.

Only direct-touch devices are candidates: never touch mice, touchpads or uinput.
Commands are asynchronous and bounded; no root or persistent X configuration.
"""
import logging
import re
from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTimer

TOUCH_DISPLAY_2 = '11-0041 ili_v3'
TOUCH_DISPLAY_2_OUTPUT = 'DSI-1-2'


def touch_display_2_present(output):
    # Match the entire device name, not a similarly named pointer or keyboard.
    return any(re.search(r'(?:^|↳)\s*'+re.escape(TOUCH_DISPLAY_2)+
                         r'\s+id=\d+\s+\[slave\s+pointer', line)
               for line in output.splitlines())


def direct_touch_ids(output):
    devices = []
    current = None
    for line in output.splitlines():
        match = re.search(r'\bid=(\d+)\s+\[slave\s+pointer', line)
        if re.search(r'\bid=\d+', line):
            current = match.group(1) if match else None
        if current and re.search(r'Touch mode:\s*direct\b', line):
            devices.append(current)
    return list(dict.fromkeys(devices))


class TouchMapper(QObject):
    def __init__(self, target, parent=None):
        super().__init__(parent)
        self.target = target
        self.applied = None
        self.job = None
        self.last_message = None
        self.stopped = False
        self.proc = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('LC_ALL', 'C')
        self.proc.setProcessEnvironment(env)
        self.proc.finished.connect(self.finished)
        self.proc.errorOccurred.connect(self.error)
        self.timeout = QTimer(self)
        self.timeout.setSingleShot(True)
        self.timeout.setInterval(1500)
        self.timeout.timeout.connect(self.proc.kill)
        self.poller = QTimer(self)
        self.poller.setInterval(3000)
        self.poller.timeout.connect(self.refresh)
        self.poller.start()
        QTimer.singleShot(0, self.refresh)

    def report(self, message):
        if message != self.last_message:
            logging.getLogger(__name__).warning(message)
            self.last_message = message

    def start(self, job, arguments):
        self.job = job
        self.proc.start('xinput', arguments)
        self.timeout.start()

    def refresh(self):
        if self.stopped or self.job is not None:
            return
        topology = self.target()
        if topology:
            self.start(('list', topology), ['--list', '--long'])

    def invalidate(self, *args):
        self.applied = None
        QTimer.singleShot(200, self.refresh)

    def finished(self, code, status):
        self.timeout.stop()
        job, self.job = self.job, None
        output = bytes(self.proc.readAllStandardOutput()).decode(errors='replace')
        error = bytes(self.proc.readAllStandardError()).decode(errors='replace').strip()
        if self.stopped or job is None:
            return
        if code != 0 or status != QProcess.ExitStatus.NormalExit:
            self.report('Dotyk: xinput selhal: '+(error or 'vypršel čas příkazu'))
            return
        action, topology = job
        if topology != self.target():
            QTimer.singleShot(0, self.refresh)
            return
        if action == 'list':
            if topology[0] == TOUCH_DISPLAY_2_OUTPUT and touch_display_2_present(output):
                key = (topology, TOUCH_DISPLAY_2)
                if self.applied != key:
                    self.pending_key = key
                    self.start(('calibrate', topology), ['set-prop', TOUCH_DISPLAY_2,
                               'libinput Calibration Matrix', '1', '0', '0', '0', '1', '0', '0', '0', '1'])
                return
            devices = direct_touch_ids(output)
            if len(devices) != 1:
                self.applied = None
                self.report('Dotyk: očekáváno právě jedno přímé dotykové zařízení, nalezeno '+str(len(devices))+'. Mapování nebylo změněno.')
                return
            key = (topology, devices[0])
            if self.applied != key:
                self.start(('map', topology), ['--map-to-output', devices[0], topology[0]])
                self.pending_key = key
        elif action == 'calibrate':
            logging.getLogger(__name__).info('Dotyk %s: libinput kalibrace resetována', TOUCH_DISPLAY_2)
            self.start(('map', topology), ['--map-to-output', TOUCH_DISPLAY_2, topology[0]])
        else:
            self.applied = self.pending_key
            self.last_message = None
            logging.getLogger(__name__).info('Dotyk %s mapován na %s', self.applied[1], topology[0])

    def error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.timeout.stop()
            self.job = None
            self.report('Dotyk: chybí xinput; nainstaluj jej instalačním skriptem.')

    def stop(self):
        self.stopped = True
        self.poller.stop()
        self.timeout.stop()
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            self.proc.kill()
            self.proc.waitForFinished(1000)
