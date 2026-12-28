"""The window where a person connects their own accounts. Each sign-in happens in the service's
own page or program; Gmail uses an app password. What must be kept is encrypted for this Windows user."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from . import agenda, gmail, icons, spotify, voice
from .touch import TouchButton

WHATSAPP = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
WHATSAPP_STORE = "ms-windows-store://pdp/?ProductId=9NKSQGP7F2NH"
NOTIFICATIONS = "ms-settings:privacy-notifications"
SPOTIFY = ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify.Spotify", "Spotify")  # Store, or from the site
DISCORD = "com.squirrel.Discord.Discord"
GREEN, GREY, ORANGE = QColor("#32d74b"), QColor(245, 245, 247, 150), QColor("#ff9f0a")
ROW, TOP, WIDTH = 74, 84, 520


@dataclass(frozen=True)
class State:
    text: str
    button: str
    ready: bool = False
    action: str = ""  # what the button does


def spotify_logo():
    """The installed program's icon, or None."""
    return next(filter(None, map(icons.of_app, SPOTIFY)), None)


def _output(command: list[str], timeout: float = 20) -> str:
    try:
        return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, env=voice.clean_environment(),
                              creationflags=subprocess.CREATE_NO_WINDOW).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


def claude_state() -> State:
    try:
        exe = voice.claude_exe()
    except voice.VoiceError:
        return State("Falta instalar. O botão instala e abre o login", "Instalar", action="claude")
    try:
        inside = json.loads(_output([exe, "auth", "status"]))["loggedIn"]  # the rest (e-mail, plan) is not used
    except (ValueError, KeyError, TypeError):
        inside = False
    if not inside:
        return State("Entre com a sua conta, pelo navegador", "Entrar", action="claude")
    if not (voice.DESKDIVE.exists() and voice.MODEL.exists()):
        return State("Conectado, mas falta a parte de voz: rode o instalar.bat", "Pronto", True)
    return State("Conectado. Use o botão Falar da ilha", "Pronto", True)


_ASK_WINDOWS = """
$ErrorActionPreference = 'Stop'
$null = [Windows.UI.Notifications.Management.UserNotificationListener, Windows.UI.Notifications.Management, ContentType = WindowsRuntime]
$access = try { "$([Windows.UI.Notifications.Management.UserNotificationListener]::Current.GetAccessStatus())" } catch { '' }
@{ installed = [bool](Get-AppxPackage 5319275A.WhatsAppDesktop); access = $access } | ConvertTo-Json -Compress
"""


def whatsapp_state() -> State:
    try:
        found = json.loads(_output(["powershell.exe", "-NoProfile", "-Command", _ASK_WINDOWS]))
    except ValueError:
        found = {}
    if not found.get("installed"):
        return State("Falta o WhatsApp para Windows, da Microsoft Store", "Instalar", action=WHATSAPP_STORE)
    if found.get("access") != "Allowed":
        return State("Permita que aplicativos vejam as notificações", "Permitir", action=NOTIFICATIONS)
    return State("Avisos ligados. Para entrar, abra e leia o QR code", "Abrir", True,
                 "shell:AppsFolder\\" + WHATSAPP)


def connect_claude() -> None:
    """A visible window, so the person sees what is installed and follows the sign-in."""
    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                      str(Path(__file__).with_name("conectar_claude.ps1"))],
                     env=voice.clean_environment(), creationflags=subprocess.CREATE_NEW_CONSOLE)


