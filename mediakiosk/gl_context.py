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
