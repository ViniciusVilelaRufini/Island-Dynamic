"""The black capsule at the top of the screen and its face glyph, drawn entirely in code."""
from __future__ import annotations

import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

IDLE, SCANNING, SUCCESS, FAILED = "idle", "scanning", "success", "failed"
_SMALL, _LARGE = (126.0, 36.0, 18.0), (164.0, 164.0, 44.0)  # width, height, corner radius
_WHITE, _GREEN, _RED = QColor("#f5f5f7"), QColor("#32d74b"), QColor("#ff453a")


def _ease(t: float) -> float:
    return 1 - (1 - min(1.0, max(0.0, t))) ** 3


def _spring(t: float) -> float:
    """Reaches 1 with one small overshoot."""
    return 1.0 if t >= 1 else 1 - math.exp(-6 * t) * math.cos(9 * t)


class Island(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(220, 200)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.state = IDLE
        self._t0 = time.monotonic()
        self._from = self._size = _SMALL
        self._timer = QTimer(self, interval=16, timeout=self.update)

    def set_state(self, state: str) -> None:
        if state == self.state:
            return
        self.state, self._t0, self._from = state, time.monotonic(), self._size
        self._timer.start()
        self.update()

    def paintEvent(self, _):
        t = time.monotonic() - self._t0
        target = _SMALL if self.state == IDLE else _LARGE
        k = _spring(t / 0.7)
        self._size = tuple(a + (b - a) * k for a, b in zip(self._from, target))
        w, h, r = self._size
        if self.state == IDLE and t > 0.8:
            self._timer.stop()

        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        shake = 9 * math.sin(t * 38) * math.exp(-5 * t) if self.state == FAILED else 0.0
        p.translate(self.width() / 2 + shake, 8)
        p.setPen(Qt.NoPen)
        p.setBrush(Qt.black)
        p.drawRoundedRect(QRectF(-w / 2, 0, w, h), r, r)

        # The glyph fades with the capsule so it never spills outside it.
        visible = max(0.0, min(1.0, (h - 70) / 80))
        if visible <= 0:
            return
        p.setOpacity(visible)
        p.translate(0, h / 2)
        p.scale(h / _LARGE[1], h / _LARGE[1])
        if self.state == SUCCESS:
            self._paint_success(p, t)
        else:
            self._paint_face(p, t)

    @staticmethod
    def _pen(color: QColor, width: float = 5.5) -> QPen:
        return QPen(color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)

    def _paint_face(self, p: QPainter, t: float, morph: float = 0.0) -> None:
        color = _RED if self.state == FAILED else _WHITE
        s = 44.0
        if self.state == SCANNING:
            s += 2.5 * math.sin(t * 3.2)
        # Corner brackets grow into a full circle as morph goes from 0 to 1.
        p.setPen(self._pen(_GREEN if morph > 0.5 else color))
        p.setBrush(Qt.NoBrush)
        radius = 16 + (s - 16) * morph
        arm = 12 * (1 - morph)
        for q in range(4):
            p.save()
            p.rotate(90 * q)
            path = QPainterPath(QPointF(-s, -s + radius + arm))
            path.lineTo(-s, -s + radius)
            path.arcTo(QRectF(-s, -s, 2 * radius, 2 * radius), 180, -90)
            path.lineTo(-s + radius + arm, -s)
            p.drawPath(path)
            p.restore()
        if morph > 0:
            return
        # Features slide and narrow together, which reads as a head turning in depth.
        turn = math.sin(t * 2.1) * 0.55 if self.state == SCANNING else 0.0
        c, dx = math.cos(turn), 13 * math.sin(turn)
        p.drawLine(QPointF(dx - 17 * c, -14), QPointF(dx - 17 * c, -6))
        p.drawLine(QPointF(dx + 17 * c, -14), QPointF(dx + 17 * c, -6))
        nose = QPainterPath(QPointF(dx * 1.5 + 1, -13))
        nose.lineTo(dx * 1.5 + 1, 3)
        nose.quadTo(dx * 1.5 + 1, 7, dx * 1.5 - 5, 7)
        p.drawPath(nose)
        sad = self.state == FAILED
        mouth = QPainterPath(QPointF(dx - 15 * c, 23 if sad else 17))
        mouth.quadTo(dx, 13 if sad else 29, dx + 15 * c, 23 if sad else 17)
        p.drawPath(mouth)

    def _paint_success(self, p: QPainter, t: float) -> None:
        self._paint_face(p, t, morph=max(0.001, _ease(t / 0.35)))
        k = _ease((t - 0.25) / 0.35)
        if k <= 0:
            return
        a, b, c = QPointF(-19, 1), QPointF(-6, 15), QPointF(20, -14)
        first = math.dist(a.toTuple(), b.toTuple())
        length = first + math.dist(b.toTuple(), c.toTuple())
        done = k * length
        check = QPainterPath(a)
        check.lineTo(a + (b - a) * min(1.0, done / first))
        if done > first:
            check.lineTo(b + (c - b) * ((done - first) / (length - first)))
        p.setPen(self._pen(_GREEN, 6))
        p.drawPath(check)
