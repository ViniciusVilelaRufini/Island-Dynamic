"""Choose a part of the screen, then what to do with it. The picture stays here until something is chosen."""
from __future__ import annotations

from PySide6.QtCore import QBuffer, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from .texto import _DATA
from .touch import TouchButton

READ, EXPLAIN, TRANSLATE, COPY = "Copiar o texto", "Explicar", "Traduzir", "Copiar a imagem"
NO_TEXT = "SEM TEXTO"
RULES = {
    READ: "Transcreva exatamente o texto que aparece na imagem, no idioma em que está, mantendo as quebras de linha. Responda só com o "
          f"texto. Se não houver nenhum texto, responda apenas {NO_TEXT}." + _DATA.replace("O texto recebido", "O que aparece na imagem"),
    EXPLAIN: "Explique em português do Brasil, em palavras simples e no máximo oito linhas curtas, o que aparece na imagem. Se for um "
             "erro, diga o que ele quer dizer e o que tentar. Não invente nada." + _DATA.replace("O texto recebido", "O que aparece na imagem"),
    TRANSLATE: "Traduza para o português do Brasil o texto que aparece na imagem. Se ele já estiver em português, traduza para o inglês. "
               "Responda só com a tradução." + _DATA.replace("O texto recebido", "O que aparece na imagem")}
SMALLEST, LARGEST = 12, 1568  # pixels; larger pictures would only be made smaller by Claude


def png(image: QImage) -> bytes:
    if max(image.width(), image.height()) > LARGEST:
        image = image.scaled(LARGEST, LARGEST, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    data = QBuffer()
    data.open(QBuffer.WriteOnly)
    image.save(data, "PNG")
    return bytes(data.data())


def picture_of_screen():
    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    return screen.geometry(), screen.grabWindow(0)


class Capture(QWidget):
    """Covers one screen with its own still picture."""
    chosen, closed = Signal(str, QImage), Signal()

    def __init__(self, area, picture: QPixmap):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("Capturar a tela")
        self.setCursor(Qt.CrossCursor)
        self.setGeometry(area)
        self._picture, self._from, self.box = picture, None, QRectF()
        self._bar = QWidget(self)
        self._bar.setCursor(Qt.PointingHandCursor)
        self._bar.paintEvent = self._paint_bar
        x = 8
        for name in (READ, EXPLAIN, TRANSLATE, COPY, "Cancelar"):
            wide = QFontMetrics(QFont("Segoe UI Variable", 11)).horizontalAdvance(name) + 34
            button = TouchButton(name, name, (lambda _=False, name=name: self._choose(name)), "pill", size=14)
            button.setParent(self._bar)
            button.setGeometry(x, 8, wide, 38)
            x += wide + 6
        self._bar.resize(x + 2, 54)
        self._bar.hide()

    def _paint_bar(self, _) -> None:
        p = QPainter(self._bar)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.setBrush(QColor(0, 0, 0, 235))
        p.drawRoundedRect(QRectF(self._bar.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 27, 27)

    def part(self) -> QImage:
        """In the screen's own pixels, not Qt's."""
        k = self._picture.devicePixelRatio()
        image = self._picture.copy(QRectF(self.box.topLeft() * k, self.box.size() * k).toRect()).toImage()
        image.setDevicePixelRatio(1)
        return image

    def _choose(self, name: str) -> None:
        image = self.part() if name in (*RULES, COPY) else None
        self.close()
        if image is not None:
            self.chosen.emit(name, image)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.closed.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def mousePressEvent(self, event):
        if event.button() == Qt.RightButton:
            self.close()
        elif event.button() == Qt.LeftButton:
            self._from, self.box = event.position(), QRectF()
            self._bar.hide()
            self.update()

    def mouseMoveEvent(self, event):
        if self._from is not None:
            self.box = QRectF(self._from, event.position()).normalized() & QRectF(self.rect())
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._from is None:
            return
        self._from = None
        if min(self.box.width(), self.box.height()) < SMALLEST:
            self.box = QRectF()
        else:
            w, h = self._bar.width(), self._bar.height()
            x = max(8, min(self.box.center().x() - w / 2, self.width() - w - 8))
            y = self.box.bottom() + 12
            if y + h > self.height() - 8:  # under it, over it, or inside it
                y = self.box.top() - h - 12 if self.box.top() > h + 20 else self.box.bottom() - h - 12
            self._bar.move(round(x), round(y))
            self._bar.show()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(self.rect(), self._picture)
        dark = QPainterPath()
        dark.addRect(QRectF(self.rect()))
        if not self.box.isEmpty():
            hole = QPainterPath()
            hole.addRoundedRect(self.box, 6, 6)
            dark -= hole
        p.fillPath(dark, QColor(0, 0, 0, 120))
        if not self.box.isEmpty():
            p.setPen(QPen(Qt.white, 1.6))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(self.box, 6, 6)
            return
        font = QFont("Segoe UI Variable")
        font.setPixelSize(17)
        font.setWeight(QFont.DemiBold)
        words = "Arraste para escolher uma parte da tela. Esc para sair."
        wide = QFontMetrics(font).horizontalAdvance(words) + 48
        pill = QRectF((self.width() - wide) / 2, self.height() * 0.12, wide, 46)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 220))
        p.drawRoundedRect(pill, 23, 23)
        p.setFont(font)
        p.setPen(Qt.white)
        p.drawText(pill, Qt.AlignCenter, words)
