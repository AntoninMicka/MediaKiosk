"""Small typed libmpv client/render binding. No external player window or CLI.

Only documented client/render APIs are used. Player messages/URLs are never logged.
"""
import ctypes as C
from ctypes.util import find_library
import locale
import logging


def ensure_numeric_locale():
    """libmpv requires C numeric parsing; Qt can select the user's numeric locale."""
    previous = locale.setlocale(locale.LC_NUMERIC)
    if previous != 'C':
        locale.setlocale(locale.LC_NUMERIC, 'C')
        logging.getLogger(__name__).info('libmpv: LC_NUMERIC změněno z %s na C.', previous)
    return previous


class RenderParam(C.Structure):
    _fields_ = [('type', C.c_int), ('data', C.c_void_p)]


class Property(C.Structure):
    _fields_ = [('name', C.c_char_p), ('format', C.c_int), ('data', C.c_void_p)]


class Event(C.Structure):
    _fields_ = [('id', C.c_int), ('error', C.c_int), ('reply_userdata', C.c_uint64), ('data', C.c_void_p)]


GetProc = C.CFUNCTYPE(C.c_void_p, C.c_void_p, C.c_char_p)


class GLInit(C.Structure):
    _fields_ = [('get_proc_address', GetProc), ('context', C.c_void_p)]


class FrameInfo(C.Structure):
    _fields_ = [('flags', C.c_uint64), ('target_time', C.c_int64)]


class GLFbo(C.Structure):
    _fields_ = [('fbo', C.c_int), ('w', C.c_int), ('h', C.c_int), ('format', C.c_int)]


def pointer(value):
    return C.cast(C.pointer(value), C.c_void_p)


