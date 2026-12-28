"""The island's pages for the tray, the latest copies, the next appointments, the PC and the rest of the buttons, and the
capture of a part of the screen. DesktopIsland inherits this."""
from __future__ import annotations

import logging
import subprocess
import webbrowser
from datetime import datetime

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter
from PySide6.QtWidgets import QWidget

from . import agenda, captura, copias
from .bandeja import Tray, files_in
from .conversa import Tunes
from .monitor import Gauges
from .touch import TouchButton

TRAY, COPIES, PC, MEET, MORE = "tray", "copies", "pc", "meet", "more"
SOON = 600  # seconds before an appointment in which its countdown is in the small capsule
SIZES = {TRAY: (640.0, 168.0, 40.0), COPIES: (560.0, 276.0, 40.0), PC: (680.0, 176.0, 40.0), MEET: (640.0, 168.0, 40.0), MORE: (700.0, 190.0, 40.0)}
SYMBOLS = {"tray": "\uf12b", "copies": "\ue81c", "pc": "\ue9d9", "shot": "\uf407", "more": "\ue712", "copying": "\ue8c8"}
BLUE, RED = QColor("#64b5ff"), QColor("#ff6961")
CLOSE = "\ue711"


def left_until(seconds: float) -> str:
    """How long until an appointment, in words."""
    minutes = round(abs(seconds) / 60)
    if seconds <= 0:
        return f"Começou há {minutes} min" if minutes else "Começa agora"
    if seconds < 90:
        return "Começa em 1 min"
    return f"Começa em {minutes} min" if minutes < 60 else f"Começa em {minutes // 60} h" + (f" {minutes % 60:02}" if minutes % 60 else "")


