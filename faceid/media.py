"""What is playing in Windows (Spotify, a browser, any player), read through a small PowerShell helper."""
from __future__ import annotations

import base64
import json
import logging
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtGui import QColor, QImage


@dataclass(frozen=True)
class Song:
    title: str
    artist: str
    playing: bool = False
    position: float = 0.0
    duration: float = 0.0
    updated: float = 0.0  # clock time at which position was true

    def same_as(self, other: Song | None) -> bool:
        return other is not None and (self.title, self.artist) == (other.title, other.artist)

    def now(self) -> float:
        passed = max(0.0, time.time() - self.updated) if self.playing and self.updated > 0 else 0.0
        return min(self.duration, max(0.0, self.position + passed))


def parse(line: str) -> tuple[Song | None, bytes | None]:
    """The song and its cover; a cover of None means "not sent this time"."""
    data = json.loads(line)
    art = data.get("art")
    art = base64.b64decode(art) if art else (None if art is None else b"")
    if not data.get("title"):
        return None, None
    return Song(data["title"], data.get("artist", ""), bool(data.get("playing")), float(data.get("position", 0)),
                float(data.get("duration", 0)), float(data.get("updated", 0))), art


def accent(image: QImage) -> QColor:
    """A lively colour from the cover, bright enough to read on black."""
    small = image.scaled(20, 20, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    total, red, green, blue = 0.001, 0.0, 0.0, 0.0
    for y in range(small.height()):
        for x in range(small.width()):
            c = small.pixelColor(x, y)
            weight = (c.saturationF() * c.valueF()) ** 2
            total, red = total + weight, red + c.redF() * weight
            green, blue = green + c.greenF() * weight, blue + c.blueF() * weight
    if total < 2:
        return QColor("#f5f5f7")  # a black and white cover
    mixed = QColor.fromRgbF(min(1, red / total), min(1, green / total), min(1, blue / total))
    return QColor.fromHsvF(max(0.0, mixed.hueF()), min(0.75, mixed.saturationF() * 1.2), 1.0)


class Media(QThread):
    changed = Signal(object, object, str)  # Song or None, cover bytes or None, program
    message = Signal(str, str, str)  # program, who, text
    listening = Signal(str)  # "ok", "denied" or "error": whether the messages can be read

    def __init__(self):
        super().__init__()
        self._stop, self._process = threading.Event(), None

    def run(self) -> None:
        for _ in range(5):  # Windows may restart its media service
            self._process = p = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                 str(Path(__file__).with_name("media.ps1"))],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, encoding="utf-8", creationflags=subprocess.CREATE_NO_WINDOW)
            if self._stop.is_set():
                self._close()
            for line in p.stdout:
                try:
                    data = json.loads(line)
                    if "messages" in data:
                        logging.info("notifications: %s", data["messages"])
                        self.listening.emit(data["messages"])
                    elif data.get("message"):
                        self.message.emit(data["app"], data["title"], data["text"])
                    else:
                        self.changed.emit(*parse(line), data.get("app", ""))
                except (ValueError, KeyError, TypeError):
                    logging.warning("unreadable media line")
            p.wait()
            self.changed.emit(None, None, "")
            if self._stop.wait(5):
                return

    def _close(self) -> None:
        try:
            self._process.stdin.close()
        except OSError:
            pass

    def stop(self) -> None:
        self._stop.set()
        if self._process:
            self._close()
