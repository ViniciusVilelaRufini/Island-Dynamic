"""Which round buttons the open island has, in what order, and the person's own shortcuts to programs and sites."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QMenu, QWidget

from face_hello import config

STORE = config.DATA_DIR / "botoes.json"
TALK, NEW = "talk", "+"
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
    new_wanted = Signal(QPointF)
    link_removed = Signal(str)
    STEP, PER_ROW = 70, 10
    TOP_ROW, FIRST_ROW, ROW = 84, 162, 66  # middle of the circles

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
        spare = [k for k in self.names if k not in self.order] + ([NEW] if len(self.links) < MOST_LINKS else [])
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

    def click(self, key: str, where: QPointF) -> None:
        self.hint = ""
        if key == NEW:
            self.new_wanted.emit(where)
        elif key == TALK:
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
        if self._held and self._held != NEW and (self._moved or (self._mouse - self._from).manhattanLength() > 8):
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
        if event.button() == Qt.RightButton:
            key = self.key_at(event.position())
            if key in self.links:
                menu = QMenu(self)
                menu.addAction("Apagar este atalho", lambda: self.link_removed.emit(key))
                menu.exec(event.globalPosition().toPoint())
            return
        key, moved = self._held, self._moved
        self._held, self._moved = None, False
        if event.button() != Qt.LeftButton or not key:
            return
        if moved:
            if self.order != self._before:
                self.changed.emit(list(self.order))
        elif key == self.key_at(event.position()):
            self.click(key, event.globalPosition())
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
        write(QRectF(28, 14, 300, 24), "Editar botões", 15, 255, QFont.DemiBold, Qt.AlignLeft | Qt.AlignVCenter)
        write(QRectF(28, 34, 460, 18), self.hint or "Arraste para mudar a ordem. Clique para tirar ou colocar.", 12,
              230 if self.hint else 150, QFont.Normal, Qt.AlignLeft | Qt.AlignVCenter)
        p.setPen(QColor(255, 255, 255, 28))
        p.drawLine(QPointF(28, 131), QPointF(self.width() - 28, 131))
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
            p.setPen(QPen(QColor(255, 255, 255, 110), 1.2, Qt.DashLine) if key == NEW else Qt.NoPen)
            p.setBrush(QColor("#f5f5f7") if key == TALK else QColor(74, 74, 78) if held or key == self._over else QColor(42, 42, 45))
            p.drawEllipse(QPointF(0, 0), 23, 23)
            self._draw(p, key)
            if key != TALK and key == self._over and not held and key != NEW:  # what a click does
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#ff453a" if used else "#30b158"))
                p.drawEllipse(QPointF(17, -17), 8, 8)
                p.setPen(QPen(Qt.white, 1.8))
                p.drawLine(QPointF(13.5, -17), QPointF(20.5, -17))
                if not used:
                    p.drawLine(QPointF(17, -20.5), QPointF(17, -13.5))
            write(QRectF(-34, 26, 68, 16), "Novo" if key == NEW else self.names.get(key, ""), 11, 190)
            p.restore()


def open_target(what: str) -> None:
    os.startfile(what)
