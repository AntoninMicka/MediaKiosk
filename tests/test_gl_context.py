import ctypes as C
from types import SimpleNamespace
import unittest
from PySide6.QtCore import QByteArray
from mediakiosk.gl_context import proc_address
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
