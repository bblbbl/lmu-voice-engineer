"""The Qt application, needed by the main window and by messages before it."""

import ctypes
import sys

from PySide6.QtWidgets import QApplication

from .icons import app_icon

NAME = "LMU Voice Engineer"


def get_application() -> QApplication:
    """Create it at the first call."""
    existing = QApplication.instance()
    if existing is not None:
        return existing
    if sys.platform == "win32":
        # Otherwise the taskbar shows the icon of Python.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("voice-engineer")
    elif sys.platform == "darwin":
        _set_mac_name(NAME)
    qt = QApplication(sys.argv[:1])
    qt.setApplicationName(NAME)
    qt.setWindowIcon(app_icon())  # For every window, and for the Dock on macOS.
    qt.setStyle("Fusion")  # Looks the same on every system.
    qt.setQuitOnLastWindowClosed(False)  # The assistant has to be stopped first.
    return qt


def _set_mac_name(name: str) -> None:
    """Replace "Python" in the menu bar. Only for development: call it before Qt."""
    cf = ctypes.CDLL(
        "/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation"
    )
    pointer = ctypes.c_void_p
    cf.CFBundleGetMainBundle.restype = pointer
    cf.CFBundleGetInfoDictionary.argtypes = [pointer]
    cf.CFBundleGetInfoDictionary.restype = pointer
    cf.CFStringCreateWithCString.argtypes = [pointer, ctypes.c_char_p, ctypes.c_uint32]
    cf.CFStringCreateWithCString.restype = pointer
    cf.CFDictionarySetValue.argtypes = [pointer, pointer, pointer]
    cf.CFDictionarySetValue.restype = None

    utf8 = 0x08000100
    info = cf.CFBundleGetInfoDictionary(cf.CFBundleGetMainBundle())
    if info:
        cf.CFDictionarySetValue(
            info,
            cf.CFStringCreateWithCString(None, b"CFBundleName", utf8),
            cf.CFStringCreateWithCString(None, name.encode(), utf8),
        )