class Next(QWidget):
    """The next appointment, large, and the two after it."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.events: list = []

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        font = QFont("Segoe UI Variable")

        def write(box: QRectF, words: str, size: int, color=QColor("#f5f5f7"), weight=QFont.Normal, flags=Qt.AlignLeft | Qt.AlignVCenter) -> None:
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(color)
            p.drawText(box, flags, QFontMetrics(font).elidedText(" ".join(words.split()), Qt.ElideRight, int(box.width())))
        dim, wide = QColor(245, 245, 247, 160), self.width()
        if not self.events:
            write(QRectF(0, 34, wide, 26), "Agenda livre", 18, weight=QFont.DemiBold, flags=Qt.AlignCenter)
            write(QRectF(0, 62, wide, 20), "Nada nas próximas 24 horas", 13, dim, flags=Qt.AlignCenter)
            return
        now, first = datetime.now().astimezone(), self.events[0]
        room = wide * 0.56 if len(self.events) > 1 else wide
        write(QRectF(0, 0, room, 20), left_until((first.start - now).total_seconds()), 13, RED, QFont.DemiBold)
        write(QRectF(0, 22, room, 28), first.title, 19, weight=QFont.DemiBold)
        place = agenda.where(first)
        write(QRectF(0, 50, room, 20), agenda.day_name(first.start, now) + (f" · {place}" if place else ""), 13, dim)
        for n, e in enumerate(self.events[1:3]):
            y, x = 58 * n, room + 34
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(RED.red(), RED.green(), RED.blue(), 150))
            p.drawRoundedRect(QRectF(x - 14, y + 4, 3, 38), 1.5, 1.5)
            write(QRectF(x, y + 2, wide - x, 20), e.title, 14, weight=QFont.DemiBold)
            write(QRectF(x, y + 23, wide - x, 18), agenda.day_name(e.start, now), 12, dim)


class Extras:
    def _page(self, state: str) -> QWidget:
        wide, tall, _ = SIZES[state]
        page = QWidget(self)
        page.setGeometry(int((self.width() - wide) / 2), 4, int(wide), int(tall))
        self._new_pages[state] = page
        if state != MORE:
            close = TouchButton(CLOSE, "Fechar", lambda: self.go("idle"), "bare", size=12)
            close.setParent(page)
            close.setGeometry(int(wide) - 54, 8, 38, 36)
        return page

    def _build_extras(self) -> None:
        self._new_pages: dict[str, QWidget] = {}
        self._copied: float | None = None  # how far Explorer's copies are
        self._shot = None
        self._was_soon = False
        self.setAcceptDrops(True)
        page = self._page(TRAY)
        self.tray = Tray(page)
        self.tray.setGeometry(24, 52, int(SIZES[TRAY][0]) - 48, 96)
        self.tray.shown.connect(self._show_file)
        self.tray.changed.connect(self._tray_changed)
        page = self._page(COPIES)
        wide = int(SIZES[COPIES][0])
        self.copies = copias.Copies()
        self.copies_list = Tunes(page)
        self.copies_list.setGeometry(18, 56, wide - 36, 196)
        self.copies_list.empty, self.copies_list.plays = "O que você copiar aparece aqui", False
        self.copies_list.chosen.connect(self._copy_again)
        self.copies.changed.connect(self._list_copies)
        self.copies_clear = TouchButton("Limpar", "Apagar o histórico", self.copies.clear, "pill", size=12)
        self.copies_clear.setParent(page)
        self.copies_clear.setGeometry(wide - 134, 10, 72, 34)
        page = self._page(PC)
        self.gauges = Gauges(page)
        self.gauges.setGeometry(22, 48, int(SIZES[PC][0]) - 44, 118)
        page = self._page(MEET)
        self.next = Next(page)
        self.next.setGeometry(28, 48, int(SIZES[MEET][0]) - 56, 106)
        self.join_btn = TouchButton("Entrar", "Entrar na chamada de vídeo", self._join, "pill", size=14)
        self.join_btn.fill = QColor("#1f9d55")
        self.join_btn.setParent(page)
        self.join_btn.setGeometry(28, 122, 104, 34)
        self.more_page = self._page(MORE)

    def _title(self, p: QPainter, state: str, w: float) -> None:
        words = {TRAY: "Bandeja", COPIES: "Copiados há pouco", PC: "Meu PC", MEET: "Agenda", MORE: ""}[state]
        p.setFont(self._font(15, QFont.DemiBold))
        p.setPen(QColor("#f5f5f7"))
        p.drawText(QRectF(-w / 2 + 28, 14, 300, 24), Qt.AlignLeft | Qt.AlignVCenter, words)

    def _tell(self, title: str, text: str, symbol: str, color: QColor, action=None, seconds: float = 6.0) -> None:
        self.notify(self._notice_of(title, text, symbol, color, action, seconds))

    def _entered(self, state: str) -> None:
        """Called on every change of screen."""
        if self._monitor:
            self._monitor.watch(state == PC)
        if state == TRAY:
            self.tray.refresh()
        elif state == COPIES:
            self._list_copies()
        elif state == MEET:
            self._show_next()

    # ---- the tray ----
    def dragEnterEvent(self, event):
        if event.source() is None and files_in(event.mimeData()) and self.state not in ("waiting", "scanning", "listening", "working"):
            event.setDropAction(Qt.CopyAction)
            event.accept()
            self._close_menu.stop()
            self.tray.waiting = True
            self.go(TRAY)
            self.tray.update()

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.CopyAction)
        event.accept()

    def dragLeaveEvent(self, _):
        self._drag_ended(500)

    def dropEvent(self, event):
        event.setDropAction(Qt.CopyAction)  # the program it comes from must not delete the original
        event.accept()
        self.tray.add(files_in(event.mimeData()))
        self._drag_ended(2500)

    def _drag_ended(self, wait: int) -> None:
        self.tray.waiting = False
        self.tray.update()
        self._close_menu.start(wait)

    def _tray_changed(self) -> None:
        if self.state in ("idle", "music"):
            self._place_dot()
            self._animate(self._spring.target)

    def _show_file(self, path: str) -> None:
        self.go("idle")
        subprocess.Popen(f'explorer /select,"{path}"')  # shows it, never runs it

    # ---- the latest copies ----
    def use_copies(self, on: bool) -> None:
        copias.OFF.unlink(missing_ok=True) if on else copias.OFF.touch()
        self.copies.use(on)

    def _list_copies(self) -> None:
        self.copies_list.photos = self.copies.pictures
        self.copies_list.symbols = {c.key: "T" for c in self.copies.kept if c.text}
        self.copies_list.empty = "O que você copiar aparece aqui" if self.copies.on else "O histórico está desligado nos Ajustes"
        self.copies_list.fill(self.copies.rows(), "")
        self.copies_clear.setVisible(bool(self.copies.kept))

    def _copy_again(self, key: str) -> None:
        if c := self.copies.use_again(key):
            self.go("idle")
            self._tell("Copiado de novo", f"{c.title[:60]} · cole com Ctrl + V", SYMBOLS["copies"], BLUE, seconds=2.5)

    # ---- appointments ----
    def _coming(self) -> list:
        now = datetime.now().astimezone()
        return [e for e in self._events if e.start > now - agenda.STARTED]

    def _soon(self) -> float | None:
        """Seconds until an appointment that is about to start."""
        now = datetime.now().astimezone()
        left = [s for e in self._events if 0 < (s := (e.start - now).total_seconds()) <= SOON]
        return min(left, default=None)

    def _show_next(self) -> None:
        self.next.events = self._coming()
        self.join_btn.setVisible(bool(self.next.events and self.next.events[0].link))
        self.next.update()

    def _join(self) -> None:
        if self.next.events:
            self._enter_call(self.next.events[0].link)

    def _enter_call(self, link: str) -> None:
        self.go("idle")
        if agenda.call_in(link):  # one of the known sites, never another address
            webbrowser.open(link)

    # ---- copies of files ----
    def copy_changed(self, part: float | None) -> None:
        before, self._copied = self._copied, part
        if (before is None) != (part is None):
            self._refresh()
        self.update()

    # ---- part of the screen ----
    def capture(self) -> None:
        if self._shot:
            return
        self._shot = True
        self.go("idle")
        self.hide()
        QTimer.singleShot(220, self._cover_screen)  # the island must not be in the picture

    def _cover_screen(self) -> None:
        area, picture = captura.picture_of_screen()
        if picture.isNull():
            self._capture_closed()
            self._tell("Não consegui ver a tela", "Tente de novo", SYMBOLS["shot"], RED)
            return
        self._shot = captura.Capture(area, picture)
        self._shot.chosen.connect(self._captured)
        self._shot.closed.connect(self._capture_closed)
        self._shot.show()
        self._shot.raise_()
        self._shot.activateWindow()

    def _capture_closed(self) -> None:
        self._shot = None
        self.show()

    def _captured(self, what: str, image) -> None:
        if what == captura.COPY:
            QGuiApplication.clipboard().setImage(image)
            self._tell("Imagem copiada", "Cole com Ctrl + V", SYMBOLS["shot"], BLUE, seconds=3)
            return

        def keep(ok: bool, answer: str) -> str:
            if what != captura.READ or not ok:
                return answer
            if answer.strip().strip(".") == captura.NO_TEXT:
                return "Não encontrei texto nessa parte da tela."
            QGuiApplication.clipboard().setText(answer)
            return answer + "\n\nJá está copiado: cole com Ctrl + V."
        self._write_in_chat(f"{what}: parte da tela", captura.RULES[what], "Esta é a parte da tela escolhida.", captura.png(image), keep)
        logging.info("part of the screen: %s", what)