class MpvCore:
    def __init__(self, audio_device='auto', video=True, timeout=8, gl_finish=False):
        path = find_library('mpv')
        if not path: raise RuntimeError('TV: chybí libmpv2; spusť instalátor s --with-tv.')
        self.lib = C.CDLL(path)
        definitions = {
            'mpv_error_string': (C.c_char_p, [C.c_int]),
            'mpv_create': (C.c_void_p, []),
            'mpv_set_option_string': (C.c_int, [C.c_void_p, C.c_char_p, C.c_char_p]),
            'mpv_initialize': (C.c_int, [C.c_void_p]),
            'mpv_command_async': (C.c_int, [C.c_void_p, C.c_uint64, C.POINTER(C.c_char_p)]),
            'mpv_observe_property': (C.c_int, [C.c_void_p, C.c_uint64, C.c_char_p, C.c_int]),
            'mpv_wait_event': (C.POINTER(Event), [C.c_void_p, C.c_double]),
            'mpv_terminate_destroy': (None, [C.c_void_p]),
            'mpv_render_context_create': (C.c_int, [C.POINTER(C.c_void_p), C.c_void_p, C.POINTER(RenderParam)]),
            'mpv_render_context_get_info': (C.c_int, [C.c_void_p, RenderParam]),
            'mpv_render_context_update': (C.c_uint64, [C.c_void_p]),
            'mpv_render_context_render': (C.c_int, [C.c_void_p, C.POINTER(RenderParam)]),
            'mpv_render_context_free': (None, [C.c_void_p]),
        }
        for name, (restype, argtypes) in definitions.items():
            fn = getattr(self.lib, name); fn.restype = restype; fn.argtypes = argtypes
        ensure_numeric_locale()
        self.handle = self.lib.mpv_create()
        self.render_context = C.c_void_p()
        self.serial = 0
        self.properties = {}
        if not self.handle:
            raise RuntimeError('TV: mpv_create vrátil NULL při LC_NUMERIC='+locale.setlocale(locale.LC_NUMERIC)+'.')
        try:
            for name, value in {'config': 'no', 'terminal': 'no', 'msg-level': 'all=no',
                                'vo': 'libmpv' if video else 'null', 'audio-device': audio_device,
                                'idle': 'yes', 'keep-open': 'no', 'osc': 'no',
                                'input-default-bindings': 'no', 'input-vo-keyboard': 'no',
                                'volume': '100', 'volume-max': '100', 'audio-display': 'no',
                                'network-timeout': str(timeout), 'video-timing-offset': '0.005', 'demuxer': 'lavf',
                                'demuxer-lavf-format': 'mpegts', 'hwdec': 'auto-copy',
                                'opengl-glfinish': 'yes' if gl_finish else 'no',
                                'cache': 'yes', 'demuxer-max-bytes': '8MiB',
                                'demuxer-max-back-bytes': '0', 'ytdl': 'no'}.items():
                self.check(self.lib.mpv_set_option_string(self.handle, name.encode(), value.encode()), 'nastavení '+name)
            self.check(self.lib.mpv_initialize(self.handle), 'inicializace jádra')
            for name in ('path', 'time-pos', 'video-params/w', 'video-params/h', 'video-codec', 'audio-codec', 'mpv-version', 'vid'):
                fmt = 5 if name in ('time-pos', 'video-params/w', 'video-params/h') else 1
                self.check(self.lib.mpv_observe_property(self.handle, 0, name.encode(), fmt), 'sledování '+name)
        except Exception:
            self.close(); raise

    def check(self, code, operation='příkaz'):
        if code < 0:
            # libmpv enum descriptions are fixed strings, never player log text/URLs.
            message = self.lib.mpv_error_string(code)
            message = message.decode(errors='replace') if message else 'neznámá chyba'
            raise RuntimeError('libmpv: '+operation+': '+message+' ('+str(code)+').')

    def command(self, *args):
        self.serial += 1
        array = (C.c_char_p * (len(args)+1))(*(str(arg).encode() for arg in args), None)
        self.check(self.lib.mpv_command_async(self.handle, self.serial, array))
        return self.serial

    def number(self, name):
        return self.properties.get(name)

    def text(self, name):
        return self.properties.get(name)

    def events(self):
        result = []
        for _ in range(128):
            event = self.lib.mpv_wait_event(self.handle, 0).contents
            if event.id == 0: break
            if event.id == 22 and event.data:
                prop = C.cast(event.data, C.POINTER(Property)).contents
                value = None
                if prop.data and prop.format == 5:
                    value = C.cast(prop.data, C.POINTER(C.c_double)).contents.value
                elif prop.data and prop.format == 1:
                    raw = C.cast(prop.data, C.POINTER(C.c_char_p)).contents.value
                    value = raw.decode(errors='replace') if raw else None
                self.properties[prop.name.decode()] = value
            else:
                result.append((event.id, event.error, event.reply_userdata))
        return result

    def create_gl(self, get_proc):
        self.gl_lookup_failed = []
        def resolve(context, name):
            try:
                return get_proc(name)
            except Exception:
                # Never let a Python exception cross the C callback boundary.
                self.gl_lookup_failed.append(name.decode('ascii', errors='replace'))
                return 0
        self.get_proc = GetProc(resolve)
        init = GLInit(self.get_proc, None)
        api = C.create_string_buffer(b'opengl')
        params = (RenderParam * 3)(RenderParam(1, C.cast(api, C.c_void_p)), RenderParam(2, pointer(init)), RenderParam(0, None))
        code = self.lib.mpv_render_context_create(C.byref(self.render_context), self.handle, params)
        if self.gl_lookup_failed:
            self.free_gl()
            raise RuntimeError('libmpv: Qt nedokázalo předat adresu OpenGL funkce '+self.gl_lookup_failed[0]+'.')
        self.check(code, 'vytvoření OpenGL render kontextu')

    def render(self, fbo, width, height):
        target = GLFbo(fbo, width, height, 0)
        flip = C.c_int(1)
        params = (RenderParam * 3)(RenderParam(3, pointer(target)), RenderParam(4, pointer(flip)), RenderParam(0, None))
        self.lib.mpv_render_context_update(self.render_context)
        info = FrameInfo()
        self.lib.mpv_render_context_get_info(self.render_context, RenderParam(11, pointer(info)))
        self.check(self.lib.mpv_render_context_render(self.render_context, params))
        return bool(info.flags & 1 and not info.flags & 6)

    def free_gl(self):
        if self.render_context.value:
            self.lib.mpv_render_context_free(self.render_context)
            self.render_context = C.c_void_p()

    def close(self):
        self.free_gl()
        if self.handle:
            self.lib.mpv_terminate_destroy(self.handle)
            self.handle = None
