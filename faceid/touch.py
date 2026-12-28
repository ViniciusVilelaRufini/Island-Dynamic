"""Buttons that answer the finger: they sink, send out a ripple and spring back."""
from __future__ import annotations

import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QPushButton

WHITE = QColor("#f5f5f7")


def _alpha(color: QColor, alpha: float) -> QColor:
    c = QColor(color)
    c.setAlphaF(max(0.0, min(1.0, alpha)))
    return c


class TouchButton(QPushButton):
    """kind: "bare" (only the symbol), "round" (circle with a name under it), "main" (white circle) or "pill"."""

    def __init__(self, symbol: str, name: str, action, kind: str, label: str = "", size: int = 20, draw=None):
        super().__init__(symbol, clicked=action, focusPolicy=Qt.NoFocus)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.kind, self.label, self.size_, self.draw = kind, label, size, draw
        self.fill: QColor | None = None  # a colour of its own, such as red while muted
        self._scale, self._speed, self._light = 1.0, 0.0, 0.0
        self._ripple = self._enter = None
        self._last = time.monotonic()
        self._timer = QTimer(self, interval=7, timeout=self._step)
        self._timer.setTimerType(Qt.PreciseTimer)
        self.pressed.connect(self._wake)
        self.released.connect(self._let_go)

    def sizeHint(self) -> QSize:
        return QSize(40, 40)

    def enter(self, delay: float) -> None:
        """Pops in, a moment after the button before it."""
        self._enter, self._scale, self._speed = time.monotonic() + delay, 0.55, 0.0
        self._wake()

    def _let_go(self) -> None:
        self._ripple = time.monotonic()
        self._speed += 5.0
        self._wake()

    def _wake(self) -> None:
        if not self._timer.isActive():
            self._last = time.monotonic()
            self._timer.start()

    def enterEvent(self, event):
        super().enterEvent(event)
        self._wake()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._wake()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()
        self._scale, self._speed, self._light, self._ripple, self._enter = 1.0, 0.0, 0.0, None, None

    def _step(self) -> None:
        now = time.monotonic()
        left, self._last = min(0.05, now - self._last), now
        waiting = self._enter is not None and now < self._enter
        goal = 0.84 if self.isDown() else 1.0
        while left > 0 and not waiting:
            dt = min(left, 0.004)
            self._speed += ((goal - self._scale) * 420 - self._speed * 22) * dt
            self._scale += self._speed * dt
            left -= dt
        wanted = 1.0 if self.isDown() else 0.5 if self.underMouse() else 0.0
        self._light += (wanted - self._light) * 0.16
        if self._ripple and now - self._ripple > 0.45:
            self._ripple = None
        if self._enter and now > self._enter + 0.3:
            self._enter = None
        if (abs(goal - self._scale) < 0.002 and abs(self._speed) < 0.02 and abs(wanted - self._light) < 0.01
                and self._ripple is None and self._enter is None):
            self._scale, self._speed, self._light = goal, 0.0, wanted
            self._timer.stop()
        self.update()

    def paintEvent(self, _):
        now = time.monotonic()
        shown = 1.0 if self._enter is None else max(0.0, min(1.0, (now - self._enter) / 0.16))
        if shown <= 0:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        p.setOpacity(shown * (1.0 if self.isEnabled() or self._enter else 0.45))
        w, h = self.width(), self.height()
        disc = {"bare": min(w, h) - 4, "round": 46, "main": 62, "pill": h}[self.kind]
        middle = QPointF(w / 2, disc / 2 + 3 if self.label else h / 2)
        p.save()
        p.translate(middle)
        p.scale(self._scale, self._scale)
        p.setPen(Qt.NoPen)
        half = (w / 2 if self.kind == "pill" else disc / 2) - (1 if self.kind == "pill" else 0)
        box = QRectF(-half, -disc / 2, half * 2, disc)
        if self.kind == "main":
            p.setBrush(WHITE)
        elif self.fill:
            p.setBrush(self.fill.lighter(100 + int(18 * self._light)))
        else:
            p.setBrush(_alpha(WHITE, {"bare": 0.0}.get(self.kind, 0.11) + 0.16 * self._light))
        p.drawRoundedRect(box, disc / 2, disc / 2)
        if self._ripple:
            age = min(1.0, (now - self._ripple) / 0.45)
            grow = 1 - (1 - age) ** 3
            p.setBrush(_alpha(QColor(Qt.black) if self.kind == "main" else WHITE, 0.26 * (1 - age)))
            p.drawRoundedRect(QRectF(-half * grow, -disc / 2 * grow, half * 2 * grow, disc * grow),
                              disc / 2 * grow, disc / 2 * grow)
        if self.draw:
            self.draw(p)
        else:
            font = QFont()
            if self.kind == "pill":
                font.setFamilies(["Segoe UI Variable", "Segoe UI"])
                font.setWeight(QFont.DemiBold)
            else:
                font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
            font.setPixelSize(self.size_)
            p.setFont(font)
            p.setPen(QColor(Qt.black) if self.kind == "main" else WHITE)
            p.drawText(box, Qt.AlignCenter, self.text())
        p.restore()
        if self.label:
            font = QFont("Segoe UI Variable")
            font.setPixelSize(11)
            font.setWeight(QFont.Medium)
            p.setFont(font)
            p.setPen(_alpha(WHITE, 0.62 + 0.38 * self._light))
            p.drawText(QRectF(-10, h - 17, w + 20, 16), Qt.AlignCenter, self.label)
