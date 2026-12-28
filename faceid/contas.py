"""The part of the settings where a person connects their own accounts. Each sign-in happens in the service's
own page or program; Gmail uses an app password. What must be kept is encrypted for this Windows user."""
from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QWidget

from . import agenda, gmail, icons, spotify, voice
from .touch import TouchButton

WHATSAPP = "5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
WHATSAPP_STORE = "ms-windows-store://pdp/?ProductId=9NKSQGP7F2NH"
NOTIFICATIONS = "ms-settings:privacy-notifications"  # who may read them
WARNINGS = "ms-settings:notifications"  # which programs show them
SPOTIFY = ("SpotifyAB.SpotifyMusic_zpdnekdrzrea0!Spotify", "Spotify.Spotify", "Spotify")  # Store, or from the site
DISCORD = "com.squirrel.Discord.Discord"
GREEN, GREY, ORANGE = QColor("#32d74b"), QColor(245, 245, 247, 150), QColor("#ff9f0a")
ROW, TOP, WIDTH = 74, 0, 612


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
$base = 'HKCU:\\Software\\Microsoft\\Windows\\CurrentVersion'
function Off($Path, $Name) { (Test-Path -LiteralPath $Path) -and (Get-Item -LiteralPath $Path).GetValue($Name) -eq 0 }
$own = "$base\\Notifications\\Settings\\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"
@{ installed = [bool](Get-AppxPackage 5319275A.WhatsAppDesktop); access = $access
   silent = (Off "$base\\PushNotifications" 'ToastEnabled'); muted = (Off $own 'Enabled') -or (Off $own 'ShowInActionCenter')
   running = [bool](Get-Process WhatsApp* -ErrorAction SilentlyContinue) } | ConvertTo-Json -Compress
"""


def whatsapp_state(hearing: str = "", heard_at: float = 0.0) -> State:
    """hearing: what the reader of notifications said. heard_at: when the last message came. The first thing missing is told."""
    try:
        found = json.loads(_output(["powershell.exe", "-NoProfile", "-Command", _ASK_WINDOWS]))
    except ValueError:
        found = {}
    if not found.get("installed"):
        return State("Falta o aplicativo da Microsoft Store. O WhatsApp do navegador não serve", "Instalar", action=WHATSAPP_STORE)
    if hearing == "denied" or not heard_at and found.get("access") != "Allowed":
        return State("Ligue o acesso às notificações, inclusive para aplicativos", "Permitir", action=NOTIFICATIONS)
    if found.get("silent"):
        return State("As notificações do Windows estão desligadas", "Ligar", action=WARNINGS)
    if found.get("muted"):
        return State("Os avisos do WhatsApp estão desligados no Windows", "Ligar", action=WARNINGS)
    program = "shell:AppsFolder\\" + WHATSAPP
    if not found.get("running"):
        return State("O WhatsApp está fechado. Abra e deixe aberto", "Abrir", action=program)
    if hearing == "error":
        return State("Não consegui ler os avisos. Feche e abra a ilha", "Abrir", action=program)
    if heard_at:
        return State(f"Funcionando. Última mensagem às {time.strftime('%H:%M', time.localtime(heard_at))}", "Abrir", True, program)
    return State("Esperando mensagem. No WhatsApp, deixe as Notificações ligadas", "Abrir", True, program)


def connect_claude() -> None:
    """A visible window, so the person sees what is installed and follows the sign-in."""
    subprocess.Popen(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                      str(Path(__file__).with_name("conectar_claude.ps1"))],
                     env=voice.clean_environment(), creationflags=subprocess.CREATE_NEW_CONSOLE)


class Accounts(QWidget):
    found = Signal(str, object)

    def __init__(self, ask_discord, ask_calendar, discord_known, ask_gmail=lambda: None, ask_spotify=lambda: None, wide=WIDTH, messages=lambda: ("", 0.0)):
        super().__init__()
        self._wide, self._messages = wide, messages
        self._discord_known, self._checking = discord_known, False
        self._own = {"claude": connect_claude, "discord": ask_discord, "agenda": ask_calendar, "gmail": ask_gmail, "spotify": ask_spotify}
        self.rows = {"claude": ("Claude", None, "#d97757"), "whatsapp": ("WhatsApp", WHATSAPP, "#25d366"),
                     "discord": ("Discord", DISCORD, "#5865f2"), "agenda": ("Agenda", None, "#ff453a"),
                     "gmail": ("Gmail", None, "#c5221f"), "spotify": ("Spotify", None, "#1db954")}
        self.states = {key: State("Verificando…", "…") for key in self.rows}
        self.setFixedSize(wide, TOP + ROW * len(self.rows) + 34)
        self.buttons = {}
        for n, key in enumerate(self.rows):
            button = TouchButton("…", f"Conectar {self.rows[key][0]}", lambda _=False, key=key: self.press(key), "pill", size=13)
            button.setParent(self)
            button.setGeometry(wide - 116, TOP + ROW * n + 18, 96, 36)
            self.buttons[key] = button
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
                for key, state in (("whatsapp", lambda: whatsapp_state(*self._messages())), ("claude", claude_state)):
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
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#232326"))
        p.drawRoundedRect(QRectF(0, 0, self._wide, TOP + ROW * len(self.rows)), 16, 16)
        for n, (key, (name, app, color)) in enumerate(self.rows.items()):
            y, state = TOP + ROW * n, self.states[key]
            if n:
                p.setPen(QColor(255, 255, 255, 20))
                p.drawLine(QPointF(16, y), QPointF(self._wide - 16, y))
            logo = spotify_logo() if key == "spotify" else icons.of_app(app) if app else None
            place = QRectF(16, y + 17, 38, 38)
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
            self._write(p, QRectF(68, y + 14, 300, 22), name, 15, white, QFont.DemiBold)
            self._write(p, QRectF(68, y + 36, self._wide - 210, 20), state.text, 12, GREY)
            if state.text != "Verificando…":
                p.setPen(Qt.NoPen)
                p.setBrush(GREEN if state.ready else ORANGE)
                p.drawEllipse(QPointF(54, y + 54), 5, 5)
        self._write(p, QRectF(2, self.height() - 28, 540, 24),
                    "Sua senha normal nunca passa pela ilha. O Gmail usa uma senha de app.", 12, GREY)
