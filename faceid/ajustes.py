"""The settings window: everything that can be changed or used, in one place. Right-click the island to open it."""
from __future__ import annotations

import os
import webbrowser

from PySide6.QtCore import QEasingCurve, QEvent, QPointF, QPropertyAnimation, QRectF, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget

from . import atualizar, botoes, plugins, resumo, speech, temas, texto
from . import system_controls as controls
from .contas import Accounts
from .touch import TouchButton

HOME_PAGE = "https://github.com/ViniciusVilelaRufini/Island-Dynamic"
WHITE, GREY = QColor("#f5f5f7"), QColor(245, 245, 247, 150)
BACK, SIDE, CARD = QColor("#141416"), QColor("#1c1c1f"), QColor("#232326")
BLUE, GREEN, RED = QColor("#0a84ff"), QColor("#32d74b"), QColor("#ff5f57")
WIDTH, HEIGHT, LEFT = 900, 640, 224
INSIDE = WIDTH - LEFT - 64  # width of the cards
# key, name, symbol (Segoe Fluent Icons), colour of its tile
PAGES = (("aparencia", "Aparência", "\ue790", "#bf5af2"), ("botoes", "Botões", "\uf0e2", "#0a84ff"), ("voz", "Voz", "\ue720", "#ff375f"),
         ("foco", "Foco e avisos", "\ue708", "#5e5ce6"), ("plugins", "Plugins", "\uea86", "#ff9f0a"), ("contas", "Contas", "\ue77b", "#30b158"),
         ("ferramentas", "Ferramentas", "\uec7a", "#64b5ff"),
         ("acoes", "Ações rápidas", "\ue945", "#ffb800"), ("sobre", "Sobre", "\ue946", "#8e8e93"))
_VOICES = {"Dora": "A mais natural. Funciona sem internet", "Maria": "A voz feminina do Windows", "Daniel": "A voz masculina do Windows"}
_SCROLL = """QScrollArea, QScrollArea > QWidget > QWidget {background: transparent; border: none}
QScrollBar:vertical {width: 8px; background: transparent; margin: 4px 0}
QScrollBar::handle:vertical {background: rgba(255,255,255,50); border-radius: 4px; min-height: 40px}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {height: 0; background: transparent}"""


def _font(size: int, weight=QFont.Normal, symbols: bool = False) -> QFont:
    font = QFont()
    font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"] if symbols else ["Segoe UI Variable", "Segoe UI"])
    font.setPixelSize(size)
    font.setWeight(weight)
    return font


def _tile(p: QPainter, box: QRectF, symbol: str, color: str) -> None:
    shade = QLinearGradient(box.topLeft(), box.bottomLeft())
    shade.setColorAt(0, QColor(color).lighter(116))
    shade.setColorAt(1, QColor(color))
    p.setPen(Qt.NoPen)
    p.setBrush(shade)
    p.drawRoundedRect(box, box.width() * 0.27, box.width() * 0.27)
    p.setPen(Qt.white)
    p.setFont(_font(round(box.width() * 0.56), symbols=True))
    p.drawText(box, Qt.AlignCenter, symbol)


def _painter(widget: QWidget) -> QPainter:
    p = QPainter(widget)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
    return p


def label(text: str, size: int = 13, color: QColor = GREY, weight=QFont.Normal) -> QLabel:
    made = QLabel(text, wordWrap=True)
    made.setFont(_font(size, weight))
    made.setStyleSheet(f"color: rgba({color.red()},{color.green()},{color.blue()},{color.alpha()}); background: transparent")
    return made


def pill(text: str, action, wide: int = 0) -> TouchButton:
    made = TouchButton(text, text, lambda: action(), "pill", size=13)
    made.setFixedSize(wide or made.fontMetrics().horizontalAdvance(text) + 40, 34)
    made.setCursor(Qt.PointingHandCursor)
    return made


