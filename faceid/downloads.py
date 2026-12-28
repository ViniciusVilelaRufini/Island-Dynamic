"""Notices downloads by watching the Downloads folder. It never opens the files or the browser's history."""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from PySide6.QtCore import QThread, Signal

PARTIAL = (".crdownload", ".part", ".partial", ".opdownload")


class Watcher:
    """Compares two looks at the folder."""

    def __init__(self):
        self.before: set[str] | None = None  # finished files when nothing was being downloaded
        self.sizes: dict[str, int] = {}
        self.at, self.speed = 0.0, 0.0

    def look(self, files: dict[str, int], now: float) -> tuple[tuple[int, float] | None, list[str]]:
        """Returns (bytes so far, bytes per second) or None, and the names that have just finished."""
        partial = {n: s for n, s in files.items() if n.lower().endswith(PARTIAL)}
        whole = set(files) - set(partial)
        finished: list[str] = []
        if self.before is not None and set(self.sizes) - set(partial):  # one of them ended
            finished = sorted(n for n in whole - self.before if files[n] > 0)
        if self.before is None or finished or not partial:
            self.before = whole
        grown = sum(max(0, s - self.sizes.get(n, s)) for n, s in partial.items())
        if self.at and now > self.at:
            self.speed = self.speed * 0.6 + grown / (now - self.at) * 0.4 if self.speed else grown / (now - self.at)
        if not partial:
            self.speed = 0.0
        self.sizes, self.at = partial, now
        return ((sum(partial.values()), self.speed) if partial else None), finished


def folder() -> Path:
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\Shell Folders") as key:
            return Path(winreg.QueryValueEx(key, "{374DE290-123F-4565-9164-39C4925E467B}")[0])
    except OSError:
        return Path.home() / "Downloads"


def size_text(size: float) -> str:
    for unit, factor in (("GB", 1 << 30), ("MB", 1 << 20)):
        if size >= factor:
            return f"{size / factor:.1f} {unit}".replace(".", ",") if size < 10 * factor else f"{size / factor:.0f} {unit}"
    return f"{size / 1024:.0f} KB"


class Downloads(QThread):
    progress = Signal(object)  # (bytes, bytes per second) or None
    done = Signal(str)

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()

    def run(self) -> None:
        place, watcher, last = folder(), Watcher(), None
        while not self._stop.wait(1.0):
            files = {}
            try:
                with os.scandir(place) as entries:
                    for e in entries:
                        try:
                            if e.is_file():
                                # The size kept in the folder listing lags behind while a file is being written.
                                files[e.name] = (os.stat(e.path) if e.name.lower().endswith(PARTIAL) else e.stat()).st_size
                        except OSError:
                            pass
            except OSError:
                continue
            now, finished = watcher.look(files, time.monotonic())
            if now or last:
                self.progress.emit(now)
            last = now
            for name in finished[:3]:
                self.done.emit(str(place / name))

    def stop(self) -> None:
        self._stop.set()
