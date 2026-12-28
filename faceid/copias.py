"""What was copied lately, to be used again. Kept only in memory, and never what a program marks as secret."""
from __future__ import annotations

import ctypes
import logging
import os
import time
from dataclasses import dataclass, field
from itertools import count

from PySide6.QtCore import QMimeData, QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QGuiApplication, QImage

from face_hello import config

from . import icons
from .system_controls import window_in_front
from .texto import program_of

OFF = config.DATA_DIR / "sem_copias"  # exists when the history was turned off
MOST, MOST_IMAGES, LONGEST = 30, 3, 200_000
# Password managers and browsers mark what they copy in secret with one of these.
_SECRET = ("ExcludeClipboardContentFromMonitorProcessing", "Clipboard Viewer Ignore", "CanIncludeInClipboardHistory")
_KEEPERS = {"1password.exe", "bitwarden.exe", "keepass.exe", "keepassxc.exe", "dashlane.exe", "lastpass.exe", "nordpass.exe",
            "protonpass.exe", "proton pass.exe", "enpass.exe", "keeperpasswordmanager.exe", "roboform.exe"}


def secret() -> bool:
    user = ctypes.windll.user32
    return any(user.IsClipboardFormatAvailable(user.RegisterClipboardFormatW(name)) for name in _SECRET) \
        or program_of(window_in_front()) in _KEEPERS


@dataclass
class Copy:
    text: str = ""
    image: QImage | None = None
    files: tuple[str, ...] = ()
    when: float = field(default_factory=time.time)
    key: str = ""

    def same_as(self, other: Copy) -> bool:
        return (self.text, self.files) == (other.text, other.files) and self.image == other.image

    @property
    def title(self) -> str:
        if self.files:
            return ", ".join(os.path.basename(f.rstrip("/\\")) or f for f in self.files[:3])
        return " ".join(self.text[:300].split()) if self.text else "Imagem"

    @property
    def about(self) -> str:
        if self.files:
            return f"{len(self.files)} arquivos" if len(self.files) > 1 else "Arquivo"
        if self.text:
            return "Link" if self.text.strip().startswith(("http://", "https://")) and len(self.text.split()) == 1 else \
                f"Texto · {len(self.text)} caracteres"
        return f"{self.image.width()} × {self.image.height()}"


class Copies(QObject):
    changed = Signal()

    def __init__(self, is_secret=secret):
        super().__init__()
        self.kept: list[Copy] = []  # the latest first
        self.pictures: dict[str, QImage] = {}
        self.quiet = False  # the island itself is using the clipboard
        self._secret, self._numbers, self._on = is_secret, count(), False
        self._board = QGuiApplication.clipboard()
        self._soon = QTimer(self, singleShot=True, interval=80, timeout=self._read)  # one copy can be announced several times

    @property
    def on(self) -> bool:
        return self._on

    def use(self, on: bool) -> None:
        if on != self._on:
            self._on = on
            (self._board.dataChanged.connect if on else self._board.dataChanged.disconnect)(self._came)
        if not on:
            self.clear()

    def _came(self) -> None:
        if not self.quiet:
            self._soon.start()

    def _read(self) -> None:
        if self.quiet or not self._on or self._secret():
            return
        mime = self._board.mimeData()
        if mime is None:
            return
        files = tuple(u.toLocalFile() for u in mime.urls() if u.isLocalFile()) if mime.hasUrls() else ()
        text = "" if files or not mime.hasText() else mime.text()
        if files:
            self.add(Copy(files=files))
        elif text.strip():
            if len(text) <= LONGEST:
                self.add(Copy(text=text))
        elif mime.hasImage():
            image = self._board.image()
            if not image.isNull():
                self.add(Copy(image=image))

    def add(self, new: Copy) -> None:
        old = next((c for c in self.kept if c.same_as(new)), None)
        if old:
            self.kept.remove(old)
        new.key = old.key if old else str(next(self._numbers))
        self.kept.insert(0, new)
        extra = [c.key for c in self.kept if c.image][MOST_IMAGES:]
        self.kept = [c for c in self.kept if c.key not in extra][:MOST]
        self.pictures = {c.key: self.pictures.get(c.key) or picture for c in self.kept if (picture := self.pictures.get(c.key) or self._picture(c))}
        self.changed.emit()

    @staticmethod
    def _picture(c: Copy) -> QImage | None:
        if c.image:
            small = c.image.scaled(96, 96, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            return small.copy((small.width() - 96) // 2, (small.height() - 96) // 2, 96, 96)
        return icons.of_file(os.path.normpath(c.files[0])) if c.files else None

    def clear(self) -> None:
        self.kept, self.pictures = [], {}
        self.changed.emit()

    def use_again(self, key: str) -> Copy | None:
        c = next((c for c in self.kept if c.key == key), None)
        if c is None:
            return None
        if c.image:
            self._board.setImage(c.image)
        elif c.files:
            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(f) for f in c.files])
            self._board.setMimeData(mime)
        else:
            self._board.setText(c.text)
        logging.info("copied again")
        return c

    def rows(self) -> list[tuple]:
        """As the list of the page wants them."""
        return [(c.key, c.title, c.about, c.key, f"{time.localtime(c.when).tm_hour:02}:{time.localtime(c.when).tm_min:02}") for c in self.kept]