class Switch(QPushButton):
    """On or off, as on a phone."""

    def __init__(self, name: str, on: bool, change):
        super().__init__(checkable=True, checked=on)
        self.setAccessibleName(name)
        self.setFixedSize(46, 28)
        self.setCursor(Qt.PointingHandCursor)
        self._at = 1.0 if on else 0.0
        self._move = QVariantAnimation(self, duration=180, easingCurve=QEasingCurve.OutCubic)
        self._move.valueChanged.connect(self._moved)
        self.toggled.connect(self._slide)
        self.toggled.connect(change)

    def _slide(self, on: bool) -> None:
        self._move.stop()
        self._move.setStartValue(self._at)
        self._move.setEndValue(1.0 if on else 0.0)
        self._move.start()

    def _moved(self, value: float) -> None:
        self._at = value
        self.update()

    def paintEvent(self, _):
        p, off = _painter(self), QColor("#48484c")
        mix = [round(a + (b - a) * self._at) for a, b in zip(off.getRgb()[:3], GREEN.getRgb()[:3])]
        p.setPen(QPen(WHITE, 1.4) if self.hasFocus() else Qt.NoPen)
        p.setBrush(QColor(*mix))
        p.drawRoundedRect(QRectF(1, 1, 44, 26), 13, 13)
        p.setPen(Qt.NoPen)
        p.setBrush(Qt.white)
        p.drawEllipse(QPointF(14 + 18 * self._at, 14), 11, 11)


class Row(QWidget):
    """One line of a card: a name, what it is, and what can be done with it."""

    def __init__(self, title: str, about: str = "", *things: QWidget, action=None, mark: bool | None = None, symbol: str = "", color: str = ""):
        super().__init__()
        self.title, self.about, self._action, self.mark, self._symbol, self._color = title, about, action, mark, symbol, color
        self._light, self._things = False, things
        self.setFixedHeight(60 if about else 50)
        line = QHBoxLayout(self)
        line.setContentsMargins(16, 0, 14, 0)
        line.setSpacing(8)
        line.addStretch()
        for thing in things:
            line.addWidget(thing)
        self.setAccessibleName(title)
        if action:
            self.setCursor(Qt.PointingHandCursor)

    def enterEvent(self, _):
        self._light = bool(self._action)
        self.update()

    def leaveEvent(self, _):
        self._light = False
        self.update()

    def mousePressEvent(self, event):
        event.setAccepted(bool(self._action))

    def mouseReleaseEvent(self, event):
        if self._action and event.button() == Qt.LeftButton and self.rect().contains(event.position().toPoint()):
            self._action()

    def paintEvent(self, _):
        p = _painter(self)
        if self._light:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(QRectF(self.rect()).adjusted(4, 3, -4, -3), 10, 10)
        left = 16
        if self._symbol:
            _tile(p, QRectF(left, self.height() / 2 - 15, 30, 30), self._symbol, self._color)
            left += 44
        room = (self._things[0].x() if self._things else self.width() - 40) - left - 8

        def write(y: float, words: str, size: int, color: QColor, weight=QFont.Normal) -> None:
            p.setFont(_font(size, weight))
            p.setPen(color)
            p.drawText(QRectF(left, y, room, 20), Qt.AlignLeft | Qt.AlignVCenter, p.fontMetrics().elidedText(words, Qt.ElideRight, room))
        write(11 if self.about else self.height() / 2 - 10, self.title, 14, WHITE, QFont.Medium)
        if self.about:
            write(31, self.about, 12, GREY)
        if self.mark or self.mark is None and self._action and not self._things:
            p.setFont(_font(17 if self.mark else 11, symbols=True))
            p.setPen(BLUE if self.mark else QColor(245, 245, 247, 90))
            p.drawText(QRectF(self.width() - 40, 0, 24, self.height()), Qt.AlignCenter, "\ue73e" if self.mark else "\ue76c")


class Card(QWidget):
    def __init__(self, *rows: QWidget):
        super().__init__()
        self._rows = rows
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        for row in rows:
            column.addWidget(row)

    def paintEvent(self, _):
        p = _painter(self)
        p.setPen(Qt.NoPen)
        p.setBrush(CARD)
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        p.setPen(QColor(255, 255, 255, 20))
        for row in self._rows[1:]:
            p.drawLine(QPointF(16, row.y()), QPointF(self.width() - 16, row.y()))


