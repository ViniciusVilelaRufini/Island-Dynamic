"""Which round buttons the open island has, in what order, and the person's own shortcuts to programs and sites."""
from __future__ import annotations

import json
import logging
import math
import os
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from face_hello import config

STORE = config.DATA_DIR / "botoes.json"
TALK = "talk"
DEFAULT = ("timer", "agenda", "discord", "spotify", TALK, "agent", "lock")
MOST, MOST_LINKS = 7, 6


def site(text: str) -> str | None:
    """A web address, with https:// when it was left out."""
    text = text.strip()
    address = text if "://" in text else "https://" + text
    try:
        parts = urlsplit(address)
    except ValueError:
        return None
    host = parts.hostname or ""
    good = parts.scheme in ("http", "https") and "." in host.strip(".") and not any(c.isspace() for c in address)
    return address if good else None


def target(text) -> str | None:
    """What a shortcut may open: a site, or a program on this PC chosen by the person."""
    if not isinstance(text, str):
        return None
    if text.lower().endswith((".exe", ".lnk")) and Path(text).is_absolute():
        return text
    return site(text) if text.startswith(("http://", "https://")) else None


def load(known) -> tuple[list[str], dict[str, tuple[str, str]]]:
    """(the buttons in order, the shortcuts: identifier -> (name, what it opens))."""
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
        links = {str(k): (str(name), target(what)) for k, (name, what) in data["links"].items() if target(what)}
        order = [k for k in dict.fromkeys(data["order"]) if k in known or k in links][:MOST]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return list(DEFAULT), {}
    if TALK not in order:
        order = order[:MOST - 1] + [TALK]
    return order, links


