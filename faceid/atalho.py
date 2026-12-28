"""Ctrl + Windows, pressed and released with nothing else, starts talking to the island.

It only asks Windows whether keys are down at this moment. What is typed is never read, kept or sent.
"""
from __future__ import annotations

import ctypes
import time

from PySide6.QtCore import QObject, QTimer, Signal

CTRL, WINDOWS = 0x11, (0x5B, 0x5C)
UNASSIGNED = 0xE8  # a key that means nothing: with it, Windows does not open the Start menu on release
OURS = {0x11, 0xA2, 0xA3, 0x5B, 0x5C, UNASSIGNED}
LONGEST = 1.5


def is_down(key: int) -> bool:
    return bool(ctypes.windll.user32.GetAsyncKeyState(key) & 0x8000)


def keep_start_closed() -> None:
    ctypes.windll.user32.keybd_event(UNASSIGNED, 0, 0, 0)
    ctypes.windll.user32.keybd_event(UNASSIGNED, 0, 2, 0)


class Shortcut(QObject):
    pressed = Signal()

    def __init__(self, down=is_down, mask=keep_start_closed):
        super().__init__()
        self._down, self._mask, self._since, self._spoiled = down, mask, None, False
        self._timer = QTimer(self, interval=25, timeout=self.look)

    def start(self) -> None:
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        self._since = None

    def look(self) -> None:
        both = self._down(CTRL) and any(self._down(k) for k in WINDOWS)
        if not both:
            began, self._since = self._since, None
            if began is not None and not self._spoiled and time.monotonic() - began < LONGEST:
                self.pressed.emit()
            return
        others = any(self._down(k) for k in range(1, 255) if k not in OURS)  # Ctrl+Windows+arrow and the like, or a click
        if self._since is None:
            self._since, self._spoiled = time.monotonic(), others
            if not others:
                self._mask()
        self._spoiled = self._spoiled or others