class Colors(QWidget):
    """The island as it looks now, and the colours to choose from."""
    STEP = 74

    def __init__(self, island, again):
        super().__init__()
        self._island, self._again, self._over = island, again, None
        self.setFixedHeight(246)
        self.setMouseTracking(True)
        self.names = [*temas.THEMES, "Outra"]

    def spot(self, n: int) -> QPointF:
        return QPointF(self.width() / 2 + (n - (len(self.names) - 1) / 2) * self.STEP, 184)

    def _at(self, position) -> int | None:
        return next((n for n in range(len(self.names)) if (position - self.spot(n)).manhattanLength() < 40), None)

    def mouseMoveEvent(self, event):
        self._over = self._at(event.position())
        self.setCursor(Qt.ArrowCursor if self._over is None else Qt.PointingHandCursor)
        self.update()

    def leaveEvent(self, _):
        self._over = None
        self.update()

    def mousePressEvent(self, event):
        event.setAccepted(self._at(event.position()) is not None)

    def mouseReleaseEvent(self, event):
        n = self._at(event.position())
        if n is None or event.button() != Qt.LeftButton:
            return
        name = self.names[n]
        self._island._set_theme(QColor(temas.THEMES[name])) if name in temas.THEMES else self._island._pick_theme()
        self._again()

    def paintEvent(self, _):
        p, skin = _painter(self), self._island._skin
        p.setPen(Qt.NoPen)
        p.setBrush(CARD)
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        picture = QRectF(16, 16, self.width() - 32, 124)
        sky = QLinearGradient(picture.topLeft(), picture.bottomRight())
        for at, color in ((0, "#16324f"), (0.55, "#3f6c8f"), (1, "#c98b6b")):
            sky.setColorAt(at, QColor(color))
        p.setBrush(sky)
        p.drawRoundedRect(picture, 12, 12)
        p.setPen(QPen(QColor(255, 255, 255, 90), 1.2))
        p.setBrush(skin)
        middle = self.width() / 2
        p.drawRoundedRect(QRectF(middle - 130, 38, 260, 80), 30, 30)
        p.setPen(WHITE)
        p.setFont(_font(26, QFont.Light))
        p.drawText(QRectF(middle - 118, 38, 100, 80), Qt.AlignCenter, "10:09")
        for n, symbol in enumerate(("\ue916", "\ue720", "\ue787")):
            main = n == 1
            p.setPen(Qt.NoPen)
            p.setBrush(WHITE if main else QColor(255, 255, 255, 34))
            centre = QPointF(middle + 12 + n * 42, 78)
            p.drawEllipse(centre, 19 if main else 15, 19 if main else 15)
            p.setPen(Qt.black if main else WHITE)
            p.setFont(_font(15 if main else 13, symbols=True))
            p.drawText(QRectF(centre.x() - 15, centre.y() - 15, 30, 30), Qt.AlignCenter, symbol)
        own = skin.name() not in {temas.readable(QColor(c)).name() for c in temas.THEMES.values()}
        for n, name in enumerate(self.names):
            at, color = self.spot(n), temas.THEMES.get(name)
            used = own if color is None else skin.name() == temas.readable(QColor(color)).name()
            if used:
                p.setPen(QPen(BLUE, 2.4))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(at, 21, 21)
            radius = 17 if n != self._over or used else 18.5
            p.setPen(QPen(QColor(255, 255, 255, 80), 1))
            if color:
                p.setBrush(QColor(color))
            else:
                wheel = QLinearGradient(at.x() - 17, at.y() - 17, at.x() + 17, at.y() + 17)
                for place, c in ((0, "#ff453a"), (0.35, "#ffd60a"), (0.65, "#32d74b"), (1, "#0a84ff")):
                    wheel.setColorAt(place, QColor(c))
                p.setBrush(skin if own else wheel)
            p.drawEllipse(at, radius, radius)
            p.setPen(WHITE if used else GREY)
            p.setFont(_font(11))
            p.drawText(QRectF(at.x() - 37, at.y() + 25, 74, 18), Qt.AlignCenter, name)


