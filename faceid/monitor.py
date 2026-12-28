"""How the PC is: processor, memory, disk, battery and Bluetooth devices. Asked to Windows only while the page is open."""
from __future__ import annotations

import ctypes
import os
import shutil
import threading
import time
from ctypes import byref, wintypes
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from .system_controls import _guid


@dataclass(frozen=True)
class Reading:
    cpu: float  # 0 to 100, like every percentage here
    memory: tuple[int, int]  # used and total bytes
    disk: tuple[int, int]
    battery: tuple[int, bool] | None = None  # percentage, plugged in
    devices: tuple[tuple[str, int | None], ...] = ()  # name, battery


class _Memory(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("load", wintypes.DWORD)] + [
        (n, ctypes.c_ulonglong) for n in ("total", "free", "page", "page_free", "virtual", "virtual_free", "extended")]


class _Power(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ubyte) for n in ("line", "flag", "percent", "saver")] + [("left", wintypes.DWORD), ("full", wintypes.DWORD)]


def _times() -> tuple[int, int]:
    """Idle and total time of all processors since the start."""
    idle, kernel, user = (ctypes.c_ulonglong() for _ in range(3))
    ctypes.windll.kernel32.GetSystemTimes(byref(idle), byref(kernel), byref(user))
    return idle.value, kernel.value + user.value  # the kernel's includes the idle


def busy(before: tuple[int, int], now: tuple[int, int]) -> float:
    total = now[1] - before[1]
    return max(0.0, min(100.0, 100 * (1 - (now[0] - before[0]) / total))) if total > 0 else 0.0


def memory() -> tuple[int, int]:
    m = _Memory(ctypes.sizeof(_Memory))
    ctypes.windll.kernel32.GlobalMemoryStatusEx(byref(m))
    return m.total - m.free, m.total


def disk() -> tuple[int, int]:
    try:
        d = shutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
        return d.used, d.total
    except OSError:
        return 0, 0


def battery() -> tuple[int, bool] | None:
    power = _Power()
    if not ctypes.windll.kernel32.GetSystemPowerStatus(byref(power)) or power.flag & 128 or power.percent > 100:
        return None  # a desktop computer
    return power.percent, power.line == 1


class _Key(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte * 16), ("number", wintypes.ULONG)]


_NAME = _Key(_guid("a45c254e-df1c-4efd-8020-67d146a850e0"), 14)  # what Windows calls it
_LABEL = _Key(_guid("b725f130-47ef-101a-a5f1-02608c9eebac"), 10)
_BOX = _Key(_guid("8c7ed206-3f8a-4827-b3ab-ae9e1faefc6c"), 2)  # the same for all the parts of one device
_CHARGE = _Key(_guid("104ea319-6ee2-4701-bd47-8ddbf425bbe5"), 2)
_CONNECTED = _Key(_guid("83da6326-97a6-4088-9453-a1923f573b29"), 15)


def _property(node, key: _Key) -> bytes:
    kind, size, data = wintypes.ULONG(), wintypes.ULONG(1024), ctypes.create_string_buffer(1024)
    failed = ctypes.windll.cfgmgr32.CM_Get_DevNode_PropertyW(node, byref(key), byref(kind), data, byref(size), 0)
    return b"" if failed else data.raw[:size.value]


def merge(parts) -> tuple[tuple[str, int | None], ...]:
    """parts: (device, name, connected, battery) of each part. One line for each connected device."""
    found: dict[bytes, list] = {}
    for box, name, connected, charge in parts:
        device = found.setdefault(box, ["", False, None])
        if connected is not None:  # only the device itself knows it, and has the good name
            device[0], device[1] = name or device[0], device[1] or connected
        if charge is not None and 0 <= charge <= 100:
            device[2] = charge
    return tuple(sorted((name, charge) for name, connected, charge in found.values() if connected and name))


def devices() -> tuple[tuple[str, int | None], ...]:
    """Connected Bluetooth devices. Many tell their battery; some do not."""
    cfg, parts = ctypes.windll.cfgmgr32, []
    for family in ("BTHENUM", "BTHLE", "BTHLEDEVICE"):
        size = wintypes.ULONG()
        if cfg.CM_Get_Device_ID_List_SizeW(byref(size), family, 0x101) or size.value < 2:  # this family, only what is present
            continue
        names = ctypes.create_unicode_buffer(size.value)
        if cfg.CM_Get_Device_ID_ListW(family, names, size, 0x101):
            continue
        for name in filter(None, names[:].split("\0")):
            node = wintypes.DWORD()
            if cfg.CM_Locate_DevNodeW(byref(node), name, 0):
                continue
            itself = "\\DEV_" in name.upper()
            charge = _property(node, _CHARGE)
            title = (_property(node, _NAME) or _property(node, _LABEL)).decode("utf-16-le", "ignore").strip("\0") if itself else ""
            parts.append((_property(node, _BOX), title, _property(node, _CONNECTED)[:1] == b"\xff" if itself else None,
                          charge[0] if charge else None))
    return merge(parts)


