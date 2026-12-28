"""Makes Ilha.exe: a copy of the island's own pythonw.exe with the island's name and icon, which is what Windows shows
in the volume bar and in the Task Manager. The installer runs it: python -m faceid.programa"""
from __future__ import annotations

import ctypes
import os
import shutil
import struct
import subprocess
import sys
from ctypes import c_int, c_ulong, c_void_p, c_wchar_p, wintypes
from pathlib import Path

ICON, GROUP, VERSION = 3, 14, 16
_FIRST = 500  # number of our first picture, away from the ones already there


def _kernel():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.LoadLibraryExW.argtypes, k.LoadLibraryExW.restype = [c_wchar_p, c_void_p, c_ulong], c_void_p
    k.FreeLibrary.argtypes = [c_void_p]
    k.BeginUpdateResourceW.argtypes, k.BeginUpdateResourceW.restype = [c_wchar_p, c_int], c_void_p
    k.UpdateResourceW.argtypes = [c_void_p, c_void_p, c_void_p, wintypes.WORD, c_void_p, c_ulong]
    k.EndUpdateResourceW.argtypes = [c_void_p, c_int]
    return k


def resources(exe: Path, kind: int) -> list[tuple[int, int]]:
    """(number, language) of each one."""
    k, found = _kernel(), []
    module = k.LoadLibraryExW(str(exe), None, 0x2 | 0x20)  # only as data: nothing of it runs
    if not module:
        raise ctypes.WinError(ctypes.get_last_error())
    each_language = ctypes.WINFUNCTYPE(c_int, c_void_p, c_void_p, c_void_p, wintypes.WORD, c_void_p)
    each_name = ctypes.WINFUNCTYPE(c_int, c_void_p, c_void_p, c_void_p, c_void_p)
    k.EnumResourceNamesW.argtypes = [c_void_p, c_void_p, each_name, c_void_p]
    k.EnumResourceLanguagesW.argtypes = [c_void_p, c_void_p, c_void_p, each_language, c_void_p]

    def name(_m, _t, number, _p):
        if (number or 0) < 0x10000:  # the others have text for a name
            k.EnumResourceLanguagesW(module, kind, number, language, None)
        return 1
    language = each_language(lambda _m, _t, number, lang, _p: found.append((number, lang)) or 1)
    try:
        k.EnumResourceNamesW(module, kind, each_name(name), None)
    finally:
        k.FreeLibrary(module)
    return found


def read_icon(data: bytes) -> tuple[bytes, list[bytes]]:
    """The .ico file as Windows wants it inside a program: the list, and each picture."""
    _, kind, count = struct.unpack_from("<3H", data)
    if kind != 1 or not count:
        raise ValueError("not an icon")
    group, pictures = struct.pack("<3H", 0, 1, count), []
    for n in range(count):
        head, size, start = struct.unpack_from("<8sII", data, 6 + 16 * n)
        pictures.append(data[start:start + size])
        group += head + struct.pack("<IH", size, _FIRST + n)
    return group, pictures


def _block(key: str, value: bytes = b"", length: int = 0, text: bool = False, inside: tuple[bytes, ...] = ()) -> bytes:
    pad = lambda b: b + b"\0" * (-len(b) % 4)
    body = pad(b"\0" * 6 + key.encode("utf-16-le") + b"\0\0") + value
    for child in inside:
        body = pad(body) + child
    return struct.pack("<3H", len(body), length, int(text)) + body[6:]


def version(name: str, about: str) -> bytes:
    said = {"FileDescription": name, "ProductName": name, "InternalName": name, "OriginalFilename": f"{name}.exe",
            "FileVersion": "1.0", "ProductVersion": "1.0", "Comments": about}
    strings = tuple(_block(k, v.encode("utf-16-le") + b"\0\0", len(v) + 1, True) for k, v in said.items())
    fixed = struct.pack("<13I", 0xFEEF04BD, 0x10000, 0x10000, 0, 0x10000, 0, 0x3F, 0, 0x40004, 1, 0, 0, 0)
    return _block("VS_VERSION_INFO", fixed, len(fixed), inside=(
        _block("StringFileInfo", text=True, inside=(_block("040904b0", text=True, inside=strings),)),
        _block("VarFileInfo", text=True, inside=(_block("Translation", struct.pack("<2H", 0x409, 0x4B0), 4),))))


def dress(exe: Path, icon: Path, name: str, about: str) -> None:
    group, pictures = read_icon(icon.read_bytes())
    groups, versions = resources(exe, GROUP) or [(1, 0x409)], resources(exe, VERSION)
    k = _kernel()
    change = k.BeginUpdateResourceW(str(exe), 0)
    if not change:
        raise ctypes.WinError(ctypes.get_last_error())
    jobs = [(GROUP, n, lang, group) for n, lang in groups]
    jobs += [(ICON, _FIRST + n, groups[0][1], picture) for n, picture in enumerate(pictures)]
    jobs += [(VERSION, n, lang, None) for n, lang in versions] + [(VERSION, 1, 0x409, version(name, about))]
    for kind, number, lang, data in jobs:
        if not k.UpdateResourceW(change, kind, number, lang, data, len(data or b"")):
            problem = ctypes.WinError(ctypes.get_last_error())
            k.EndUpdateResourceW(change, 1)
            raise problem
    if not k.EndUpdateResourceW(change, 0):
        raise ctypes.WinError(ctypes.get_last_error())


def make(folder: Path) -> Path:
    """Ready and tried before it takes its place, so a failure leaves what worked before."""
    final, new = folder / "Ilha.exe", folder / "Ilha.novo.exe"
    try:
        shutil.copyfile(folder / "pythonw.exe", new)
        dress(new, Path(__file__).with_name("ilha.ico"), "Ilha", "Python, com o nome e o ícone da ilha")
        subprocess.run([str(new), "-c", "import ssl, ctypes"], check=True, timeout=60)
        os.replace(new, final)
    finally:
        new.unlink(missing_ok=True)
    return final


if __name__ == "__main__":
    try:
        print("  ", make(Path(sys.executable).parent).name, "pronto")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        print("   Ilha.exe não foi criado; a ilha abre pelo Python, como antes:", type(e).__name__)
