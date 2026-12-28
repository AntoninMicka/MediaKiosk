"""Load Smart Home's reusable QWidget using the host's Qt runtime and GUI thread."""
import ctypes
import json
from pathlib import Path
from PySide6.QtCore import qVersion, Qt
from PySide6.QtWidgets import QWidget, QVBoxLayout, QLabel
from PySide6.QtWebEngineWidgets import QWebEngineView
from shiboken6 import getCppPointer, wrapInstance, isValid, invalidate
from .config import ROOT, new_app

# Never unload native widget code while Qt still owns objects from that library.
_libraries = {}


def suggested_library():
    descriptor = Path.home()/'.local/share/smart-home-terminal/dashboard.json'
    if descriptor.is_file():
        return str(descriptor)
    candidate = ROOT.parent/'smart-home/build/terminal/libsmart-home-dashboard.so'
    return str(candidate) if candidate.is_file() else ''


def default_instance():
    managed = Path.home()/'.local/share/appsteward/smart-home'
    return str(managed if managed.is_dir() else Path.home()/'.local/share/smart-home-terminal/embedded')


def embedded_app(library, instance=None):
    return new_app({'name': 'Domácnost', 'icon': '⌂', 'type': 'embedded', 'integration': 'smart-home',
                    'url': 'about:blank', 'libraryPath': str(library),
                    'instanceDirectory': instance if instance is not None else ('' if str(library).endswith('.json') else default_instance()),
                    'offline': False, 'enabled': True, 'keepAlive': True, 'allowExternalDisplay': False,
                    'canOverlayRemote': True})


def resolve_options(spec):
    path = Path(spec['libraryPath'])
    descriptor = {}
    if path.suffix == '.json':
        if path.stat().st_size > 65536:
            raise ValueError('Popis instalace Smart Home je příliš velký.')
        descriptor = json.loads(path.read_text())
        if not isinstance(descriptor, dict) or descriptor.get('schema') != 1:
            raise ValueError('Neplatný popis instalace Smart Home.')
        library = descriptor.get('library', '')
        if not isinstance(library,str):raise ValueError('Neplatná cesta Qt knihovny v popisu instalace.')
        path = Path(library)
    instance = spec.get('instanceDirectory') or descriptor.get('instanceDirectory', '')
    if not path.is_absolute() or not isinstance(instance, str) or not Path(instance).is_absolute():
        raise ValueError('Vyber Qt knihovnu a absolutní adresář instance Smart Home.')
    return path.resolve(strict=True), {'instanceDirectory': instance, 'screen': 'unlimited',
                                       'offline': spec.get('offline', False)}


def load_library(path):
    key = str(path)
    if key in _libraries:
        return _libraries[key]
    if _libraries:
        raise ValueError('Pro načtení jiné verze knihovny Smart Home restartuj MediaKiosk.')
    library = ctypes.CDLL(key)
    for name in ('abi', 'qt_version', 'error'):
        function = getattr(library, 'smart_home_dashboard_' + name)
        function.argtypes = []
        function.restype = ctypes.c_char_p
    if library.smart_home_dashboard_abi() != b'1':
        raise ValueError('Nepodporované rozhraní knihovny Smart Home.')
    version = library.smart_home_dashboard_qt_version().decode()
    if version != qVersion():
        raise ValueError(f'Knihovna používá Qt {version}, kiosk Qt {qVersion()}. Sestav je proti stejnému Qt.')
    library.smart_home_dashboard_create.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    library.smart_home_dashboard_create.restype = ctypes.c_void_p
    library.smart_home_dashboard_view.argtypes = [ctypes.c_void_p]
    library.smart_home_dashboard_view.restype = ctypes.c_void_p
    library.smart_home_dashboard_threaded.argtypes = [ctypes.c_void_p]
    library.smart_home_dashboard_threaded.restype = ctypes.c_bool
    _libraries[key] = library
    return library


class SmartHomeDashboard(QWidget):
    def __init__(self, spec, parent=None):
        super().__init__(parent)
        self.spec = spec
        self.native = None
        self.library = None
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(0, 0, 0, 0)
        self.status = QLabel('Načítám Domácnost…')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.view = self.status
        self.layout.addWidget(self.status)
        try:
            path, options = resolve_options(spec)
            self.library = load_library(path)
            pointer = self.library.smart_home_dashboard_create(getCppPointer(self)[0], json.dumps(options).encode())
            if not pointer:
                raise ValueError(self.library.smart_home_dashboard_error().decode())
            self.native = wrapInstance(pointer, QWidget)
            self.layout.addWidget(self.native, 1)
            view = self.library.smart_home_dashboard_view(pointer)
            if not view:
                raise ValueError('Knihovna neposkytuje webový pohled dashboardu.')
            self.view = wrapInstance(view, QWebEngineView)
            native,view=self.native,self.view
            self.native.destroyed.connect(lambda: self._native_destroyed(native,view))
            self.status.hide()
        except (OSError, ValueError, AttributeError) as error:
            self.shutdown()
            self.status.setText(f'Domácnost nelze načíst: {error}')
            self.status.show()

    def _native_destroyed(self, native, view):
        # Foreign C++ objects do not have Shiboken-generated destructors.
        if isValid(view):invalidate(view)
        if isValid(native):invalidate(native)
        if self.native is native:
            self.native = None
            self.view = self.status

    def set_external(self, external):
        self.setProperty('external', external)

    def shutdown(self):
        if self.native is not None and isValid(self.native):
            self.native.deleteLater()  # native destructor stops and joins its worker
        self.native = None
        self.view = self.status