class Places(QWidget):
    """A small screen: click where the island should live."""

    def __init__(self, island, places):
        super().__init__()
        self._island, self.places, self._over = island, places, None
        self.setFixedHeight(168)
        self.setMouseTracking(True)

    def screen_box(self) -> QRectF:
        return QRectF(self.width() / 2 - 124, 16, 248, 136)

    def spot(self, n: int) -> QRectF:
        box, (_, x, y) = self.screen_box().adjusted(9, 8, -9, -8), self.places[n]
        return QRectF(box.x() + (box.width() - 62) * x, box.y() + (box.height() - 16) * y, 62, 16)

    def _at(self, position) -> int | None:
        return next((n for n in range(len(self.places)) if self.spot(n).adjusted(-8, -14, 8, 14).contains(position)), None)

    def mouseMoveEvent(self, event):
        self._over = self._at(event.position())
        self.setCursor(Qt.ArrowCursor if self._over is None else Qt.PointingHandCursor)
        self.setToolTip("" if self._over is None else self.places[self._over][0])
        self.update()

    def leaveEvent(self, _):
        self._over = None
        self.update()

    def mousePressEvent(self, event):
        event.setAccepted(self._at(event.position()) is not None)

    def mouseReleaseEvent(self, event):
        n = self._at(event.position())
        if n is not None and event.button() == Qt.LeftButton:
            self._island.move_to(*self.places[n][1:])
            self.update()

    def paintEvent(self, _):
        p, box = _painter(self), self.screen_box()
        p.setPen(Qt.NoPen)
        p.setBrush(CARD)
        p.drawRoundedRect(QRectF(self.rect()), 16, 16)
        sky = QLinearGradient(box.topLeft(), box.bottomRight())
        sky.setColorAt(0, QColor("#24435f"))
        sky.setColorAt(1, QColor("#4b6d86"))
        p.setPen(QPen(QColor(255, 255, 255, 60), 1.2))
        p.setBrush(sky)
        p.drawRoundedRect(box, 12, 12)
        home = self._island._home
        for n, (_, x, y) in enumerate(self.places):
            here = abs(home.x() - x) < 0.02 and abs(home.y() - y) < 0.02
            p.setPen(QPen(BLUE, 2) if here else QPen(QColor(255, 255, 255, 110 if n == self._over else 60), 1, Qt.DashLine))
            p.setBrush(self._island._skin if here else QColor(255, 255, 255, 40 if n == self._over else 16))
            p.drawRoundedRect(self.spot(n), 8, 8)


class Sidebar(QWidget):
    chosen = Signal(str)
    TOP, STEP = 64, 42

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.now, self._over = PAGES[0][0], None
        self._y = QVariantAnimation(self, duration=220, easingCurve=QEasingCurve.OutCubic, valueChanged=lambda _: self.update())
        self._y.setStartValue(0.0)
        self._y.setEndValue(0.0)

    def select(self, key: str) -> None:
        place = float([k for k, *_ in PAGES].index(key))
        self._y.stop()
        self._y.setStartValue(float(self._y.currentValue() or 0.0))
        self._y.setEndValue(place)
        self._y.start()
        self.now = key

    def _at(self, position) -> str | None:
        n = int((position.y() - self.TOP) // self.STEP)
        return PAGES[n][0] if 0 <= n < len(PAGES) and 10 < position.x() < self.width() - 10 else None

    def mouseMoveEvent(self, event):
        self._over = self._at(event.position())
        self.setCursor(Qt.PointingHandCursor if self._over else Qt.ArrowCursor)
        self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, _):
        self._over = None
        self.update()

    def mousePressEvent(self, event):
        event.setAccepted(bool(self._at(event.position())))  # elsewhere it drags the window

    def mouseReleaseEvent(self, event):
        key = self._at(event.position())
        if key and event.button() == Qt.LeftButton:
            self.chosen.emit(key)
        else:
            event.ignore()

    def paintEvent(self, _):
        p = _painter(self)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 30))
        p.drawRoundedRect(QRectF(12, self.TOP + self.STEP * float(self._y.currentValue() or 0.0) + 2, self.width() - 24, self.STEP - 4), 10, 10)
        for n, (key, name, symbol, color) in enumerate(PAGES):
            y = self.TOP + self.STEP * n
            if key == self._over and key != self.now:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(255, 255, 255, 12))
                p.drawRoundedRect(QRectF(12, y + 2, self.width() - 24, self.STEP - 4), 10, 10)
            _tile(p, QRectF(22, y + 8, 26, 26), symbol, color)
            p.setFont(_font(14, QFont.DemiBold if key == self.now else QFont.Normal))
            p.setPen(WHITE)
            p.drawText(QRectF(60, y, self.width() - 80, self.STEP), Qt.AlignLeft | Qt.AlignVCenter, name)


class CloseDot(QPushButton):
    def __init__(self, action):
        super().__init__(clicked=lambda: action())
        self.setAccessibleName("Fechar")
        self.setToolTip("Fechar")
        self.setFixedSize(24, 24)

    def paintEvent(self, _):
        p = _painter(self)
        p.setPen(Qt.NoPen)
        p.setBrush(RED)
        p.drawEllipse(QPointF(12, 12), 7, 7)
        if self.underMouse() or self.hasFocus():
            p.setPen(QPen(QColor(90, 0, 0), 1.5))
            p.drawLine(QPointF(9.4, 9.4), QPointF(14.6, 14.6))
            p.drawLine(QPointF(14.6, 9.4), QPointF(9.4, 14.6))


