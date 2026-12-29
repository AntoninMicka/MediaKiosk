"""X11 presentation guard and a compositor-independent virtual pointer."""
import logging
import re
from PySide6.QtCore import QObject, QPoint, QTimer, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygon, QRegion
from PySide6.QtWidgets import QApplication, QWidget
from .external import command


class PresentationGuard(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.active = False
        self.saved = None
        self.timer = QTimer(self)
        self.timer.setInterval(15000)
        self.timer.timeout.connect(self.enforce)

    def start(self):
        if self.active or QApplication.platformName() != 'xcb':
            return
        status = command('xset', 'q') or ''
        saver = re.search(r'timeout:\s*(\d+)\s+cycle:\s*(\d+)', status)
        dpms = re.search(r'DPMS is (Enabled|Disabled)', status)
        if not saver:
            logging.getLogger(__name__).warning('Nelze přečíst X11 spořič (xset q); blokování nelze aktivovat.')
            return
        self.saved = (saver.groups(), dpms.group(1) if dpms else None)
        self.active = True
        # Wake once, then disable global blanking without synthesizing activity.
        # Repeated s reset would also reset the independent DSI idle timer.
        command('xset', 's', 'reset')
        if self.saved[1] is not None:command('xset', 'dpms', 'force', 'on')
        self.enforce()
        self.timer.start()

    def enforce(self):
        if not self.active:
            return
        commands = [('xset', 's', '0', '0')]
        if self.saved[1] is not None:
            commands.append(('xset', '-dpms'))
        for args in commands:
            if command(*args) is None:
                logging.getLogger(__name__).warning('Blokování uspání obrazu selhalo: %s', ' '.join(args))

    def stop(self):
        self.timer.stop()
        if not self.active:
            return
        self.active = False
        saver, dpms = self.saved
        command('xset', 's', *saver)
        if dpms is not None:
            command('xset', '+dpms' if dpms == 'Enabled' else '-dpms')
        self.saved = None


class VirtualPointer(QWidget):
    """Shaped override-redirect window: no compositor or system cursor needed."""
    def __init__(self):
        super().__init__(None)
        self.setWindowTitle('MediaKiosk – virtuální kurzor')
        self.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.X11BypassWindowManagerHint |
                            Qt.WindowType.WindowDoesNotAcceptFocus | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.resize(28, 36)
        self.arrow = QPolygon([QPoint(1, 1), QPoint(1, 27), QPoint(8, 21),
                               QPoint(14, 33), QPoint(20, 30), QPoint(14, 18), QPoint(25, 18)])
        self.shape = QRegion(self.arrow)
        self.setMask(self.shape)

    def display_at(self, position, bounds):
        if QApplication.platformName() != 'xcb':
            self.hide()
            return
        # Clip at the output edge so the arrow cannot spill onto local controls.
        from PySide6.QtCore import QRect
        x, y = position
        gx, gy, width, height = bounds
        mask = self.shape.intersected(QRegion(QRect(gx-x, gy-y, width, height)))
        if mask.isEmpty():
            self.hide()
            return
        self.setMask(mask)
        self.move(x, y)
        self.show()
        self.raise_()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(QPen(QColor('#101010'), 2))
        painter.setBrush(QColor('#ffffff'))
        painter.drawPolygon(self.arrow)
        painter.end()