def save(order: list[str], links: dict) -> None:
    try:
        STORE.parent.mkdir(parents=True, exist_ok=True)
        STORE.write_text(json.dumps({"order": order, "links": links}, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        logging.warning("the buttons were not saved: %s", type(e).__name__)


class Editor(QWidget):
    """The buttons in use above, the others below. Drag to change the order; click to take out or to put in."""
    changed = Signal(list)
    link_removed = Signal(str)
    STEP, PER_ROW, HEIGHT = 74, 8, 374
    TOP_ROW, FIRST_ROW, ROW = 80, 204, 68  # middle of the circles

    def __init__(self, parent: QWidget, draw):
        super().__init__(parent)
        self.setMouseTracking(True)
        self._draw = draw  # paints one button's symbol around the origin
        self.order: list[str] = []
        self.names: dict[str, str] = {}
        self.links: set[str] = set()
        self._at: dict[str, QPointF] = {}
        self._over = self._held = None
        self._from, self._mouse, self._moved = QPointF(), QPointF(), False
        self._before: list[str] = []
        self.hint = ""
        self._timer = QTimer(self, interval=8, timeout=self._step)

    def say(self, hint: str) -> None:
        self.hint = hint
        self.update()

    def fill(self, order: list[str], names: dict[str, str], links) -> None:
        self.order, self.names, self.links = list(order), names, set(links)
        self.hint = ""
        self._at = {k: v for k, v in self._at.items() if k in names}
        self._timer.start()
        self.update()

    # ---- places ----
    def places(self) -> dict[str, QPointF]:
        middle, found = self.width() / 2, {}
        for n, key in enumerate(self.order):
            found[key] = QPointF(middle + (n - (len(self.order) - 1) / 2) * 78, self.TOP_ROW)
        spare = [k for k in self.names if k not in self.order]
        for n, key in enumerate(spare):
            line, place = divmod(n, self.PER_ROW)
            count = min(self.PER_ROW, len(spare) - line * self.PER_ROW)
            found[key] = QPointF(middle + (place - (count - 1) / 2) * self.STEP, self.FIRST_ROW + line * self.ROW)
        return found

    def key_at(self, position: QPointF) -> str | None:
        for key, place in self.places().items():
            away = position - place
            if abs(away.x()) < 34 and -28 < away.y() < 40:
                return key
        return None

    def _erases(self, key: str, position: QPointF) -> bool:
        """The small cross of a shortcut that is not in the island."""
        away = position - self.places().get(key, QPointF(-99, -99)) - QPointF(-18, -17)
        return key in self.links and key not in self.order and math.hypot(away.x(), away.y()) <= 11

    def _step(self) -> None:
        still = True
        for key, place in self.places().items():
            if key == self._held and self._moved:
                self._at[key] = self._mouse
                continue
            now = self._at.setdefault(key, place)
            away = place - now
            if abs(away.x()) + abs(away.y()) < 0.4:
                self._at[key] = place
            else:
                self._at[key], still = now + away * 0.2, False
        if still and not self._moved:
            self._timer.stop()
        self.update()

    # ---- changes ----
    def _put(self, key: str) -> bool:
        if len(self.order) >= MOST:
            self.hint = f"Cabem {MOST - 1} além do Falar. Tire um antes"
            return False
        self.order.append(key)
        return True

    def click(self, key: str) -> None:
        self.hint = ""
        if key == TALK:
            self.hint = "O Falar fica sempre na ilha, mas pode mudar de lugar"
        elif key in self.order:
            self.order.remove(key)
            self.changed.emit(list(self.order))
        elif self._put(key):
            self.changed.emit(list(self.order))
        self._timer.start()

    def _drag(self) -> None:
        """Where the button would go if it were let go now; the others make room."""
        key, above = self._held, self._mouse.y() < (self.TOP_ROW + self.FIRST_ROW) / 2
        self.order = list(self._before)
        if not above and key != TALK:
            if key in self.order:
                self.order.remove(key)
            return
        if key not in self.order and not self._put(key):
            return
        self.order.remove(key)
        count = len(self.order) + 1
        place = round((self._mouse.x() - self.width() / 2) / 78 + (count - 1) / 2)
        self.order.insert(max(0, min(count - 1, place)), key)

    def mousePressEvent(self, event):
        event.accept()  # does not drag the island
        key = self.key_at(event.position())
        if event.button() == Qt.LeftButton and key:
            self._held, self._from, self._mouse, self._moved = key, event.position(), event.position(), False
            self._before = list(self.order)

    def mouseMoveEvent(self, event):
        self._mouse = event.position()
        if self._held and (self._moved or (self._mouse - self._from).manhattanLength() > 8):
            self._moved = True
            self.hint = ""
            self._drag()
            self._timer.start()
        over = self._held or self.key_at(event.position())
        if over != self._over:
            self._over = over
            self.update()
        self.setCursor(Qt.ClosedHandCursor if self._moved else Qt.PointingHandCursor if over else Qt.ArrowCursor)

    def mouseReleaseEvent(self, event):
        event.accept()
        key, moved = self._held, self._moved
        self._held, self._moved = None, False
        if event.button() != Qt.LeftButton or not key:
            return
        if moved:
            if self.order != self._before:
                self.changed.emit(list(self.order))
        elif self._erases(key, event.position()) and self._erases(key, self._from):
            self.link_removed.emit(key)
        elif key == self.key_at(event.position()):
            self.click(key)
        self._timer.start()

    def leaveEvent(self, _):
        self._over = None
        self.update()

    def hideEvent(self, _):
        self._held, self._moved, self._over, self.hint = None, False, None, ""
        self._timer.stop()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        font = QFont("Segoe UI Variable")

        def write(box: QRectF, words: str, size: int, alpha: int, weight=QFont.Medium, flags=Qt.AlignCenter) -> None:
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(245, 245, 247, alpha))
            p.drawText(box, flags, QFontMetrics(font).elidedText(words, Qt.ElideRight, int(box.width())))
        write(QRectF(2, 0, self.width() - 4, 20), self.hint or "Arraste para mudar a ordem. Clique para tirar ou colocar.", 13,
              240 if self.hint else 150, QFont.Normal, Qt.AlignLeft | Qt.AlignVCenter)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#232326"))
        p.drawRoundedRect(QRectF(0, 30, self.width(), 102), 16, 16)
        p.drawRoundedRect(QRectF(0, 166, self.width(), self.height() - 166), 16, 16)
        write(QRectF(2, 140, self.width(), 20), "Disponíveis", 13, 150, QFont.Normal, Qt.AlignLeft | Qt.AlignVCenter)
        places = self.places()
        for key in sorted(places, key=lambda k: k == self._held):  # the one in the hand goes above the others
            at, used = self._at.get(key, places[key]), key in self.order
            held = key == self._held and self._moved
            p.save()
            p.translate(at)
            if held:
                p.scale(1.14, 1.14)
            elif not used and key != self._over:
                p.setOpacity(0.72)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("#f5f5f7") if key == TALK else QColor(92, 92, 97) if held or key == self._over else QColor(58, 58, 62))
            p.drawEllipse(QPointF(0, 0), 23, 23)
            self._draw(p, key)
            if key != TALK and key == self._over and not held:  # what a click does
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ff453a" if used else "#30b158"))
                p.drawEllipse(QPointF(17, -17), 8, 8)
                p.setPen(QPen(Qt.white, 1.8))
                p.drawLine(QPointF(13.5, -17), QPointF(20.5, -17))
                if not used:
                    p.drawLine(QPointF(17, -20.5), QPointF(17, -13.5))
            if key in self.links and not used and key == self._over and not held:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ff453a"))
                p.drawEllipse(QPointF(-18, -17), 9, 9)
                p.setPen(QPen(Qt.white, 1.8))
                p.drawLine(QPointF(-21, -20), QPointF(-15, -14))
                p.drawLine(QPointF(-15, -20), QPointF(-21, -14))
            write(QRectF(-34, 26, 68, 16), self.names.get(key, ""), 11, 190)
            p.restore()


def open_target(what: str) -> None:
    os.startfile(what)
