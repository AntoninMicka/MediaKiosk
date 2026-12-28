"""Smart Home phase 1: a separately installed Qt process managed on X11."""
from pathlib import Path
import shutil
import os
import signal
from PySide6.QtCore import QProcess, QProcessEnvironment, QRect
from PySide6.QtWidgets import QApplication
from .config import ROOT, new_app
from .external import ExternalApplication, command, focus_window, park_window, place_window


def suggested_launcher():
    candidates = [Path.home()/'.local/share/smart-home-terminal/launch']
    executable = shutil.which('smart-home-terminal')
    if executable:
        candidates.append(Path(executable))
    candidates.append(ROOT.parent/'smart-home/build/terminal/smart-home-terminal')
    return next((str(path) for path in candidates if path.is_file()), '')


def smart_home_app(executable):
    return new_app({'name': 'Domácnost', 'icon': '⌂', 'type': 'external',
                    'integration': 'smart-home', 'url': 'about:blank',
                    'executable': str(executable), 'arguments': ['--hosted', '--screen', 'unlimited'],
                    'enabled': True, 'keepAlive': True, 'allowExternalDisplay': False})


def process_tree(pid):
    """Follow only children of the QProcess, including foreground AppSteward launchers."""
    found = set()
    pending = [int(pid)] if pid else []
    while pending:
        current = pending.pop()
        if current in found:
            continue
        found.add(current)
        try:
            children = Path(f'/proc/{current}/task/{current}/children').read_text().split()
            pending.extend(int(child) for child in children)
        except (OSError, ValueError):
            pass
    return found


def process_identity(pid):
    try:
        # The command name may contain spaces and parentheses; starttime is field 22.
        fields = Path(f'/proc/{pid}/stat').read_text().rsplit(')', 1)[1].split()
        return fields[19]
    except (OSError, IndexError):
        return None


def application_environment():
    """The selected launcher owns its instance; never inherit the kiosk's HA account."""
    env = QProcessEnvironment.systemEnvironment()
    for key in env.keys():
        if key.startswith('APP_') or key in ('HA_TOKEN', 'HA_URL', 'HA_TOKEN_FILE', 'HA_OAUTH_FILE', 'SMART_HOME_TERMINAL_ID'):
            env.remove(key)
    for key, directory in [('CONFIG', '.config'), ('DATA', '.local/share'),
                           ('STATE', '.local/state'), ('CACHE', '.cache')]:
        env.insert(f'XDG_{key}_HOME', str(Path.home()/directory))
    return env


class SmartHomeApplication(ExternalApplication):
    def __init__(self, spec, parent=None):
        self.stopping_descendants = {}
        self.owned_windows = set()
        self.last_visible = set()
        self.parked_windows = set()
        super().__init__(spec, parent)
        self.kill_timer.timeout.disconnect(self.process.kill)
        self.kill_timer.timeout.connect(self.kill_tree)
        self.help.setText('Domácnost běží jako samostatná Qt aplikace. Přihlášení spravuje Smart Home; '
                          'pokud spuštění selže, aktualizuj terminál s podporou --hosted.')

    def start(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            return
        self.stopping_descendants.clear()
        self.owned_windows.clear()
        self.last_visible.clear()
        self.parked_windows.clear()
        self.process.setProcessEnvironment(application_environment())
        super().start()

    def windows(self, visible_only=False):
        windows = set()
        for pid in sorted(process_tree(self.process.processId())):
            args = ['xdotool', 'search']
            if visible_only:args.append('--onlyvisible')
            output = command(*args, '--pid', str(pid))
            if output:
                windows.update(int(value) for value in output.splitlines() if value.isdecimal())
        return windows

    def visible_windows(self):
        return self.windows(visible_only=True)

    def discover(self):
        if self.process.state() != QProcess.ProcessState.Running:
            return
        if QApplication.platformName() != 'xcb':
            super().discover()
            return
        visible = self.visible_windows()
        fresh = visible - self.last_visible
        self.last_visible = visible
        self.owned_windows = self.windows()
        self.parked_windows.intersection_update(self.owned_windows)
        previous = self.target
        # A known unmapped window remains ours while the application tab is parked.
        if self.target not in visible | self.parked_windows:
            self.target = None
        main = [window for window in sorted(visible)
                if command('xdotool', 'getwindowname', str(window)) == 'Smart Home']
        if len(main) == 1:
            self.target = main[0]
        elif self.target is None and len(visible) == 1:
            # First login happens before the dashboard's main window is created.
            self.target = next(iter(visible))
        if not self.isVisible():
            self.park()
            return
        if self.target:
            self.status.setText('Domácnost běží' if len(visible) <= 1 else 'Domácnost · otevřený dialog')
            if self.target != previous or fresh:
                self.place_window()
        else:
            self.status.setText('Čekám na okno Smart Home nebo přihlašovacího průvodce.')

    def window_geometry(self):
        return QRect(self.mapToGlobal(self.rect().topLeft()), self.size())

    def place_window(self):
        if not self.isVisible() or QApplication.platformName() != 'xcb':
            return
        visible = self.visible_windows()
        self.parked_windows.intersection_update(self.windows())
        available = self.window_geometry()
        if available.isEmpty():
            return
        if self.target and self.target in visible | self.parked_windows:
            if not place_window(self.target, available):
                self.status.setText('Přesun okna Domácnosti selhal (X11 + xdotool/wmctrl).')
            command('xdotool', 'windowmap', str(self.target))
        # Put owned auxiliary/login windows into the same bounded content area.
        # They stay separate native windows, above their main window.
        dialogs = (visible | self.parked_windows) - {self.target}
        for window in sorted(dialogs):
            place_window(window, available)
            command('xdotool', 'windowmap', str(window))
        if dialogs:
            if len(dialogs) == 1:
                focus_window(next(iter(dialogs)))
        elif self.target:
            focus_window(self.target)
        self.parked_windows.clear()

    def park(self):
        # Never move, hide or focus windows outside the owned process tree.
        visible = self.visible_windows()
        for window in visible:
            park_window(window)
        self.parked_windows.update(visible)

    def signal_descendants(self, sig):
        for pid, identity in self.stopping_descendants.items():
            if identity is not None and process_identity(pid) == identity:
                try:
                    os.kill(pid, sig)
                except ProcessLookupError:
                    pass

    def kill_tree(self):
        self.signal_descendants(signal.SIGKILL)
        self.process.kill()

    def stop(self):
        if self.process.state() != QProcess.ProcessState.NotRunning:
            pid = self.process.processId()
            self.stopping_descendants.update({child: process_identity(child)
                                             for child in process_tree(pid) - {pid}})
            # A wrapper may exit before its child; terminate the recorded children too.
            self.signal_descendants(signal.SIGTERM)
        super().stop()
        if self.kill_timer.isActive():
            self.kill_timer.setInterval(12000)

    def shutdown(self):
        self.stop()
        self.window_timer.stop()
        if not self.process.waitForFinished(1200):
            self.kill_tree()
            self.process.waitForFinished(1000)

    def finished(self, code, status):
        self.signal_descendants(signal.SIGKILL)
        self.stopping_descendants.clear()
        self.owned_windows.clear()
        self.last_visible.clear()
        self.parked_windows.clear()
        super().finished(code, status)
