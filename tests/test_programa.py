"""Ilha.exe made in a temporary folder, from this Python's own pythonw.exe. Nothing is opened or installed."""
import ctypes
import shutil
import sys
from pathlib import Path

import pytest

if sys.platform != "win32":
    pytest.skip("Windows only", allow_module_level=True)
from faceid import programa

BASE = Path(sys.base_prefix) / "pythonw.exe"


def told(exe, what):
    """The name as Windows itself reads it."""
    api = ctypes.windll.version
    size = api.GetFileVersionInfoSizeW(str(exe), None)
    data = ctypes.create_string_buffer(size)
    assert size and api.GetFileVersionInfoW(str(exe), 0, size, data)
    text, length = ctypes.c_wchar_p(), ctypes.c_uint()
    assert api.VerQueryValueW(data, f"\\StringFileInfo\\040904b0\\{what}", ctypes.byref(text), ctypes.byref(length))
    return text.value


@pytest.mark.skipif(not BASE.exists(), reason="no pythonw.exe")
def test_name_and_icon(tmp_path):
    exe = tmp_path / "Ilha.exe"
    shutil.copyfile(BASE, exe)
    icon = Path(programa.__file__).with_name("ilha.ico")
    programa.dress(exe, icon, "Ilha", "teste")
    assert told(exe, "FileDescription") == "Ilha" and len(programa.resources(exe, programa.VERSION)) == 1
    ours = {n for n, _ in programa.resources(exe, programa.ICON) if n >= 500}
    assert len(ours) == len(programa.read_icon(icon.read_bytes())[1])


def test_a_failure_keeps_what_was_there(tmp_path):
    (tmp_path / "Ilha.exe").write_bytes(b"antigo")
    (tmp_path / "pythonw.exe").write_bytes(b"quebrado")
    with pytest.raises(OSError):
        programa.make(tmp_path)
    assert (tmp_path / "Ilha.exe").read_bytes() == b"antigo" and not (tmp_path / "Ilha.novo.exe").exists()