class Settings(QWidget):
    """island: the DesktopIsland it changes. Pages are made when opened, so they always show how things are now."""

    def __init__(self, island, places):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Ajustes da ilha")
        self._island, self._places, self._drag = island, places, None
        self._plugins_seen: list = []
        self._update_row: Row | None = None
        if island.updates:
            island.updates.changed.connect(self._update_changed)
        self.window_before = 0  # the program in use when it was opened, for the selected text
        self.side = Sidebar(self)
        self.side.chosen.connect(self.open_page)
        self._dot = CloseDot(self.close)
        self._dot.setParent(self)
        self._dot.move(20, 20)
        self._stack = QStackedWidget(self)
        self._shown: dict[str, QWidget] = {}
        self.editor = botoes.Editor(None, island._draw_button)
        self.editor.setFixedSize(INSIDE, botoes.Editor.HEIGHT)
        self.editor.changed.connect(island._buttons_changed)
        self.editor.link_removed.connect(island._remove_link)
        self.accounts = Accounts(island.ask_discord, island.ask_calendar, island._discord.known if island._discord else lambda: False,
                                 island.ask_gmail, island.ask_spotify, wide=INSIDE,
                                 messages=lambda: (island.hearing, island.heard_at))
        self._fade = QPropertyAnimation(self, b"windowOpacity", self, duration=170)
        self.resize(WIDTH, HEIGHT)

    # ---- the window ----
    def open(self, page: str = "", window: int = 0) -> None:
        if window and window != int(self.winId()):
            self.window_before = window
        area = (self._island.screen() or QGuiApplication.primaryScreen()).availableGeometry()
        self.resize(WIDTH, min(HEIGHT, area.height() - 24))
        if not self.isVisible():
            self.move(area.center() - self.rect().center())
            self.setWindowOpacity(0.0)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        self.open_page(page or self.side.now)
        self.show()
        self.raise_()
        self.activateWindow()

    def resizeEvent(self, _):
        self.side.setGeometry(0, 0, LEFT, self.height())
        self._stack.setGeometry(LEFT, 0, self.width() - LEFT, self.height())

    def open_page(self, key: str) -> None:
        self.side.select(key)
        old = self._shown.pop(key, None) if key not in ("botoes", "contas") else None  # these two keep themselves up to date
        if key not in self._shown:
            column = QWidget()
            lines = QVBoxLayout(column)
            lines.setContentsMargins(32, 28, 32, 24)
            lines.setSpacing(10)
            lines.addWidget(label(next(name for k, name, *_ in PAGES if k == key), 24, WHITE, QFont.Bold))
            for thing in getattr(self, "_" + key)():
                lines.addSpacing(thing) if isinstance(thing, int) else lines.addLayout(thing) if isinstance(thing, QHBoxLayout) else lines.addWidget(thing)
            lines.addStretch()
            area = QScrollArea(widgetResizable=True, horizontalScrollBarPolicy=Qt.ScrollBarAlwaysOff)
            area.setStyleSheet(_SCROLL)
            area.viewport().setAutoFillBackground(False)
            area.setWidget(column)
            column.setAutoFillBackground(False)
            self._shown[key] = area
            self._stack.addWidget(area)
        if key == "botoes":
            self._island._fill_editor()
        elif key == "contas":
            self.accounts.check()
        self._stack.setCurrentWidget(self._shown[key])
        if old:
            self._stack.removeWidget(old)
            old.deleteLater()

    def _again(self) -> None:
        """What was just changed may show in the page: draw it anew after the click has ended."""
        QTimer.singleShot(0, lambda: self.open_page(self.side.now))

    def _leave(self, action) -> None:
        """For what happens in the island itself."""
        self.close()
        action()

    def event(self, event):
        if event.type() == QEvent.WindowActivate and self.side.now == "plugins" and self.isVisible():
            if plugins.found() != self._plugins_seen:  # only then: a new page would lose the click that brought the window
                self._again()
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def paintEvent(self, _):
        p = _painter(self)
        whole = QPainterPath()
        whole.addRoundedRect(QRectF(self.rect()).adjusted(0.6, 0.6, -0.6, -0.6), 22, 22)
        p.fillPath(whole, BACK)
        p.save()
        p.setClipPath(whole)
        p.fillRect(QRectF(0, 0, LEFT, self.height()), SIDE)
        p.restore()
        p.setPen(QPen(QColor(255, 255, 255, 44), 1.2))
        p.drawPath(whole)
        p.setPen(QColor(0, 0, 0, 120))
        p.drawLine(QPointF(LEFT, 1), QPointF(LEFT, self.height() - 1))

    # ---- the pages: each gives the widgets, or free space, from top to bottom ----
    @staticmethod
    def _line(*things: QWidget) -> QHBoxLayout:
        line = QHBoxLayout()
        line.setSpacing(8)
        for thing in things:
            line.addWidget(thing)
        line.addStretch()
        return line

    def _aparencia(self):
        yield label("Cor da ilha")
        yield Colors(self._island, lambda: self._shown["aparencia"].widget().update())
        yield 8
        yield label("Lugar na tela. Você também pode arrastar a ilha com o mouse.")
        yield Places(self._island, self._places)

    def _botoes(self):
        yield self.editor
        yield self._line(pill("Adicionar programa", self._island._add_program), pill("Adicionar site", self._island._add_site),
                         pill("Voltar ao padrão", lambda: self._island._buttons_changed(list(botoes.DEFAULT), True)))

    def _voz(self):
        now = speech.chosen()

        def choose(name: str | None) -> None:
            self._island._choose_voice(name)
            self._again()
        yield label("Quem fala com você. Clique para ouvir.")
        yield Card(*(Row(name, _VOICES[name], action=lambda name=name: choose(name), mark=name == now) for name in speech.VOICES),
                   Row("Sem voz", "As respostas aparecem só escritas", action=lambda: choose(None), mark=now is None))
        yield 8
        yield Card(Row("Falar com Ctrl + Windows", "Aperte as duas teclas para falar com a ilha",
                       Switch("Falar com Ctrl + Windows", self._island.shortcut_on(), self._island.use_shortcut)))

    def _foco(self):
        yield label("No modo foco, a ilha guarda os avisos dela e mostra no fim. Os avisos do próprio Windows continuam.")
        choices = [pill(f"{m} min", lambda m=m: self._leave(lambda: self._island.start_focus(m * 60)), 72) for m in (25, 50, 90)]
        if self._island._focus:
            choices = [pill("Encerrar", lambda: self._leave(lambda: self._island.start_focus(0)))]
        yield Card(Row("Modo foco", "Ligado agora" if self._island._focus else "Escolha quanto tempo", *choices, symbol="\ue708", color="#5e5ce6"))
        yield 8
        yield Card(Row("Bom dia com o resumo", "De manhã, um aviso com o que importa no seu dia",
                       Switch("Bom dia com o resumo", not resumo.OFF.exists(),
                              lambda on: resumo.OFF.unlink(missing_ok=True) if on else resumo.OFF.touch()), symbol="\ue706", color="#ff9f0a"))

    def _plugins(self):
        yield label("Funções extras feitas por você ou por outras pessoas. Um plugin pode fazer tudo o que você faz no PC, "
                    "então só permita os de quem você confia.")
        found = self._plugins_seen = plugins.found()
        if found:
            yield Card(*(Row(plugin.name, "Permitido" if plugin.allowed else "Vai pedir a sua permissão",
                             pill("Usar", lambda plugin=plugin: self._leave(lambda: self._island.run_plugin(plugin)), 72),
                             symbol="\uea86", color="#ff9f0a") for plugin in found))
        else:
            yield Card(Row("Nenhum plugin ainda", "Coloque um arquivo na pasta e ele aparece aqui"))
        yield self._line(pill("Abrir a pasta", lambda: os.startfile(plugins.folder())),
                         pill("Como criar um", lambda: webbrowser.open(HOME_PAGE + "#criar-um-plugin")))

    def _contas(self):
        yield self.accounts

    def _ferramentas(self):
        do = lambda action: lambda: self._leave(action)
        yield label("Elas também ficam no botão ••• do menu da ilha.")
        yield Card(Row("Capturar parte da tela", "Copia o texto, explica ou traduz o que você marcar", action=do(self._island.capture), symbol="\uf407", color="#ff375f"),
                   Row("Bandeja de arquivos", "Arraste arquivos até a ilha e pegue depois", action=do(lambda: self._island.go("tray")), symbol="\uf12b", color="#0a84ff"),
                   Row("Meu PC", "Processador, memória, disco, bateria e aparelhos Bluetooth", action=do(lambda: self._island.go("pc")), symbol="\ue9d9", color="#30b158"),
                   Row("Copiados há pouco", "Fica só na memória e some quando a ilha fecha", Switch("Guardar o histórico do que copio", self._island.copies.on, self._island.use_copies),
                       action=do(lambda: self._island.go("copies")), symbol="\ue81c", color="#5e5ce6"))

    def _acoes(self):
        do = lambda action: lambda: self._leave(action)
        rows = [Row("Resumo do dia", "Compromissos, mensagens e e-mails que pedem atenção", action=do(self._island.day_summary), symbol="\ue706", color="#ff9f0a"),
                Row("Conversas do WhatsApp", "As mensagens que chegaram com a ilha aberta", action=do(self._island.open_chats), symbol="\ue8bd", color="#30b158"),
                Row("Spotify", "Suas playlists e as próximas músicas", action=do(self._island.open_spotify), symbol="\ue8d6", color="#1db954")]
        if self._island._latest:
            rows.append(Row("Responder a última mensagem", self._island._latest.who, action=do(lambda: self._island.open_letter(self._island._latest)),
                            symbol="\ue8ca", color="#0a84ff"))
        yield Card(*rows)
        yield 8
        yield label("Texto selecionado: marque um texto em outro programa, abra os Ajustes e escolha.")
        yield Card(*(Row(action, action=lambda action=action: self._use_text(action), symbol="\ue8d2", color="#0a84ff") for action in texto.ACTIONS))

    def _use_text(self, action: str) -> None:
        window = self.window_before
        if window:
            controls.bring_back(window)  # while this window still may give the turn to another
        self.close()
        QTimer.singleShot(200, lambda: self._island.use_text(action, window))

    def _update_words(self) -> str:
        u = self._island.updates
        return {"looking": "Procurando…", "latest": "Você já tem a versão mais nova", "downloading": f"Baixando… {u.part:.0%}",
                "new": f"A versão {u.release.version} está pronta para baixar" if u.release else "",
                "opening": "Abrindo o instalador. A ilha fecha e volta sozinha",
                "failed": "Não deu certo. Confira a internet e tente de novo"}.get(u.state, "Veja se saiu uma versão nova")

    def _update_changed(self) -> None:
        if not self.isVisible() or self.side.now != "sobre":
            return
        if self._island.updates.state == "downloading" and self._island.updates.part and self._update_row:
            self._update_row.about = self._update_words()  # only the number changes
            self._update_row.update()
        else:
            self._again()

    def _update_card(self) -> Card:
        u = self._island.updates
        buttons = []
        if u.state not in ("looking", "downloading", "opening"):
            buttons = [pill("Atualizar", u.update, 100) if u.release else pill("Procurar", u.ask, 100)]
            if u.release:
                buttons[0].fill = BLUE
        self._update_row = Row(f"Versão {atualizar.VERSION}", self._update_words(), *buttons, symbol="\ue895", color="#30b158")
        return Card(self._update_row, Row("Avisar quando sair versão nova", "Procura duas vezes por dia na página do projeto",
                                          Switch("Avisar quando sair versão nova", not atualizar.OFF.exists(),
                                                 lambda on: atualizar.OFF.unlink(missing_ok=True) if on else atualizar.OFF.touch()),
                                          symbol="\uea8f", color="#ff375f"))

    def _sobre(self):
        if self._island.updates:
            yield self._update_card()
            yield 8
        yield Card(Row("Testar o rosto", "Liga a webcam e confere se reconhece você", action=lambda: self._leave(self._island.test_face), symbol="\ue722", color="#0a84ff"),
                   Row("Página do projeto", "Novidades, ajuda e o instalador", action=lambda: webbrowser.open(HOME_PAGE), symbol="\ue774", color="#8e8e93"))
        yield 8
        yield Card(Row("Fechar a ilha", "Para abrir de novo, use o ícone Ilha", action=self._quit, symbol="\ue7e8", color="#ff453a"))
        yield 8
        yield label("Projeto pessoal e não comercial. Não é ligado à Apple nem à Microsoft.", 12)

    def _quit(self) -> None:
        self.close()
        QGuiApplication.quit()
