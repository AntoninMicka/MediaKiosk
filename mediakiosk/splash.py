"""One scalable, code-drawn design for application startup and idle TV."""
from PySide6.QtCore import Qt, QPointF, QRectF, QSize
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPen, QPolygonF, QPixmap
from PySide6.QtWidgets import QWidget, QSplashScreen


def paint_splash(painter, rect, message, logo_only=False):
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    gradient=QLinearGradient(rect.topLeft(),rect.bottomRight())
    gradient.setColorAt(0,QColor('#101923')); gradient.setColorAt(1,QColor('#202f40'))
    painter.fillRect(rect,gradient)
    scale=min(rect.width()/800,rect.height()/450)
    painter.translate(rect.center()); painter.scale(scale,scale)
    if logo_only:painter.translate(0,70)
    painter.setPen(QPen(QColor('#80c8d8'),3)); painter.setBrush(QColor('#203d4c'))
    painter.drawEllipse(QPointF(0,-70),40,40)
    painter.setPen(Qt.PenStyle.NoPen); painter.setBrush(QColor('#b9e8ef'))
    painter.drawPolygon(QPolygonF([QPointF(-9,-87),QPointF(-9,-53),QPointF(17,-70)]))
    if logo_only:return
    painter.setPen(QColor('#eef5fa')); font=QFont('Sans Serif',34); font.setWeight(QFont.Weight.DemiBold); painter.setFont(font)
    painter.drawText(QRectF(-350,-12,700,62),Qt.AlignmentFlag.AlignCenter,'MediaKiosk')
    painter.setPen(QColor('#b3c5d3')); painter.setFont(QFont('Sans Serif',13))
    painter.drawText(QRectF(-350,60,700,50),Qt.AlignmentFlag.AlignCenter,message)


class SplashSurface(QWidget):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle('MediaKiosk – TV připravena')
        if parent is None:
            self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowDoesNotAcceptFocus)
            self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
    def paintEvent(self,event):
        painter=QPainter(self)
        paint_splash(painter,QRectF(self.rect()),getattr(self,'message','Připraveno k přehrávání'))
        painter.end()


def startup_splash(screen,windowed=False):
    size=screen.size() if not windowed else screen.size().boundedTo(QSize(640,360))
    pixmap=QPixmap(size); pixmap.fill(QColor('#101923'))
    painter=QPainter(pixmap)
    paint_splash(painter,QRectF(pixmap.rect()),'Spouštím…'); painter.end()
    splash=QSplashScreen(screen,pixmap)
    splash.show()
    return splash


class LogoApplication(SplashSurface):
    """Quiet logo surface, usable locally and on the TV without a caption."""
    def __init__(self,spec,parent=None):
        super().__init__(parent)
        self.spec=spec
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    def set_external(self,external):
        self.setProperty('external',external)
    def paintEvent(self,event):
        painter=QPainter(self)
        paint_splash(painter,QRectF(self.rect()),'',logo_only=True)
        painter.end()
