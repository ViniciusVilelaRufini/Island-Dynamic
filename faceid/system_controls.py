"""The Windows calls behind the island's menu: lock, media keys, volume, full-screen check."""
from __future__ import annotations

import ctypes
from ctypes import POINTER, byref, c_float, c_int, c_long, c_ulong, c_void_p, c_wchar_p
from pathlib import Path
from uuid import UUID

PREVIOUS, NEXT, PLAY_PAUSE = 0xB1, 0xB0, 0xB3  # virtual keys of a media keyboard


def lock_pc() -> bool:
    return bool(ctypes.windll.user32.LockWorkStation())


def press_media_key(key: int) -> None:
    for flags in (1, 1 | 2):  # extended key down, then up
        ctypes.windll.user32.keybd_event(key, 0, flags, 0)


def window_in_front() -> int:
    return ctypes.windll.user32.GetForegroundWindow() or 0


def bring_back(window: int) -> None:
    ctypes.windll.user32.SetForegroundWindow(c_void_p(window))


def full_screen_app_running() -> bool:
    state = c_int()
    ok = ctypes.windll.shell32.SHQueryUserNotificationState(byref(state)) == 0
    return ok and state.value in (2, 3, 4)  # busy (full screen), Direct3D full screen, presentation


def _guid(text: str):
    return (ctypes.c_ubyte * 16)(*UUID(text).bytes_le)


def _call(obj: c_void_p, index: int, types: tuple, *args) -> None:
    """Call a COM method by its position in the interface; raises OSError on failure."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *types)(table[index])(obj, *args)


def _release(obj: c_void_p) -> None:
    if obj:
        table = ctypes.cast(obj, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_ulong, c_void_p)(table[2])(obj)


def name_sound(name: str = "Ilha", icon: Path = Path(__file__).with_name("ilha.ico")) -> bool:
    """What Windows shows beside this program's own volume, instead of Python's name and icon. Each output device has its own."""
    ctypes.windll.ole32.CoInitialize(None)
    enumerator, device, manager, session = c_void_p(), c_void_p(), c_void_p(), c_void_p()
    create = ctypes.windll.ole32.CoCreateInstance
    create.restype = ctypes.HRESULT
    try:
        create(_guid("bcde0395-e52f-467c-8e3d-c4579291692e"), None, 23,
               _guid("a95664d2-9614-4f35-a746-de8db63617e6"), byref(enumerator))
        _call(enumerator, 4, (c_int, c_int, c_void_p), 0, 1, byref(device))
        _call(device, 3, (c_void_p, c_ulong, c_void_p, c_void_p),
              _guid("bfa971f1-4d5e-40bb-935e-967039bfbee4"), 23, None, byref(manager))
        _call(manager, 3, (c_void_p, c_ulong, c_void_p), None, 0, byref(session))
        _call(session, 5, (c_wchar_p, c_void_p), name, None)
        _call(session, 7, (c_wchar_p, c_void_p), str(icon), None)
        return True
    except OSError:
        return False  # no sound device
    finally:
        for thing in (session, manager, device, enumerator):
            _release(thing)


class Volume:
    """Master volume of the current output device. Raises OSError when there is none."""

    def __init__(self):
        ctypes.windll.ole32.CoInitialize(None)
        enumerator, device, self._volume = c_void_p(), c_void_p(), c_void_p()
        create = ctypes.windll.ole32.CoCreateInstance
        create.restype = ctypes.HRESULT
        create(_guid("bcde0395-e52f-467c-8e3d-c4579291692e"), None, 23,
               _guid("a95664d2-9614-4f35-a746-de8db63617e6"), byref(enumerator))
        try:
            _call(enumerator, 4, (c_int, c_int, c_void_p), 0, 1, byref(device))
            _call(device, 3, (c_void_p, c_ulong, c_void_p, c_void_p),
                  _guid("5cdf2c82-841e-4546-9722-0cf74078229a"), 23, None, byref(self._volume))
        finally:
            _release(device)
            _release(enumerator)

    def close(self) -> None:
        _release(self._volume)
        self._volume = c_void_p()

    @property
    def level(self) -> float:
        value = c_float()
        _call(self._volume, 9, (c_void_p,), byref(value))
        return value.value

    @level.setter
    def level(self, value: float) -> None:
        _call(self._volume, 7, (c_float, c_void_p), min(1.0, max(0.0, value)), None)

    @property
    def muted(self) -> bool:
        value = c_long()
        _call(self._volume, 15, (c_void_p,), byref(value))
        return bool(value.value)

    @muted.setter
    def muted(self, value: bool) -> None:
        _call(self._volume, 14, (c_long, c_void_p), int(value), None)
