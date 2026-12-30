from pathlib import Path
from PySide6.QtCore import QUrl, Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLineEdit,QLabel,QDialog
from PySide6.QtWebEngineCore import QWebEnginePage,QWebEngineProfile,QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from .splash import LogoApplication
from .live_tv import LiveTvPage
from .smart_home import SmartHomeApplication
from .smart_home_embedded import SmartHomeDashboard
from .web_media import WebMediaController
from .config import valid_url
from .external import ExternalApplication

class Browser(QWidget):
    def __init__(self, spec, profile,parent=None):
        super().__init__(parent); self.spec=spec
        layout=QVBoxLayout(self); layout.setContentsMargins(0,0,0,0); layout.setSpacing(2)
        self.toolbar=QWidget(); bar=QHBoxLayout(self.toolbar); bar.setContentsMargins(0,0,0,0)
        self.view=QWebEngineView(); self.page=QWebEnginePage(profile,self.view); self.view.setPage(self.page)
        self.media=WebMediaController(self.page,self)
        self.page.settings().setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled,True)
        self.page.fullScreenRequested.connect(self.fullscreen)
        self.page.newWindowRequested.connect(self.new_window)
        self.address=QLineEdit(); self.address.setPlaceholderText('https://…'); self.address.returnPressed.connect(self.navigate)
        for name,callback in [('←',self.view.back),('→',self.view.forward),('⌂',self.home),('↻',self.view.reload)]:
            b=QPushButton(name); b.setFixedWidth(42); b.clicked.connect(callback); bar.addWidget(b)
        drm=QPushButton('DRM'); drm.setToolTip('Ověřit Widevine a kodeky'); drm.clicked.connect(self.test_drm); bar.addWidget(drm)
        bar.addWidget(self.address,1); go=QPushButton('OK'); go.clicked.connect(self.navigate); bar.addWidget(go)
        layout.addWidget(self.toolbar); layout.addWidget(self.view,1)
        self.view.urlChanged.connect(lambda u:self.address.setText(u.toString()) if not self.address.hasFocus() else None)
        self.home()
    def test_drm(self):
        from .drm import DRM_TEST_HTML
        dialog=QDialog(self); dialog.setWindowTitle('Test DRM'); dialog.resize(780,500)
        layout=QVBoxLayout(dialog); view=QWebEngineView(dialog)
        view.setPage(QWebEnginePage(self.page.profile(),view))
        layout.addWidget(view)
        close=QPushButton('Zavřít'); close.clicked.connect(dialog.accept); layout.addWidget(close)
        # Trusted inline test, without remote scripts or licence requests.
        view.setHtml(DRM_TEST_HTML,QUrl('https://mediakiosk.invalid/'))
        dialog.exec()
        dialog.deleteLater()
    def home(self): self.view.setUrl(QUrl(self.spec['url']))
    def navigate(self):
        text=self.address.text().strip()
        if '://' not in text and text!='about:blank': text='https://'+text
        if valid_url(text): self.view.setUrl(QUrl(text)); self.view.setFocus()
        else: self.address.setToolTip('Pouze HTTP(S) nebo about:blank.'); self.address.selectAll()
    def fullscreen(self,request):
        # Web fullscreen hides only browser toolbar, NEVER switches screens.
        request.accept(); self.toolbar.setVisible(not request.toggleOn())
    def new_window(self,request):
        # Preserve user control; open a requested HTTP(S) popup in same view.
        url=request.requestedUrl()
        if request.isUserInitiated() and valid_url(url.toString()): self.view.setUrl(url)
    def set_external(self, external):
        # Keep browser navigation available on TV except for page-requested fullscreen.
        self.setProperty('external',external)

class ApplicationManager:
    def __init__(self,parking,data_dir):
        self.parking=parking; self.widgets={}; self.active=None; self.specs={}
        data_dir=Path(data_dir); data_dir.mkdir(parents=True,exist_ok=True)
        self.profile=QWebEngineProfile('MediaKiosk',parking)
        self.profile.setPersistentStoragePath(str(data_dir/'storage'))
        self.profile.setCachePath(str(data_dir/'cache'))
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.AllowPersistentCookies)
    def configure(self,apps):
        self.specs={}
        for app in apps:
            if not app['enabled']:continue
            spec=dict(app)
            if spec.get('integration')=='smart-home':
                spec['allowExternalDisplay']=False
                if spec['type']=='embedded':spec.setdefault('canOverlayRemote',True)
            self.specs[spec['id']]=spec
        for id,w in list(self.widgets.items()):
            if id not in self.specs or any(w.spec.get(k)!=self.specs[id].get(k) for k in ('type','url','executable','arguments','integration','libraryPath','instanceDirectory','offline','tvheadend','audio')):
                self.drop(id)
            else: w.spec=self.specs[id]
    def get(self,id):
        if id not in self.widgets:
            spec=self.specs[id]
            self.widgets[id]=(LogoApplication(spec,self.parking) if spec['type']=='logo' else
                SmartHomeDashboard(spec,self.parking) if spec['type']=='embedded' else
                SmartHomeApplication(spec,self.parking) if spec.get('integration')=='smart-home' else
                LiveTvPage(spec,self.parking) if spec['type']=='livetv' else
                ExternalApplication(spec,self.parking) if spec['type']=='external' else Browser(spec,self.profile,self.parking))
            if isinstance(self.widgets[id], LiveTvPage) and 'tvheadend' in spec:
                self.widgets[id].connect_backend(spec['tvheadend'], spec['audio'], self.prepare_native_playback)
        self.active=id
        if isinstance(self.widgets[id], LiveTvPage): self.widgets[id].activate()
        return self.widgets[id]
    def drop(self,id):
        w=self.widgets.pop(id,None)
        if w is not None:
            if isinstance(w,(ExternalApplication,SmartHomeDashboard,LiveTvPage)):w.shutdown()
            w.hide(); w.deleteLater()
        if self.active==id:self.active=None
    def park(self,w,retain=True):
        if w is None:return
        id=w.spec['id']
        if isinstance(w,LiveTvPage):w.deactivate()
        w.hide(); w.setParent(self.parking)
        if isinstance(w,ExternalApplication):w.park()
        if not retain and not w.spec['keepAlive']: self.drop(id)
    def prepare_native_playback(self, done):
        browsers = [w for w in self.widgets.values() if isinstance(w, Browser)]
        pending = len(browsers)
        if not pending:
            done(); return
        def stopped(message):
            nonlocal pending
            pending -= 1
            if pending == 0: done()
        for browser in browsers: browser.media.run(166, stopped)

    def shutdown(self):
        for id in list(self.widgets): self.drop(id)
