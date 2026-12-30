import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
try:
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage,QPainter
    from mediakiosk.splash import paint_splash,startup_splash
    QT=True
except ImportError:QT=False


@unittest.skipUnless(QT,'Qt unavailable')
class SplashTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def test_shared_design_renders_at_touchscreen_and_fullhd_sizes(self):
        for width,height in ((640,360),(1024,600),(1920,1080)):
            image=QImage(width,height,QImage.Format.Format_RGB32)
            painter=QPainter(image)
            paint_splash(painter,QRectF(0,0,width,height),'Připraveno k přehrávání')
            painter.end()
            self.assertNotEqual(image.pixelColor(0,0),image.pixelColor(width-1,height-1))

    def test_logo_renders_without_any_text_and_uses_native_app_surface(self):
        from mediakiosk.browser import ApplicationManager
        from mediakiosk.splash import LogoApplication
        from PySide6.QtWidgets import QWidget
        painter=Mock()
        paint_splash(painter,QRectF(0,0,1024,600),'',logo_only=True)
        painter.drawText.assert_not_called()
        painter.drawEllipse.assert_called_once()
        parking=QWidget()
        manager=ApplicationManager.__new__(ApplicationManager)
        manager.parking=parking;manager.widgets={};manager.specs={'logo':{'id':'logo','type':'logo'}}
        logo=manager.get('logo')
        self.assertIsInstance(logo,LogoApplication)
        logo.set_external(True)
        self.assertTrue(logo.property('external'))
        self.assertIs(manager.get('logo'),logo)
        manager.shutdown();parking.close()

    def test_idle_hidden_when_playing_on_tv_or_without_second_display(self):
        from mediakiosk.window import MainWindow
        for external,screen in ((True,object()),(False,None)):
            idle=Mock()
            window=SimpleNamespace(external=external,shutting=False,idle_tv=idle,
                                   isVisible=lambda:True,external_screen=lambda:screen)
            MainWindow.update_idle_tv(window)
            idle.hide.assert_called_once()
            idle.showFullScreen.assert_not_called()

    def test_startup_splash_can_close_without_artificial_delay(self):
        splash=startup_splash(self.app.primaryScreen(),windowed=True)
        self.assertTrue(splash.isVisible())
        splash.close()
        self.assertFalse(splash.isVisible())
