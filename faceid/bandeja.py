"""The tray: files left on the island to be dragged somewhere else later. It only remembers where they are; nothing is copied,
moved or opened."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path

from PySide6.QtCore import QMimeData, QPoint, QPointF, QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDrag, QFont, QFontMetrics, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QApplication, QWidget

from face_hello import config

from . import icons

STORE = config.DATA_DIR / "bandeja.json"
MOST = 30
ALL = "*"  # the tile that takes every file at once


def load() -> list[str]:
    try:
        found = json.loads(STORE.read_text(encoding="utf-8"))
        return [p for p in dict.fromkeys(found) if isinstance(p, str) and os.path.isabs(p) and os.path.exists(p)][:MOST]
    except (OSError, ValueError, TypeError):
        return []


def save(paths: list[str]) -> None:
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        STORE.write_text(json.dumps(paths, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logging.warning("the tray was not saved: %s", type(e).__name__)


def files_in(mime: QMimeData) -> list[str]:
    """Files and folders of this PC; pages dragged from a browser are not."""
    if not mime.hasUrls():
        return []
    return [os.path.normpath(u.toLocalFile()) for u in mime.urls() if u.isLocalFile() and os.path.exists(u.toLocalFile())]


def drag_away(source: QWidget, paths: list[str], picture: QPixmap) -> None:
    """Only a copy is offered, so the program that receives them never removes the originals."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) for p in paths])
    drag = QDrag(source)
    drag.setMimeData(mime)
    drag.setPixmap(picture)
    drag.setHotSpot(QPoint(28, 28))
    drag.exec(Qt.CopyAction)