class Monitor(QThread):
    read = Signal(object)

    def __init__(self):
        super().__init__()
        self._stop, self._wake, self.watching = threading.Event(), threading.Event(), False

    def watch(self, on: bool) -> None:
        self.watching = on
        if on:
            self._wake.set()

    def run(self) -> None:
        while not self._stop.is_set():
            self._wake.wait()
            self._wake.clear()
            before, things, looked = _times(), (), 0.0
            self._stop.wait(0.15)
            while self.watching and not self._stop.is_set():
                if not looked or time.monotonic() - looked > 10:
                    things, looked = devices(), time.monotonic()
                now = _times()
                self.read.emit(Reading(busy(before, now), memory(), disk(), battery(), things))
                before = now
                self._stop.wait(1.0)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()


def _gb(size: float) -> str:
    return f"{size / 2**30:.1f}".replace(".", ",") if size < 100 * 2**30 else f"{size / 2**30:.0f}"


class Gauges(QWidget):
    """Rings that glide to each new value, and the devices beside them."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.now: Reading | None = None
        self._values: dict[str, float] = {}
        self._step = QTimer(self, interval=16, timeout=self._glide)

    def show_reading(self, reading: Reading) -> None:
        self.now = reading
        if self.isVisible():
            self._step.start()
        self.update()

    def rings(self) -> list[tuple[str, float, str, str]]:
        """Name, percentage, details, colour."""
        r = self.now
        if r is None:
            return []
        share = lambda pair: 100 * pair[0] / pair[1] if pair[1] else 0.0
        found = [("Processador", r.cpu, "", "#64b5ff"), ("Memória", share(r.memory), f"{_gb(r.memory[0])} de {_gb(r.memory[1])} GB", "#30d158"),
                 ("Disco", share(r.disk), f"{_gb(r.disk[1] - r.disk[0])} GB livres", "#bf5af2")]
        if r.battery:
            found.append(("Bateria", r.battery[0], "Carregando" if r.battery[1] else "Na bateria", "#30d158"))
        # Full is bad news for all but the battery, for which empty is.
        return [(name, value, about, "#ff453a" if (value < 20 if name == "Bateria" else value >= 90) else color) for name, value, about, color in found]

    def _glide(self) -> None:
        moving = False
        for name, value, *_ in self.rings():
            now = self._values.get(name, 0.0)
            self._values[name] = value if abs(value - now) < 0.2 else now + (value - now) * 0.14
            moving = moving or self._values[name] != value
        if not moving or not self.isVisible():
            self._step.stop()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont("Segoe UI Variable")

        def write(box: QRectF, words: str, size: int, alpha: int = 255, weight=QFont.Normal, flags=Qt.AlignCenter) -> None:
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(245, 245, 247, alpha))
            p.drawText(box, flags, QFontMetrics(font).elidedText(words, Qt.ElideRight, int(box.width())))

        if self.now is None:
            write(QRectF(self.rect()), "Medindo…", 13, 160)
            return
        rings = self.rings()
        step = 100 if len(rings) < 4 else 92
        for n, (name, value, about, color) in enumerate(rings):
            middle = QPointF(step * n + step / 2, 40)
            ring = QRectF(middle.x() - 34, middle.y() - 34, 68, 68)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 30), 7))
            p.drawEllipse(ring)
            p.setPen(QPen(QColor(color), 7, Qt.SolidLine, Qt.RoundCap))
            shown = self._values.get(name, 0.0)
            p.drawArc(ring, 90 * 16, -round(max(0.5, shown) * 3.6 * 16))
            write(ring, f"{round(shown)}%", 17, weight=QFont.DemiBold)
            write(QRectF(middle.x() - step / 2, 82, step, 18), name, 12, weight=QFont.DemiBold)
            write(QRectF(middle.x() - step / 2, 99, step, 16), about, 11, 150)
        left = step * len(rings) + 18
        p.setPen(QColor(255, 255, 255, 28))
        p.drawLine(QPointF(left, 4), QPointF(left, self.height() - 4))
        left += 20
        wide = self.width() - left
        if not self.now.devices:
            write(QRectF(left, 0, wide, self.height()), "Nenhum aparelho Bluetooth", 12, 150)
        for n, (name, charge) in enumerate(self.now.devices[:4]):
            y = 2 + 29 * n
            write(QRectF(left, y, wide - 64, 24), name, 13, flags=Qt.AlignVCenter | Qt.AlignLeft)
            if charge is None:
                write(QRectF(left + wide - 62, y, 62, 24), "Ligado", 12, 150, flags=Qt.AlignVCenter | Qt.AlignRight)
                continue
            write(QRectF(left + wide - 62, y, 34, 24), f"{charge}%", 12, 200, flags=Qt.AlignVCenter | Qt.AlignRight)
            cell = QRectF(left + wide - 23, y + 7, 20, 10)
            p.setPen(QPen(QColor(245, 245, 247, 150), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(cell, 3, 3)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#ff453a" if charge < 20 else "#30d158"))
            p.drawRoundedRect(QRectF(cell.x() + 2, cell.y() + 2, max(2.0, 16 * charge / 100), 6), 1.5, 1.5)
