"""The written conversation inside the island: balloons, and a line to type in."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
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

    def __init__(self, parent: QWidget, wide: int, tall: int, right: int):
        """right: kept free beside the line, for the buttons."""
        super().__init__(parent)
        self.resize(wide, tall)
        self.setStyleSheet(_STYLE)
        self._most = int((wide - 48) * 0.76)
        self.empty = QLabel("Escreva um pedido ou uma pergunta", self, alignment=Qt.AlignCenter)
        self.empty.setStyleSheet("color:rgba(245,245,247,150);font:14px 'Segoe UI Variable Text','Segoe UI'")
        self.empty.setGeometry(24, 16, wide - 48, tall - 80)
        inside = QWidget()
        self._column = QVBoxLayout(inside)
        self._column.setContentsMargins(0, 4, 8, 4)
        self._column.setSpacing(6)
        self._column.addStretch(1)
        self.area = QScrollArea(self, widgetResizable=True, frameShape=QFrame.NoFrame, focusPolicy=Qt.NoFocus)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setWidget(inside)
        self.area.setGeometry(24, 16, wide - 48 - 30, tall - 80)
        bar = self.area.verticalScrollBar()
        bar.rangeChanged.connect(lambda _, end: bar.setValue(end))  # the newest is always seen
        self.line = Line(self, placeholderText="Escreva aqui…", maxLength=4000)
        self.line.setAccessibleName("Mensagem para a ilha")
        self.line.setGeometry(24, tall - 56, wide - 48 - right, 40)
        self.line.returnPressed.connect(self.send)
        self.line.left.connect(self.left)
        self._rows: list[tuple[QWidget, QLabel]] = []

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