class Accounts(QWidget):
    found = Signal(str, object)

    def __init__(self, ask_discord, ask_calendar, discord_known, ask_gmail=lambda: None, ask_spotify=lambda: None):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setWindowTitle("Contas da ilha")
        self._discord_known, self._drag, self._checking = discord_known, None, False
        self._own = {"claude": connect_claude, "discord": ask_discord, "agenda": ask_calendar, "gmail": ask_gmail, "spotify": ask_spotify}
        self.rows = {"claude": ("Claude", None, "#d97757"), "whatsapp": ("WhatsApp", WHATSAPP, "#25d366"),
                     "discord": ("Discord", DISCORD, "#5865f2"), "agenda": ("Agenda", None, "#ff453a"),
                     "gmail": ("Gmail", None, "#c5221f"), "spotify": ("Spotify", None, "#1db954")}
        self.states = {key: State("Verificando…", "…") for key in self.rows}
        self.setFixedSize(WIDTH, TOP + ROW * len(self.rows) + 56)
        self.buttons = {}
        for n, key in enumerate(self.rows):
            button = TouchButton("…", f"Conectar {self.rows[key][0]}", lambda _=False, key=key: self.press(key), "pill", size=13)
            button.setParent(self)
            button.setGeometry(WIDTH - 124, TOP + ROW * n + 18, 96, 36)
            self.buttons[key] = button
        self.close_btn = TouchButton("\ue8bb", "Fechar", self.close, "bare", size=12)
        self.close_btn.setParent(self)
        self.close_btn.setGeometry(WIDTH - 56, 20, 36, 36)
        self.found.connect(self._show)
        self._again = QTimer(self, interval=5000, timeout=self.check)  # a sign-in finishes elsewhere

    def press(self, key: str) -> None:
        action = self.states[key].action
        try:
            if action in self._own:
                self._own[action]()
            elif action:
                os.startfile(action)
        except OSError:
            logging.warning("accounts: could not open %s", key)
        self.check()

    def check(self) -> None:
        """Looks in the background: asking Claude and Windows takes a moment."""
        self._show("discord", State("Conectado. Mostra quem está na chamada", "Trocar", True, "discord") if self._discord_known()
                   else State("Veja a chamada e use o mudo pela ilha", "Conectar", action="discord"))
        self._show("agenda", State("Conectada. Avisa 10 minutos antes", "Trocar", True, "agenda") if agenda.load_address()
                   else State("Google Agenda ou Outlook, pelo endereço iCal", "Conectar", action="agenda"))
        self._show("gmail", State("Conectado. Avisa quando chega e-mail", "Trocar", True, "gmail") if gmail.STORE.exists()
                   else State("Veja e responda e-mails, com uma senha de app", "Conectar", action="gmail"))
        self._show("spotify", State("Conectado. Playlists e próximas músicas", "Trocar", True, "spotify") if spotify.Spotify.known()
                   else State("Veja as playlists e a fila, com o Premium", "Conectar", action="spotify"))
        if self._checking:
            return
        self._checking = True

        def look():
            try:
                for key, state in (("whatsapp", whatsapp_state), ("claude", claude_state)):
                    self.found.emit(key, state())
            except RuntimeError:
                pass  # the island was closed meanwhile
            finally:
                self._checking = False
        threading.Thread(target=look, daemon=True).start()

    def _show(self, key: str, state: State) -> None:
        self.states[key] = state
        self.buttons[key].setText(state.button)
        self.buttons[key].setEnabled(bool(state.action))
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        self.check()
        self._again.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._again.stop()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close()

    def mousePressEvent(self, event):
        self._drag = event.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, event):
        if self._drag is not None:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _):
        self._drag = None

    def _write(self, p: QPainter, box: QRectF, text: str, size: int, color, weight=QFont.Normal) -> None:
        font = QFont()
        font.setFamilies(["Segoe UI Variable", "Segoe UI"])
        font.setPixelSize(size)
        font.setWeight(weight)
        p.setFont(font)
        p.setPen(color)
        p.drawText(box, Qt.AlignLeft | Qt.AlignVCenter, text)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        white = QColor("#f5f5f7")
        p.setPen(QColor(255, 255, 255, 40))
        p.setBrush(QColor("#0b0b0c"))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 30, 30)
        self._write(p, QRectF(28, 18, 380, 28), "Conectar contas", 20, white, QFont.DemiBold)
        self._write(p, QRectF(28, 44, 420, 22), "Conecte só o que quiser usar.", 13, GREY)
        for n, (key, (name, app, color)) in enumerate(self.rows.items()):
            y, state = TOP + ROW * n, self.states[key]
            logo = spotify_logo() if key == "spotify" else icons.of_app(app) if app else None
            place = QRectF(28, y + 17, 38, 38)
            if logo:
                p.drawImage(place, logo)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(color))
                p.drawRoundedRect(place, 11, 11)
                p.setPen(white)
                font = QFont("Segoe UI Variable")
                font.setPixelSize(18)
                font.setWeight(QFont.DemiBold)
                p.setFont(font)
                p.drawText(place, Qt.AlignCenter, name[0])
            self._write(p, QRectF(80, y + 14, 300, 22), name, 15, white, QFont.DemiBold)
            self._write(p, QRectF(80, y + 36, 312, 20), state.text, 12, GREY)
            if state.text != "Verificando…":
                p.setPen(Qt.NoPen)
                p.setBrush(GREEN if state.ready else ORANGE)
                p.drawEllipse(QPointF(66, y + 54), 5, 5)
        self._write(p, QRectF(28, self.height() - 48, 470, 24),
                    "Sua senha normal nunca passa pela ilha. O Gmail usa uma senha de app.", 12, GREY)