class Tray(QWidget):
    changed, shown = Signal(), Signal(str)  # shown: a file to be seen in its folder
    TILE = 104

    def __init__(self, parent: QWidget, take=drag_away):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.paths = load()
        self.waiting = False  # a file is being held over the island
        self._take, self._icons = take, {}
        self._first, self._over, self._on_cross, self._down = 0, None, False, None

    def add(self, paths: list[str]) -> int:
        new = [p for p in dict.fromkeys(paths) if p not in self.paths]
        self.paths = (self.paths + new)[-MOST:]
        self._first = max(0, len(self.tiles()) - self.width() // self.TILE)
        self._keep()
        return len(new)

    def remove(self, path: str) -> None:
        self.paths = [] if path == ALL else [p for p in self.paths if p != path]
        self._over = None
        self._keep()

    def _keep(self) -> None:
        self._icons = {p: i for p, i in self._icons.items() if p in self.paths}
        self._first = max(0, min(self._first, len(self.tiles()) - self.width() // self.TILE))
        save(self.paths)
        self.changed.emit()
        self.update()

    def refresh(self) -> None:
        """Files moved or deleted meanwhile leave the tray."""
        there = [p for p in self.paths if os.path.exists(p)]
        if there != self.paths:
            self.paths = there
            self._keep()

    def tiles(self) -> list[str]:
        return ([ALL] if len(self.paths) > 1 else []) + self.paths

    def box(self, n: int) -> QRectF:
        """Few files stay in the middle; many can be scrolled."""
        tiles = len(self.tiles())
        left = max(0.0, (self.width() - tiles * self.TILE) / 2)
        return QRectF(left + (n - self._first) * self.TILE, 0, self.TILE, self.height())

    def _at(self, position: QPointF) -> int | None:
        return next((n for n in range(self._first, len(self.tiles())) if self.box(n).contains(position)), None)

    def _cross(self, n: int) -> QPointF:
        return QPointF(self.box(n).center().x() + 28, 14)

    def _icon(self, path: str):
        if path not in self._icons:
            self._icons[path] = icons.of_file(path)
        return self._icons[path]

    # ---- mouse ----
    def wheelEvent(self, event):
        step = -1 if event.angleDelta().y() > 0 else 1
        self._first = max(0, min(self._first + step, len(self.tiles()) - self.width() // self.TILE))
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        if self._down and event.buttons() & Qt.LeftButton:
            if (event.position() - self._down[1]).manhattanLength() >= QApplication.startDragDistance():
                name, self._down = self.tiles()[self._down[0]], None
                there = [p for p in (self.paths if name == ALL else [name]) if os.path.exists(p)]
                if there:
                    self._take(self, there, self._picture(name))
                self.refresh()
            return
        n = self._at(event.position())
        cross = n is not None and (event.position() - self._cross(n)).manhattanLength() < 15
        if (n, cross) != (self._over, self._on_cross):
            self._over, self._on_cross = n, cross
            self.setToolTip("" if n is None else "Limpar a bandeja" if cross and self.tiles()[n] == ALL else "Tirar da bandeja" if cross else
                            "Arraste para levar todos" if self.tiles()[n] == ALL else self.tiles()[n])
            self.update()

    def leaveEvent(self, _):
        self._over, self._on_cross = None, False
        self.update()

    def mousePressEvent(self, event):
        event.accept()  # does not drag the island
        n = self._at(event.position())
        self._down = (n, event.position()) if event.button() == Qt.LeftButton and n is not None else None

    def mouseReleaseEvent(self, event):
        down, self._down = self._down, None
        n = self._at(event.position())
        if not down or down[0] != n:
            return
        name = self.tiles()[n]
        if (event.position() - self._cross(n)).manhattanLength() < 15:
            self.remove(name)
        elif name != ALL:
            self.shown.emit(name)

    # ---- drawing ----
    def _picture(self, name: str) -> QPixmap:
        picture = QPixmap(56 * 2, 56 * 2)
        picture.setDevicePixelRatio(2)
        picture.fill(Qt.transparent)
        p = QPainter(picture)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self._paint_tile(p, name, QRectF(4, 4, 48, 48))
        p.end()
        return picture

    def _paint_tile(self, p: QPainter, name: str, box: QRectF) -> None:
        for n, path in enumerate(self.paths[-2:] if name == ALL else [name]):
            place = box.adjusted(7, 7, -7, -7).translated(18 * n - 9, 10 * n - 5) if name == ALL else box
            if icon := self._icon(path):
                p.drawImage(place, icon)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#64b5ff"))
                p.drawRoundedRect(place.adjusted(6, 2, -6, -2), 6, 6)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        font = QFont("Segoe UI Variable")
        tiles = self.tiles()
        if self.waiting or not tiles:
            pen = QPen(QColor(100, 181, 255, 230) if self.waiting else QColor(255, 255, 255, 60), 1.6, Qt.DashLine)
            p.setPen(pen)
            p.setBrush(QColor(100, 181, 255, 36) if self.waiting else Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 20, 20)
        if self.waiting or not tiles:
            font.setPixelSize(15 if self.waiting else 13)
            font.setWeight(QFont.DemiBold if self.waiting else QFont.Normal)
            p.setFont(font)
            p.setPen(QColor(245, 245, 247, 255 if self.waiting else 160))
            p.drawText(QRectF(self.rect()), Qt.AlignCenter, "Solte aqui para guardar" if self.waiting else
                       "Arraste um arquivo até a ilha para guardar aqui.\nDepois, arraste daqui para onde quiser.")
            return
        for n in range(self._first, len(tiles)):
            box, name = self.box(n), tiles[n]
            if box.right() > self.width() + 1:
                break
            over = n == self._over
            if over:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 24))
                p.drawRoundedRect(box.adjusted(3, 1, -3, -1), 16, 16)
            self._paint_tile(p, name, QRectF(box.center().x() - 24, 12, 48, 48))
            font.setPixelSize(12)
            font.setWeight(QFont.DemiBold if name == ALL else QFont.Normal)
            p.setFont(font)
            p.setPen(QColor(245, 245, 247, 255 if over else 200))
            words = f"Todos ({len(self.paths)})" if name == ALL else Path(name).name or name
            words = QFontMetrics(font).elidedText(words, Qt.ElideMiddle, int((box.width() - 12) * 1.7))  # in two lines
            fits = all(QFontMetrics(font).horizontalAdvance(word) < box.width() - 12 for word in words.split())
            p.drawText(box.adjusted(6, 63, -6, 0), Qt.AlignHCenter | Qt.AlignTop | (Qt.TextWordWrap if fits else Qt.TextWrapAnywhere), words)
            if over:
                c = self._cross(n)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ff453a") if self._on_cross else QColor("#5a5a5e"))
                p.drawEllipse(c, 9, 9)
                p.setPen(QPen(Qt.white, 1.6, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(c + QPointF(-3, -3), c + QPointF(3, 3))
                p.drawLine(c + QPointF(3, -3), c + QPointF(-3, 3))
