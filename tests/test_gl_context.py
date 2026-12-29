import ctypes as C
from types import SimpleNamespace
import unittest
from PySide6.QtCore import QByteArray
from mediakiosk.gl_context import proc_address, pi_fence_workaround, render_proc_address
from mediakiosk.mpv_core import MpvCore,GLInit


class GlContextTests(unittest.TestCase):
    def test_bytes_only_binding_used_by_older_qt(self):
        class Context:
            def getProcAddress(self,name):
                if not isinstance(name,bytes):raise TypeError('bytes required')
                return 123456
        self.assertEqual(proc_address(Context(),b'glGetString'),123456)

    def test_qbytearray_and_string_overloads_and_pointer_values(self):
        for kind in (QByteArray,str):
            with self.subTest(kind=kind):
                class Context:
                    def getProcAddress(self,name):
                        if not isinstance(name,kind):raise TypeError('wrong overload')
                        return C.c_void_p(123456)
                self.assertEqual(proc_address(Context(),b'glGetString'),123456)

    def test_missing_optional_gl_extension_returns_null(self):
        class Context:
            def getProcAddress(self,name):return None
        self.assertEqual(proc_address(Context(),b'glOptionalExtension'),0)

    def test_incompatible_binding_raises_in_python_without_exposing_exception_text(self):
        class Context:
            def getProcAddress(self,name):raise TypeError('private exception text')
        with self.assertRaises(RuntimeError) as raised:proc_address(Context(),b'glGetString')
        self.assertIn('glGetString',str(raised.exception))
        self.assertNotIn('private exception text',str(raised.exception))

    def test_lookup_exception_never_escapes_ctypes_callback(self):
        result=[]
        def create(result_context,handle,params):
            init=C.cast(params[1].data,C.POINTER(GLInit)).contents
            result.append(init.get_proc_address(None,b'glGetString'))
            return -3
        core=MpvCore.__new__(MpvCore)
        core.lib=SimpleNamespace(mpv_render_context_create=create)
        core.handle=None;core.render_context=C.c_void_p()
        def failed(name):raise TypeError('private exception text')
        with self.assertRaises(RuntimeError) as raised:core.create_gl(failed)
        self.assertEqual(result,[None])
        self.assertIn('glGetString',str(raised.exception))
        self.assertNotIn('private exception text',str(raised.exception))

    def test_mpv_error_identifies_phase_without_command_arguments(self):
        core=MpvCore.__new__(MpvCore)
        core.lib=SimpleNamespace(mpv_error_string=lambda code:b'unsupported format')
        with self.assertRaisesRegex(RuntimeError,'OpenGL.*unsupported format.*-3'):
            core.check(-3,'vytvoření OpenGL render kontextu')


class PiFenceTests(unittest.TestCase):
    def context(self, version=(3, 1), es=False):
        fmt=SimpleNamespace(majorVersion=lambda: version[0], minorVersion=lambda: version[1])
        return SimpleNamespace(format=lambda:fmt, isOpenGLES=lambda:es,
                               getProcAddress=lambda name:123)

    def test_only_optional_sync_on_pi_desktop_gl(self):
        self.assertTrue(pi_fence_workaround(self.context(), 'V3D 7.1.10'))
        self.assertTrue(pi_fence_workaround(self.context(), 'VC4 V3D 2.1'))
        for version, es, renderer in [((3,2),False,'V3D'), ((3,1),True,'V3D'),
                                      ((2,0),False,'VC4'), ((3,1),False,'llvmpipe')]:
            self.assertFalse(pi_fence_workaround(self.context(version,es), renderer))

    def test_hide_only_fence_creation_from_mpv(self):
        context=self.context()
        self.assertEqual(render_proc_address(context,b'glFenceSync',True),0)
        self.assertEqual(render_proc_address(context,b'glFenceSync',False),123)
        self.assertEqual(render_proc_address(context,b'glFinish',True),123)
        self.assertEqual(render_proc_address(context,b'glDeleteSync',True),123)
