"""The real icon of an installed program or of a file, as Windows draws it."""
from __future__ import annotations

import ctypes
from ctypes import byref, c_int, c_void_p, c_wchar_p, wintypes
from functools import lru_cache

from PySide6.QtGui import QImage

from .system_controls import _call, _guid, _release


class _Size(ctypes.Structure):
    _fields_ = [("cx", c_int), ("cy", c_int)]


class _Bitmap(ctypes.Structure):
    _fields_ = [("bmType", c_int), ("bmWidth", c_int), ("bmHeight", c_int), ("bmWidthBytes", c_int),
                ("bmPlanes", wintypes.WORD), ("bmBitsPixel", wintypes.WORD), ("bmBits", c_void_p)]


class _Header(ctypes.Structure):  # BITMAPINFOHEADER
    _fields_ = [("size", wintypes.DWORD), ("width", c_int), ("height", c_int), ("planes", wintypes.WORD),
                ("bits", wintypes.WORD), ("compression", wintypes.DWORD), ("image", wintypes.DWORD),
                ("x", c_int), ("y", c_int), ("used", wintypes.DWORD), ("important", wintypes.DWORD)]


def _pixels(bitmap) -> QImage | None:
    """Asks Windows for the rows from top to bottom: Qt's own conversion gives these icons upside down."""
    gdi, user = ctypes.windll.gdi32, ctypes.windll.user32
    info = _Bitmap()
    gdi.GetObjectW.argtypes = [wintypes.HANDLE, c_int, c_void_p]
    if not gdi.GetObjectW(bitmap, ctypes.sizeof(info), byref(info)):
        return None
    w, h = info.bmWidth, abs(info.bmHeight)
    header = _Header(ctypes.sizeof(_Header), w, -h, 1, 32)
    data = ctypes.create_string_buffer(w * h * 4)
    user.GetDC.restype, user.ReleaseDC.argtypes = wintypes.HDC, [wintypes.HWND, wintypes.HDC]
    gdi.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, c_void_p, c_void_p, wintypes.UINT]
    screen = user.GetDC(None)
    try:
        if gdi.GetDIBits(screen, bitmap, 0, h, data, byref(header), 0) != h:
            return None
    finally:
        user.ReleaseDC(None, screen)
    return QImage(data.raw, w, h, w * 4, QImage.Format_ARGB32_Premultiplied).copy()


def _shell_image(name: str, size: int) -> QImage | None:
    ctypes.windll.ole32.CoInitialize(None)
    factory, bitmap = c_void_p(), wintypes.HBITMAP()
    try:
        create = ctypes.windll.shell32.SHCreateItemFromParsingName
        create.argtypes, create.restype = [c_wchar_p, c_void_p, c_void_p, c_void_p], ctypes.HRESULT
        create(name, None, byref(_guid("bcc18b79-ba16-442f-80c4-8a59c30c463b")), byref(factory))  # IShellItemImageFactory
        _call(factory, 3, (_Size, c_int, c_void_p), _Size(size, size), 0x4 | 0x1, byref(bitmap))  # icon only, larger is fine
        return _pixels(bitmap)
    except OSError:
        return None
    finally:
        if bitmap:
            ctypes.windll.gdi32.DeleteObject(bitmap)
        _release(factory)


@lru_cache(maxsize=32)
def of_app(app_id: str, size: int = 96) -> QImage | None:
    return _shell_image("shell:AppsFolder\\" + app_id, size) if app_id else None


def of_file(path: str, size: int = 96) -> QImage | None:
    return _shell_image(path, size)
