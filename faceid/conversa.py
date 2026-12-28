"""The written conversation inside the island: balloons, and a line to type in."""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QScrollArea, QVBoxLayout, QWidget

KEPT = 40  # messages, in memory only
_BALLOON = "QLabel{background:%s;color:#f5f5f7;border-radius:14px;padding:7px 12px;font:14px 'Segoe UI Variable Text','Segoe UI'}"
_STYLE = """
QScrollArea,QScrollArea>QWidget>QWidget{background:transparent;border:0}
QScrollBar:vertical{background:transparent;width:6px;margin:0}
QScrollBar::handle:vertical{background:rgba(255,255,255,60);border-radius:3px;min-height:24px}
QScrollBar::add-line,QScrollBar::sub-line,QScrollBar::add-page,QScrollBar::sub-page{background:transparent;height:0}
QLineEdit{background:#1c1c1e;color:#f5f5f7;border:1px solid rgba(255,255,255,30);border-radius:20px;padding:0 16px;
font:14px 'Segoe UI Variable Text','Segoe UI';selection-background-color:#2f6db5}
QLineEdit:focus{border:1px solid rgba(255,255,255,80)}
"""


class Line(QLineEdit):
    left = Signal()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.left.emit()
        else:
            super().keyPressEvent(event)


class Conversation(QWidget):
    """Only shows and collects text; the island decides what to do with it."""
    asked, left = Signal(str), Signal()

    def __init__(self, parent: QWidget, wide: int, tall: int, right: int, top: int = 16,
                 hint: str = "Escreva um pedido ou uma pergunta"):
        """right: kept free beside the line, for the buttons."""
        super().__init__(parent)
        self.resize(wide, tall)
        self.setStyleSheet(_STYLE)
        self._most = int((wide - 48) * 0.76)
        self.empty = QLabel(hint, self, alignment=Qt.AlignCenter)
        self.empty.setStyleSheet("color:rgba(245,245,247,150);font:14px 'Segoe UI Variable Text','Segoe UI'")
        self.empty.setGeometry(24, top, wide - 48, tall - 64 - top)
        inside = QWidget()
        self._column = QVBoxLayout(inside)
        self._column.setContentsMargins(0, 4, 8, 4)
        self._column.setSpacing(6)
        self._column.addStretch(1)
        self.area = QScrollArea(self, widgetResizable=True, frameShape=QFrame.NoFrame, focusPolicy=Qt.NoFocus)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setWidget(inside)
        self.area.setGeometry(24, top, wide - 48 - (30 if top < 40 else 0), tall - 64 - top)
        bar = self.area.verticalScrollBar()
        bar.rangeChanged.connect(lambda _, end: bar.setValue(end))  # the newest is always seen
        self.line = Line(self, placeholderText="Escreva aqui…", maxLength=4000)
        self.line.setAccessibleName("Mensagem para a ilha")
        self.line.setGeometry(24, tall - 56, wide - 48 - right, 40)
        self.line.returnPressed.connect(self.send)
        self.line.left.connect(self.left)
        self._rows: list[tuple[QWidget, QLabel]] = []

    def clear(self) -> None:
        for row, _ in self._rows:
            self._column.removeWidget(row)
            row.deleteLater()
        self._rows = []
        self.empty.show()

    def send(self) -> None:
        if text := self.line.text().strip():
            self.asked.emit(text)

    def add(self, text: str, mine: bool) -> QLabel:
        balloon = QLabel(textFormat=Qt.PlainText, wordWrap=True, textInteractionFlags=Qt.TextSelectableByMouse)
        balloon.setCursor(Qt.IBeamCursor)
        balloon.setStyleSheet(_BALLOON % ("#2f6db5" if mine else "#2c2c2e"))
        row = QWidget()
        line = QHBoxLayout(row)
        line.setContentsMargins(0, 0, 0, 0)
        line.addWidget(balloon)
        line.insertStretch(0 if mine else 1, 1)
        self._column.addWidget(row)
        self._rows.append((row, balloon))
        while len(self._rows) > KEPT:
            old, _ = self._rows.pop(0)
            self._column.removeWidget(old)
            old.deleteLater()
        self.empty.hide()
        self.write(balloon, text)
        return balloon

    def write(self, balloon: QLabel, text: str) -> None:
        """A balloon is as wide as its text, up to a limit; then it grows down."""
        balloon.setText(text)
        balloon.ensurePolished()
        lines = max((balloon.fontMetrics().horizontalAdvance(row) for row in text.split("\n")), default=0)
        wide = min(self._most, lines + 40)
        balloon.setFixedWidth(wide)
        balloon.setFixedHeight(balloon.heightForWidth(wide))
        QTimer.singleShot(0, self._to_end)

    def _to_end(self) -> None:
        bar = self.area.verticalScrollBar()
        bar.setValue(bar.maximum())

    def texts(self) -> list[str]:
        return [b.text() for _, b in self._rows]


def paint_person(p: QPainter, who: str, photo: QImage | None, box: QRectF) -> None:
    """The picture, or the first letter on a colour of that person's own."""
    p.save()
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    if photo:
        shape = QPainterPath()
        shape.addEllipse(box)
        p.setClipPath(shape, Qt.IntersectClip)
        p.drawImage(box, photo)
    else:
        p.setPen(Qt.NoPen)
        p.setBrush(QColor.fromHsv(sum(map(ord, who)) * 47 % 360, 110, 150))
        p.drawEllipse(box)
        font = QFont("Segoe UI Variable")
        font.setPixelSize(max(6, round(box.width() * 0.42)))
        font.setWeight(QFont.DemiBold)
        p.setFont(font)
        p.setPen(Qt.white)
        p.drawText(box, Qt.AlignCenter, next((c for c in who if c.isalnum()), "?").upper())
    p.restore()


