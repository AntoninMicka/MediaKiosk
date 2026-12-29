"""Qt OpenGL interop helpers, independent of the optional QtOpenGLWidgets module."""
import ctypes
from PySide6.QtCore import QByteArray


def proc_address(context, name):
    """Accept Qt bindings with either str or QByteArray/bytes overloads."""
    accepted = False
    for query in (name, QByteArray(name), name.decode('ascii')):
        try:
            address = context.getProcAddress(query)
            if address is None:
                accepted = True
                continue
            if isinstance(address, ctypes.c_void_p):
                address = address.value or 0
            else:
                address = int(address)
            accepted = True
            if address:
                return address
        except (TypeError, ValueError):
            continue
    if accepted:
        return 0  # libmpv also probes optional extensions; null is valid here.
    raise RuntimeError('Qt nedokáže předat adresu OpenGL funkce '+name.decode('ascii')+'.')


def context_summary(context):
    if context is None:
        return 'Qt OpenGL kontext neexistuje'
    fmt = context.format()
    return ('OpenGL ES' if context.isOpenGLES() else 'OpenGL')+' '+str(fmt.majorVersion())+'.'+str(fmt.minorVersion())


def pi_fence_workaround(context, renderer):
    """Sync is optional before desktop GL 3.2; never mask core GL/ES APIs.

    Old libmpv leaks GL_ARB_sync fences with an external swapchain (#17217).
    Keep this workaround restricted to the affected Raspberry Pi renderers.
    """
    fmt = context.format()
    return (not context.isOpenGLES() and
            (2, 1) <= (fmt.majorVersion(), fmt.minorVersion()) < (3, 2) and
            renderer.upper().startswith(('V3D', 'VC4')))


def renderer_name(context):
    address = proc_address(context, b'glGetString')
    if not address:
        return ''
    query = ctypes.CFUNCTYPE(ctypes.c_char_p, ctypes.c_uint)(address)
    return (query(0x1F01) or b'').decode('ascii', errors='replace')


def render_proc_address(context, name, avoid_fences=False):
    if avoid_fences and name in (b'glFenceSync', b'glFenceSyncAPPLE'):
        return 0
    return proc_address(context, name)