class People(QWidget):
    """Who wrote, the latest first."""
    chosen = Signal(str)
    ROW = 48

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.rows: list[tuple[str, str, str, int]] = []  # name, last text, time, unread
        self.photos: dict[str, QImage] = {}
        self.now, self._first, self._over = "", 0, None

    def fill(self, rows, now: str) -> None:
        self.rows, self.now = list(rows), now
        self._first = max(0, min(self._first, len(self.rows) - self.height() // self.ROW))
        self.update()

    def _at(self, y: float) -> int | None:
        n = int(y // self.ROW) + self._first
        return n if 0 <= n < len(self.rows) else None

    def wheelEvent(self, event):
        step = -1 if event.angleDelta().y() > 0 else 1
        self._first = max(0, min(self._first + step, len(self.rows) - self.height() // self.ROW))
        self.update()
        event.accept()

    def mouseMoveEvent(self, event):
        self._over = self._at(event.position().y())
        self.update()

    def leaveEvent(self, _):
        self._over = None
        self.update()

    def mousePressEvent(self, event):
        event.accept()  # does not drag the island

    def mouseReleaseEvent(self, event):
        n = self._at(event.position().y())
        if event.button() == Qt.LeftButton and n is not None:
            self.chosen.emit(self.rows[n][0])

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for place, (who, text, when, unread) in enumerate(self.rows[self._first:self._first + self.height() // self.ROW]):
            y, wide = place * self.ROW, self.width()
            if who == self.now or place + self._first == self._over:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 34 if who == self.now else 18))
                p.drawRoundedRect(QRectF(0, y + 1, wide, self.ROW - 2), 14, 14)
            paint_person(p, who, self.photos.get(who), QRectF(7, y + 7, 34, 34))
            for words, size, weight, alpha, top, width in ((who, 13, QFont.DemiBold, 255, 6, wide - 92), (text, 12, QFont.Normal, 160, 24, wide - 78)):
                font = QFont("Segoe UI Variable")
                font.setPixelSize(size)
                font.setWeight(weight)
                p.setFont(font)
                p.setPen(QColor(245, 245, 247, alpha))
                p.drawText(QRectF(49, y + top, width, 18), Qt.AlignLeft | Qt.AlignVCenter,
                           QFontMetrics(font).elidedText(" ".join(words.split()), Qt.ElideRight, width))
            p.setPen(QColor(245, 245, 247, 130))
            font.setPixelSize(11)
            p.setFont(font)
            p.drawText(QRectF(wide - 46, y + 6, 38, 18), Qt.AlignRight | Qt.AlignVCenter, when)
            if unread:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#25d366"))
                p.drawEllipse(QPointF(wide - 17, y + 34), 8, 8)
                p.setPen(Qt.black)
                font.setWeight(QFont.DemiBold)
                p.setFont(font)
                p.drawText(QRectF(wide - 27, y + 25, 20, 18), Qt.AlignCenter, str(min(unread, 9)))


class Tunes(People):
    """Playlists or songs, with their covers: (identifier, name, about, cover, time)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.empty, self.plays = "", True  # what a click does: play, or something else
        self.symbols: dict[str, str] = {}

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        font = QFont("Segoe UI Variable")

        def write(box: QRectF, words: str, size: int, alpha: int, weight=QFont.Normal, flags=Qt.AlignLeft | Qt.AlignVCenter) -> None:
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(245, 245, 247, alpha))
            p.drawText(box, flags, QFontMetrics(font).elidedText(" ".join(words.split()), Qt.ElideRight, int(box.width())))

        if not self.rows:
            write(QRectF(self.rect()), self.empty, 13, 130, flags=Qt.AlignCenter)
        for place, (key, name, about, cover, length) in enumerate(self.rows[self._first:self._first + self.height() // self.ROW]):
            y, wide, over = place * self.ROW, self.width(), place + self._first == self._over
            if key == self.now or over:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 34 if key == self.now else 18))
                p.drawRoundedRect(QRectF(0, y + 1, wide, self.ROW - 2), 14, 14)
            box = QRectF(7, y + 6, 36, 36)
            p.save()
            shape = QPainterPath()
            shape.addRoundedRect(box, 4, 4)
            p.setClipPath(shape, Qt.IntersectClip)
            p.fillRect(box, QColor("#2c2c2e"))
            if cover in self.photos:
                p.drawImage(box, self.photos[cover])
            p.restore()
            if cover not in self.photos:
                write(box, self.symbols.get(cover, "♪"), 17, 150, flags=Qt.AlignCenter)
            room = wide - 60 - (44 if length else 0)
            write(QRectF(53, y + 6, room, 18), name, 13, 255, QFont.DemiBold)
            write(QRectF(53, y + 24, room, 18), about, 12, 160)
            if over and self.plays:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor("#f5f5f7"))
                x, middle = wide - 24, y + self.ROW / 2
                p.drawPolygon([QPointF(x, middle - 7), QPointF(x + 12, middle), QPointF(x, middle + 7)])
            elif length:
                write(QRectF(wide - 52, y + 6, 42, 36), length, 12, 130, flags=Qt.AlignRight | Qt.AlignVCenter)
