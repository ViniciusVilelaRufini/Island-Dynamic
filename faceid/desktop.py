"""The clickable island for the unlocked desktop: voice requests, the song playing, timer, downloads, WhatsApp
notices, appointments, lock, face test and volume.

Run from the repository root:  python -m faceid.desktop
Click to open the menu or, after an answer, to speak again; right-click for the settings. It never touches the Windows sign-in.
"""
from __future__ import annotations

import ctypes
import faulthandler
import json
import logging
import math
import os
import subprocess
import sys
import threading
import time
import winsound
from dataclasses import dataclass
from pathlib import Path
from datetime import datetime
from typing import Callable

from PySide6.QtCore import (QLockFile, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer,
                            QEasingCurve, QPoint, QVariantAnimation)
from PySide6.QtGui import QColor, QIcon, QFont, QFontMetrics, QGuiApplication, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import (QApplication, QGraphicsOpacityEffect, QColorDialog, QFileDialog, QHBoxLayout, QInputDialog, QLineEdit, QMessageBox, QSlider, QWidget)

from face_hello import config

from . import system_controls as controls
from .demo import Worker
from .island import FAILED, IDLE, SCANNING, SUCCESS, Island
from . import agenda, atualizar, botoes, copias, extras, gmail, icons, plugins, resumo, speech, temas, texto, voice
from .antigravity import APP as ANTIGRAVITY, Antigravity, Dictation
from .atalho import Shortcut
from .ajustes import Settings
from .contas import WHATSAPP, spotify_logo
from .claude_code import APP as CLAUDE, ClaudeCode, Session
from .discord import Call, Discord, valid_id
from .downloads import Downloads, size_text
from .conversa import Conversation, People, Tunes, paint_person
from .extras import COPIES, MEET, MORE, PC, TRAY, Extras
from .fotos import Photo
from .monitor import Monitor
from .respostas import Suggestions, order
from . import spotify
from .media import Media, Song, accent
from .touch import TouchButton
from .voice import VoiceJob

MENU, WAITING = "menu", "waiting"
MUSIC, TRACK = "music", "track"  # what is live, in the small capsule; its name shown for a moment
RESTING = (IDLE, MUSIC, TRACK)
NOTICE, TIMER = "notice", "timer"  # a passing notice; the timer page
CALL = "call"  # the Discord call
AGENT = "agent"  # Antigravity, and Claude Code inside it
REPLY = "reply"  # a message, and what to answer
CHAT = "chat"  # the written conversation with the island
CHATS = "chats"  # what people wrote on WhatsApp
TUNES = "tunes"  # Spotify's playlists and next songs
PAGES = (MENU, TIMER, CALL, AGENT, REPLY, CHAT, CHATS, TUNES, TRAY, COPIES, PC, MEET, MORE)
DISCORD, DEVELOPERS = "com.squirrel.Discord.Discord", "https://discord.com/developers/applications"
LISTENING, WORKING, BUSY, ANSWER = "listening", "working", "busy", "answer"
VOICE = (LISTENING, WORKING, BUSY, ANSWER)
STILL = PAGES + (IDLE, MUSIC, TRACK, NOTICE, WAITING, ANSWER)  # nothing moves once the capsule settles
TOP = 4
POSITION = config.DATA_DIR / "posicao.json"
NO_SHORTCUT = config.DATA_DIR / "sem_atalho"  # exists when Ctrl + Windows was turned off
SHOW = config.DATA_DIR / "mostrar"  # written when the island is opened a second time
EDGE = 8  # kept free at the sides and at the bottom of the screen
_PANEL = (752.0, 152.0, 40.0)
_TALK = 520.0  # width of a spoken answer
# The menu lies down: picture on the left, controls on the right. With a video, a song, or neither (a clock):
# height, where the controls start, then the top of: names, progress, player buttons and volume, round buttons.
_LAYOUT = {"video": (240.0, 312, 16, 78, 98, 150), "song": (240.0, 250, 16, 78, 98, 150),
           "clock": (152.0, 312, 0, 0, 8, 60)}
_SCAN = (208.0, 204.0, 46.0)
_ANSWER_MARGIN = 84
_LINE, _LINES = 42.0, 3  # each session in the panel, and how many are seen at once
_SIZES = {IDLE: (116.0, 30.0, 15.0), MENU: _PANEL, MUSIC: (196.0, 34.0, 17.0), TRACK: (344.0, 84.0, 30.0),
          NOTICE: (344.0, 84.0, 30.0), TIMER: (590.0, 80.0, 40.0), CALL: (640.0, 132.0, 40.0), AGENT: (640.0, 172.0, 40.0), REPLY: (640.0, 226.0, 40.0), CHAT: (640.0, 276.0, 40.0), CHATS: (700.0, 276.0, 40.0), TUNES: (700.0, 276.0, 40.0), LISTENING: (320.0, 96.0, 38.0),
          WORKING: (460.0, 104.0, 36.0), BUSY: (268.0, 38.0, 19.0), **extras.SIZES}
_HOVER = {IDLE: (132.0, 34.0, 17.0), MUSIC: (212.0, 38.0, 19.0)}
# The cover travels between these places: from left, top, width, height, corner, opacity.
_ART = {MUSIC: (7.0, 6.0, 22.0, 22.0, 6.0, 100.0), TRACK: (14.0, 14.0, 56.0, 56.0, 13.0, 100.0),
        MENU: (20.0, 20.0, 200.0, 200.0, 24.0, 100.0)}
_VIDEO = {MUSIC: (7.0, 6.0, 36.0, 22.0, 6.0, 100.0), TRACK: (14.0, 14.0, 96.0, 56.0, 13.0, 100.0),
          MENU: (0.0, 0.0, 352.0, 240.0, 40.0, 100.0)}
# And the sound bars between these: from right, middle, scale, opacity.
_BARS = {MUSIC: (21.0, 17.0, 100.0, 100.0), TRACK: (36.0, 42.0, 170.0, 100.0), MENU: (38.0, 38.0, 150.0, 100.0)}
# Segoe Fluent Icons (Windows 11), then the older set with the same codes.
_ICONS = {"lock": "\ue72e", "previous": "\uf8ac", "play": "\uf5b0", "pause": "\uf8ae", "next": "\uf8ad", "talk": "\ue720", "mic_off": "\uf781", "ears": "\ue7f6", "leave": "\ue778", "write": "\ue70f", "open": "\ue8a7", "stop": "\ue71a", "send": "\ue724", "back": "\ue72b", "close": "\ue711", "mail": "\ue715",
          "chat": "\ue8bd", "timer": "\ue916", "download": "\ue896", "calendar": "\ue787", "focus": "\ue708", "day": "\ue706", "accounts": "\ue77b", "color": "\ue790", "site": "\ue774", "volume": "\ue767", "muted": "\ue74f", "update": "\ue895", **extras.SYMBOLS}
_STYLE = """
QSlider::groove:horizontal{height:6px;border-radius:3px;background:rgba(255,255,255,46)}
QSlider::sub-page:horizontal{border-radius:3px;background:#f5f5f7}
QSlider::handle:horizontal{width:14px;height:14px;margin:-4px 0;border-radius:7px;background:white}
QSlider::handle:horizontal:hover{width:18px;height:18px;margin:-6px 0;border-radius:9px}
"""


_PLACES = (("Em cima, no centro", 0.5, 0.0), ("Em cima, à esquerda", 0.0, 0.0), ("Em cima, à direita", 1.0, 0.0),
           ("Embaixo, no centro", 0.5, 1.0), ("Embaixo, à esquerda", 0.0, 1.0), ("Embaixo, à direita", 1.0, 1.0))
_DAYS = ("segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo")
_MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro",
           "novembro", "dezembro")
_GREEN, _RED = QColor("#23a55a"), QColor("#f23f43")  # Discord's own
_ORANGE, _BLUE, _RED_SOFT = QColor("#ff9f0a"), QColor("#64b5ff"), QColor("#ff6961")
_MAIL = QColor("#ff7b72")


@dataclass
class Letter:
    """A message that arrived and the answer being prepared. Kept only in memory."""
    app: str
    who: str
    text: str
    ideas: list | None = None  # None while Claude thinks
    draft: str = ""  # shown for the person to confirm
    mail: gmail.Mail | None = None  # when it is an e-mail


@dataclass
class Notice:
    title: str
    text: str
    image: QImage | None = None  # a real icon, or else a symbol
    symbol: str = ""
    color: QColor | None = None
    action: Callable | None = None
    seconds: float = 6.0
    person: str = ""  # whose picture is shown instead


def clock(seconds: float) -> str:
    total = max(0, math.ceil(seconds))
    return f"{total // 3600}:{total // 60 % 60:02}:{total % 60:02}" if total >= 3600 else f"{total // 60}:{total % 60:02}"


class Spring:
    """Moves the capsule. It keeps its speed when the target changes, so interrupted changes stay smooth."""
    STIFFNESS, DAMPING = 260.0, 26.0  # about 0.4 s with a barely visible overshoot

    def __init__(self, value: tuple):
        self.value, self.target, self.speed = value, value, (0.0,) * len(value)

    def step(self, seconds: float) -> None:
        left = min(seconds, 0.05)  # after a stall, continue instead of jumping
        while left > 0:
            dt = min(left, 0.004)
            self.speed = tuple(v + ((t - x) * self.STIFFNESS - v * self.DAMPING) * dt
                               for x, t, v in zip(self.value, self.target, self.speed))
            self.value = tuple(x + v * dt for x, v in zip(self.value, self.speed))
            left -= dt
        if self.settled:
            self.value, self.speed = self.target, (0.0,) * len(self.value)

    @property
    def settled(self) -> bool:
        return all(abs(t - x) < 0.1 and abs(v) < 2 for x, t, v in zip(self.value, self.target, self.speed))


def _ramp(t: float, start: float, length: float) -> float:
    x = max(0.0, min(1.0, (t - start) / length))
    return x * x * (3 - 2 * x)


class DesktopIsland(Extras, Island):
    def __init__(self, make_worker=lambda: Worker(0), make_voice=VoiceJob, speaker=None, media=None, downloads=None, calendar=None, discord=None, agent=None, claude=None, make_ideas=Suggestions, make_chat=voice.ChatJob, mail=None, make_answer=gmail.Answer, make_writer=texto.Writer, make_photo=Photo, tunes=None, monitor=None, updates=None):
        super().__init__()
        # Before the window flags: Windows reads this only when the window is created.
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                            | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)  # clicks pass through the clear part
        self.setWindowTitle("Ilha")
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(792, 290)
        self._spring = Spring(_SIZES[IDLE])
        self._art_at, self._bars_at = Spring((7.0, 5.0, 20.0, 20.0, 6.0, 0.0)), Spring((21.0, 15.0, 100.0, 0.0))
        # The round chat button beside the capsule: distance from its right edge, size, opacity.
        # On the other side, a second one while there is a Discord call; after the first, one while Antigravity works.
        self._dots = {name: Spring((-15.0, 12.0, 0.0)) for name in ("agent", "chat", "call", "people", "tray")}
        self._dot_at, self._on_dot = self._dots["chat"], None
        self._call: Call | None = None
        self._job, self._job_step, self._busy = None, "", None  # our request to Antigravity; what it does by itself
        self._claude: tuple[Session, ...] = ()
        self._projects, self._project, self._said = [], None, ""
        self._reply = None  # what a click on the answer does, when it is not to talk to the island
        self._faces, self._rings = {}, {}  # pictures, and how bright each speaking ring is
        self.setMouseTracking(True)
        self._song: Song | None = None
        self._art, self._old_art, self._art_t0 = None, None, 0.0  # rounded only when drawn
        self._wide, self._ambient, self._glow = False, None, Spring((0.0,))  # a video; the cover's light
        self._accent, self._dance = QColor("#f5f5f7"), 0.0
        self._notice: Notice | None = None
        self._queue: list[Notice] = []
        self._skin = temas.load()
        self._focus, self._held = False, []  # notices kept for after the focus time
        self._recent: list[tuple[float, str, str]] = []  # messages of the last day, for the summary
        self._writers: list = []
        self._morning = QTimer(self, interval=60000, timeout=self._good_morning)
        self._morning.start()
        self._letter: Letter | None = None
        # WhatsApp, as far as the island has seen, only in memory: person -> [(written by me, text, when)], latest person last.
        self._talks: dict[str, list[tuple[bool, str, float]]] = {}
        self._unread: dict[str, int] = {}
        self._photos: dict[str, QImage] = {}
        self._photo_jobs: list = []
        self.heard_at, self.hearing = 0.0, ""  # when the last message came, and whether they can be read
        self._with, self._whats = "", ""  # the conversation shown, and WhatsApp's identifier
        self._latest: Letter | None = None
        self._letters: dict[str, list[str]] = {}  # the latest messages of each conversation
        self._make_ideas, self._ideas = make_ideas, []
        self._make_chat, self._chat_job, self._balloon = make_chat, None, None
        self._spoken = self._said_here = ""
        self._before = 0  # the window that had the keyboard before the chat
        self._ends_at, self._timer_left = None, None  # running, or paused with this much left
        self._download = None
        self._events, self._told = [], set()
        self._player = ""
        self._second = QTimer(self, interval=250, timeout=self._tick)
        self._forget_song = QTimer(self, singleShot=True, interval=30000, timeout=self._rest)
        self._last_frame, self._old, self._heard, self._ok = 0.0, None, "", True
        self._again = False  # speak again as soon as the running request has stopped
        self._timer.setTimerType(Qt.PreciseTimer)
        self._timer.timeout.connect(self._clip_menu)
        self._timer.setInterval(6)  # the default 16 ms looks choppy on a fast screen
        self._text, self._volume = "", None
        self._make_worker, self._worker = make_worker, None
        self._make_voice, self._voice = make_voice, None
        self._levels = self._shown = [0.0] * 23
        self._speaker, self._speaking = speaker, False
        self._early = False  # the answer is being read aloud while it is still being written
        if speaker:
            speaker.level.connect(self._hear)
            speaker.done.connect(self._spoke)
        self._hint = ""
        self._monitor, self.updates = monitor, updates
        self._build_menu()
        self._close_menu = QTimer(self, singleShot=True, interval=900, timeout=self._left)
        self._collapse = QTimer(self, singleShot=True, interval=2400, timeout=lambda: self.go(IDLE))
        self._shrink = QTimer(self, singleShot=True, interval=2200, timeout=lambda: self.go(BUSY))
        QTimer(self, interval=1000, timeout=self._yield_to_full_screen).start()
        # Where the person put it: middle and top of the small capsule, as parts of the screen.
        self._home, self._screen_name = self._load_place()
        self._drag = None  # where the mouse and the capsule were when the button went down
        self._dragging = False
        self._glide = QVariantAnimation(self, duration=420, easingCurve=QEasingCurve.OutCubic)
        self._glide.valueChanged.connect(self._glided)
        self._timer.timeout.connect(self._stay_inside)
        app = QGuiApplication.instance()
        for change in (app.primaryScreenChanged, app.screenAdded, app.screenRemoved):
            change.connect(self.place)
        self.place()
        self._agenda, self._discord, self._agent = calendar, discord, agent
        if agent is None:
            self.agent_btn.label = "Sessões"
        self._settings: Settings | None = None
        self.keys = Shortcut()
        self.keys.pressed.connect(self.shortcut)
        self._looking: str | None = None  # the Claude session opened in the panel
        self._first = 0  # the first line shown, when there are more than fit
        self._load_logo()
        self._sources = [x for x in (media, downloads, calendar, discord, agent, claude, mail, tunes, monitor, updates) if x]
        self._make_writer, self._make_photo = make_writer, make_photo
        self._mail, self._make_answer, self._answers = mail, make_answer, []
        if mail:
            mail.arrived.connect(self.mail_came)
            mail.connected.connect(self._mail_answered)
        self._spotify = tunes
        if tunes:
            tunes.playlists.connect(self._playlists_came)
            tunes.coming.connect(self._next_came)
            tunes.cover.connect(self._cover_came)
            tunes.connected.connect(self._spotify_answered)
            tunes.trouble.connect(self._spotify_trouble)
        if claude:
            claude.changed.connect(self.claude_changed)
            claude.done.connect(self.claude_done)
            claude.waiting.connect(self.claude_waits)
        if agent:
            agent.busy.connect(self.agent_busy)
            agent.done.connect(self.agent_done)
        if discord:
            discord.changed.connect(self.call_changed)
            discord.avatar.connect(self._face_came)
            discord.connected.connect(self._discord_answered)
        if media:
            media.changed.connect(self.play_changed)
            media.message.connect(self.message_came)
            media.listening.connect(lambda state: setattr(self, "hearing", state))
        if downloads:
            downloads.progress.connect(self.download_changed)
            downloads.done.connect(self.download_done)
            downloads.copies.connect(self.copy_changed)
        if updates:
            updates.found.connect(self.update_found)
        if monitor:
            monitor.read.connect(self.gauges.show_reading)
        if calendar:
            calendar.loaded.connect(self.events_loaded)
        for source in self._sources:
            source.start()

    # ---- layout ----
    def _build_menu(self) -> None:
        self._build_extras()
        self.menu = QWidget(self)
        self.menu.setGeometry(int((self.width() - _PANEL[0]) / 2), TOP, int(_PANEL[0]), int(_PANEL[1]))
        self.menu.setStyleSheet(_STYLE)
        touch = TouchButton
        key = lambda code: lambda: controls.press_media_key(code)
        self.previous_btn = touch(_ICONS["previous"], "Música anterior", key(controls.PREVIOUS), "bare", size=22)
        self.play_btn = touch(_ICONS["play"], "Tocar ou pausar", key(controls.PLAY_PAUSE), "bare", size=32)
        self.next_btn = touch(_ICONS["next"], "Próxima música", key(controls.NEXT), "bare", size=22)
        self.mute_btn = touch(_ICONS["volume"], "Silenciar", self._toggle_mute, "bare", size=16)
        self.slider = QSlider(Qt.Horizontal, minimum=0, maximum=100, focusPolicy=Qt.NoFocus)
        self.slider.setAccessibleName("Volume")
        self.slider.valueChanged.connect(self._set_volume)
        self.timer_btn = touch(_ICONS["timer"], "Abrir o timer", lambda: self.go(TIMER), "round", "Timer")
        self.agenda_btn = touch(_ICONS["calendar"], "Próximo compromisso", self.show_agenda, "round", "Agenda")
        self.talk_btn = touch(_ICONS["talk"], "Falar com a ilha", lambda: self.talk(), "main", "Falar", 26)
        self.lock_btn = touch(_ICONS["lock"], "Bloquear o PC", self._lock, "round", "Bloquear")
        self.discord_btn = touch("", "Chamada do Discord", self.show_call, "round", "Discord", draw=self._draw_discord)
        self.agent_btn = touch("", "O que as IAs estão fazendo", self.show_agent, "round", "Antigravity", draw=self._draw_agent)
        self.spotify_btn = touch("", "Playlists e próximas músicas", self.open_spotify, "round", "Spotify", draw=self._draw_spotify)
        self.chat_btn = touch(_ICONS["chat"], "Conversar por escrito", lambda: self.open_chat(), "round", "Chat")
        self.people_btn = touch("", "Conversas do WhatsApp", lambda: self.open_chats(), "round", "WhatsApp", draw=self._draw_whatsapp)
        self.focus_btn = touch(_ICONS["focus"], "Começar ou encerrar 25 minutos sem avisos",
                               lambda: self.start_focus(0 if self._focus else 1500), "round", "Foco")
        self.day_btn = touch(_ICONS["day"], "Resumo do dia", lambda: self.day_summary(), "round", "Resumo")
        self.accounts_btn = touch(_ICONS["accounts"], "Conectar contas", lambda: self.show_accounts(), "round", "Contas")
        self.color_btn = touch(_ICONS["color"], "Cor da ilha", lambda: self._pick_theme(), "round", "Cor")
        self.tray_btn = touch(_ICONS["tray"], "Arquivos guardados na ilha", lambda: self.go(TRAY), "round", "Bandeja")
        self.copies_btn = touch(_ICONS["copies"], "O que foi copiado há pouco", lambda: self.go(COPIES), "round", "Copiados")
        self.pc_btn = touch(_ICONS["pc"], "Processador, memória, disco e bateria", lambda: self.go(PC), "round", "Meu PC")
        self.shot_btn = touch(_ICONS["shot"], "Escolher uma parte da tela para ler ou explicar", lambda: self.capture(), "round", "Capturar")
        self.more_btn = touch(_ICONS["more"], "Mais funções", lambda: self.go(MORE), "bare", size=18)
        self._buttons = {"timer": self.timer_btn, "agenda": self.agenda_btn, "discord": self.discord_btn, "spotify": self.spotify_btn,
                         botoes.TALK: self.talk_btn, "agent": self.agent_btn, "lock": self.lock_btn, "chat": self.chat_btn,
                         "people": self.people_btn, "focus": self.focus_btn, "day": self.day_btn, "accounts": self.accounts_btn,
                         "color": self.color_btn, "tray": self.tray_btn, "copies": self.copies_btn, "pc": self.pc_btn,
                         "shot": self.shot_btn}
        self._order, self._links = botoes.load(self._buttons)
        for key in self._links:
            self._make_link(key)
        self._player_row = (self.previous_btn, self.play_btn, self.next_btn)
        for w in (*self._player_row, self.mute_btn, self.slider, self.more_btn, *self._buttons.values()):
            w.setParent(self.menu)
        self._arrange()
        self.timer_page = QWidget(self)
        wide, tall, _ = _SIZES[TIMER]
        self.timer_page.setGeometry(int((self.width() - wide) / 2), TOP, int(wide), int(tall))
        self.timer_page.setStyleSheet(_STYLE)
        chips = [touch(str(m), f"Timer de {m} minutos", lambda _=False, m=m: self.start_timer(m * 60), "pill", size=15)
                 for m in (1, 5, 10, 25, 60)]
        chips.append(touch("Foco", "25 minutos sem avisos", lambda: self.start_focus(25 * 60), "pill", size=14))
        self.pause_btn = touch("Pausar", "Pausar ou continuar o timer", self.pause_timer, "pill", size=14)
        self.cancel_btn = touch("Cancelar", "Cancelar o timer", self.cancel_timer, "pill", size=14)
        self._timer_rows = []
        for widgets in (chips, (self.pause_btn, self.cancel_btn)):
            line = QWidget(self.timer_page)
            line.setGeometry(188, 20, int(wide) - 208, 40)
            row = QHBoxLayout(line)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(8)
            for w in widgets:
                w.setMinimumHeight(40)
                row.addWidget(w)
            self._timer_rows.append(line)
        wide, tall, _ = _SIZES[CALL]
        self.call_page = QWidget(self)
        self.call_page.setGeometry(int((self.width() - wide) / 2), TOP, int(wide), int(tall))
        self.quiet_btn = touch(_ICONS["talk"], "Silenciar ou ativar o seu microfone no Discord", self._toggle_quiet, "round", "Mudo")
        self.deaf_btn = touch(_ICONS["ears"], "Parar de ouvir a chamada, ou voltar", self._toggle_deaf, "round", "Ensurdecer")
        self.leave_btn = touch(_ICONS["leave"], "Sair da chamada", self._leave_call, "round", "Sair")
        self.leave_btn.fill = _RED
        for n, button in enumerate((self.quiet_btn, self.deaf_btn, self.leave_btn)):
            button.setParent(self.call_page)
            button.setGeometry(int(wide) - 24 - 66 * (3 - n), 30, 62, 72)
        self.agent_page = QWidget(self)
        self.agent_page.setGeometry(int((self.width() - wide) / 2), TOP, int(wide), int(_SIZES[AGENT][1]))
        self.dictate_btn = touch(_ICONS["talk"], "Falar um pedido para o Antigravity", self.dictate, "round", "Falar")
        self.write_btn = touch(_ICONS["write"], "Escrever um pedido para o Antigravity", lambda: self.ask_agent(), "round", "Escrever")
        self.open_btn = touch(_ICONS["open"], "Abrir o projeto no Antigravity", self._open_project, "round", "Abrir")
        self.stop_btn = touch(_ICONS["stop"], "Parar o pedido", self._stop_agent, "round", "Parar")
        self.stop_btn.fill = _RED
        for n, button in ((3, self.dictate_btn), (2, self.write_btn), (1, self.open_btn), (2, self.stop_btn)):
            button.setParent(self.agent_page)
            button.setGeometry(int(wide) - 24 - 66 * n, 24, 62, 72)
        self._project_btns = []
        for n in range(3):
            chip = touch("", "", lambda _=False, n=n: self._choose_project(n), "pill", size=13)
            chip.setParent(self.agent_page)
            chip.setGeometry(24 + 126 * n, 54, 120, 40)
            self._project_btns.append(chip)
        self.reply_page = QWidget(self)
        self.reply_page.setGeometry(int((self.width() - wide) / 2), TOP, int(wide), int(_SIZES[REPLY][1]))
        self._idea_btns = []
        for n in range(3):
            idea = touch("", "", lambda _=False, n=n: self._draft(self._letter.ideas[n]), "pill", size=13)
            idea.setParent(self.reply_page)
            idea.setGeometry(24, 90 + 42 * n, int(wide) - 24 - 66 * 3 - 40, 40)
            self._idea_btns.append(idea)
        self.say_btn = touch(_ICONS["talk"], "Falar a resposta", self._dictate_reply, "round", "Falar")
        self.type_btn = touch(_ICONS["write"], "Escrever a resposta", lambda: self._type_reply(), "round", "Escrever")
        self.whats_btn = touch(_ICONS["open"], "Abrir a mensagem no aplicativo ou site", self._open_letter, "round", "Abrir")
        self.send_btn = touch(_ICONS["send"], "Enviar esta resposta", self._send_reply, "round", "Enviar")
        self.send_btn.fill = QColor("#1f9d55")
        self.change_btn = touch(_ICONS["write"], "Mudar o texto", lambda: self._type_reply(self._letter.draft), "round", "Mudar")
        self.back_btn = touch(_ICONS["back"], "Voltar às sugestões", lambda: self._draft(""), "round", "Voltar")
        for n, button in ((3, self.say_btn), (2, self.type_btn), (1, self.whats_btn),
                          (3, self.send_btn), (2, self.change_btn), (1, self.back_btn)):
            button.setParent(self.reply_page)
            button.setGeometry(int(wide) - 24 - 66 * n, 116, 62, 72)
        self.hear_btn = touch(_ICONS["volume"], "Ouvir a mensagem", self._hear_letter, "pill", size=15)
        self.hear_btn.setParent(self.reply_page)
        self.hear_btn.setGeometry(int(wide) - 24 - 44, 18, 44, 40)
        self.chat = Conversation(self, int(wide), int(_SIZES[CHAT][1]), 100)
        self.chat.move(int((self.width() - wide) / 2), TOP)
        self.chat.asked.connect(self._ask_chat)
        self.chat.left.connect(lambda: self.go(IDLE))
        self.chat_talk = touch(_ICONS["talk"], "Falar com a ilha", lambda: self.talk(), "bare", size=18)
        self.chat_send = touch(_ICONS["send"], "Enviar", self.chat.send, "bare", size=18)
        self.chat_close = touch(_ICONS["close"], "Fechar o chat", lambda: self.go(IDLE), "bare", size=12)
        for button, x, y in ((self.chat_talk, 112, 220), (self.chat_send, 68, 220), (self.chat_close, 54, 12)):
            button.setParent(self.chat)
            button.setGeometry(int(wide) - x, y, 40, 40)
        self.chat_people = touch("", "Conversas do WhatsApp", lambda: self.open_chats(), "bare", size=18, draw=self._draw_whatsapp)
        self.chat_people.setParent(self.chat)
        self.chat_people.setGeometry(int(wide) - 54, 54, 40, 40)
        wide, tall, _ = _SIZES[CHATS]
        self.chats_page = QWidget(self)
        self.chats_page.setGeometry(int((self.width() - wide) / 2), TOP, int(wide), int(tall))
        self.people = People(self.chats_page)
        self.people.setGeometry(18, 18, 232, 240)
        self.people.photos = self._photos
        self.people.chosen.connect(self._talk_with)
        self.talk_page = Conversation(self.chats_page, int(wide) - 244, int(tall), 48, 58, "As mensagens que chegarem aparecem aqui")
        self.talk_page.move(244, 0)
        self.talk_page.asked.connect(self._send_to_person)
        self.talk_page.left.connect(lambda: self.go(IDLE))
        self.talk_send = touch(_ICONS["send"], "Enviar pelo WhatsApp", self.talk_page.send, "bare", size=18)
        self.talk_ideas = touch("Sugestões", "Sugerir respostas para a última mensagem", self._ideas_for_person, "pill", size=12)
        self.talk_open = touch(_ICONS["open"], "Abrir o WhatsApp", self._open_whatsapp, "bare", size=15)
        self.talk_close = touch(_ICONS["close"], "Fechar", lambda: self.go(IDLE), "bare", size=12)
        for button, x, y, w in ((self.talk_send, 62, 220, 40), (self.talk_ideas, 202, 14, 92), (self.talk_open, 104, 13, 38), (self.talk_close, 62, 13, 38)):
            button.setParent(self.chats_page)
            button.setGeometry(int(wide) - x, y, w, 40 if y > 100 else 36)
        self.tunes_page = QWidget(self)
        self.tunes_page.setGeometry(int((self.width() - wide) / 2), TOP, int(wide), int(tall))
        self.lists, self.coming = Tunes(self.tunes_page), Tunes(self.tunes_page)
        self.lists.setGeometry(18, 60, 270, 192)
        self.coming.setGeometry(306, 60, 376, 192)
        self._covers: dict[str, QImage] = {}
        self.lists.photos = self.coming.photos = self._covers
        self.lists.chosen.connect(self._play_list)
        self.coming.chosen.connect(self._play_next)
        self.tunes_open = touch(_ICONS["open"], "Abrir o Spotify", self._open_spotify, "bare", size=15)
        self.tunes_close = touch(_ICONS["close"], "Fechar", lambda: self.go(IDLE), "bare", size=12)
        for button, x in ((self.tunes_open, 104), (self.tunes_close, 62)):
            button.setParent(self.tunes_page)
            button.setGeometry(int(wide) - x, 14, 38, 36)
        self._ask_next = QTimer(self, singleShot=True, interval=1500, timeout=lambda: self._spotify.refresh(False))
        self._pages, self._fades = {MENU: self.menu, TIMER: self.timer_page, CALL: self.call_page, AGENT: self.agent_page,
                                    REPLY: self.reply_page, CHAT: self.chat, CHATS: self.chats_page, TUNES: self.tunes_page, **self._new_pages}, {}
        for page in self._pages.values():
            effect = QGraphicsOpacityEffect(page, opacity=0.0)
            page.setGraphicsEffect(effect)
            fade = QPropertyAnimation(effect, b"opacity", self)
            fade.finished.connect(self._faded)
            self._fades[page] = effect, fade
            page.grab()  # loads the icon fonts now, not in the first opening
            page.hide()
        self._reveal = QTimer(self, singleShot=True, interval=90, timeout=self._show_page)

    def _layout(self) -> tuple:
        return _LAYOUT["clock" if not self._song else "video" if self._wide else "song"]

    def _arrange(self) -> None:
        height, left, _, _, player, actions = self._layout()
        right, song = int(_PANEL[0]) - 24, self._song is not None
        for button, x in zip(self._player_row, (0, 48, 96)):
            button.setGeometry(left - 12 + x, player, 48, 48)
            button.setVisible(song)
        sound = left + 150 if song else left
        self.mute_btn.setGeometry(sound, player + 7, 34, 34)
        self.slider.setGeometry(sound + 38, player + 7, right - sound - 38 - 46, 34)
        self.more_btn.setGeometry(right - 38, player + 4, 40, 40)
        row = [self._buttons[key] for key in self._order]
        wide = 56 * (len(row) - 1) + 80
        gap = min(26, (right - left - wide) // max(1, len(row) - 1))
        x = left + (right - left - wide - gap * (len(row) - 1)) // 2
        rest = [button for button in self._buttons.values() if button not in row]
        per_row = 8
        lines = max(1, math.ceil(len(rest) / per_row))
        _SIZES[MORE] = (_SIZES[MORE][0], 24.0 + 82 * lines + 6, 40.0)
        self.more_page.resize(int(_SIZES[MORE][0]), int(_SIZES[MORE][1]))
        for n, button in enumerate(rest):
            line, place = divmod(n, per_row)
            count = min(per_row, len(rest) - line * per_row)
            if button.parent() is not self.more_page:
                button.setParent(self.more_page)
            button.setGeometry(int(_SIZES[MORE][0] / 2 + (place - count / 2) * 82 + 13), 20 + 82 * line, 56, 72)
            button.show()
        for button in row:
            if button.parent() is not self.menu:
                button.setParent(self.menu)
            button.show()
        for button in row:
            main = button is self.talk_btn
            button.setGeometry(x, actions + (0 if main else 8), 80 if main else 56, 88 if main else 72)
            x += button.width() + gap
        self.menu.resize(int(_PANEL[0]), int(height))
        _SIZES[MENU] = (_PANEL[0], height, _PANEL[2])

    def _load_logo(self) -> None:
        for app in (DISCORD, ANTIGRAVITY, CLAUDE):
            icons.of_app(app)  # slow the first time, so not while the menu is opening
        spotify_logo()

    def _draw_logo(self, p: QPainter, app: str, corner: float) -> None:
        logo = icons.of_app(app)
        if logo:
            self._paint_icon(p, logo, QRectF(-13, -13, 26, 26), corner)

    def _draw_discord(self, p: QPainter) -> None:
        self._draw_logo(p, DISCORD, 13)

    def _draw_agent(self, p: QPainter) -> None:
        self._draw_logo(p, ANTIGRAVITY if self._agent else CLAUDE, 6)

    @staticmethod
    def _load_place() -> tuple[QPointF, str]:
        try:
            data = json.loads(POSITION.read_text("utf-8"))
            x, y = float(data["x"]), float(data["y"])
            if 0 <= x <= 1 and 0 <= y <= 1:
                return QPointF(x, y), str(data.get("screen", ""))
        except (OSError, ValueError, KeyError, TypeError):
            pass
        return QPointF(0.5, 0.0), ""

    def _save_place(self) -> None:
        try:
            POSITION.parent.mkdir(parents=True, exist_ok=True)
            POSITION.write_text(json.dumps({"x": self._home.x(), "y": self._home.y(), "screen": self._screen_name}), "utf-8")
        except OSError:
            logging.warning("the island's place could not be saved")

    def _area(self) -> QRect:
        """The part of its screen that the taskbar leaves free. A screen that was unplugged gives way to the main one."""
        screens = {s.name(): s for s in QGuiApplication.screens()}
        return (screens.get(self._screen_name) or QGuiApplication.primaryScreen()).availableGeometry()

    def _spot(self) -> tuple[float, float]:
        """Middle and top of the capsule now: at home, or as far from the edges as its present size needs."""
        area, (w, h, _) = self._area(), self._spring.value
        reach = {1: w / 2, -1: w / 2}
        for name, spring in self._dots.items():
            away, size, opacity = spring.value
            if opacity > 1:
                side = -1 if name == "call" else 1
                reach[side] = max(reach[side], w / 2 + away + size / 2)
        x = area.x() + self._home.x() * area.width()
        y = area.y() + TOP + self._home.y() * area.height()
        x = max(area.x() + reach[-1] + EDGE, min(x, area.x() + area.width() - reach[1] - EDGE))
        return x, max(area.y() + TOP, min(y, area.y() + area.height() - h - EDGE))

    def _stay_inside(self) -> None:
        x, y = self._spot()
        there = QPoint(round(x - self.width() / 2), round(y - TOP))
        if there != self.pos():
            self.move(there)

    def place(self, *_) -> None:
        for screen in QGuiApplication.screens():
            screen.availableGeometryChanged.connect(self._stay_inside, Qt.UniqueConnection)
        self._stay_inside()

    def _glided(self, home: QPointF) -> None:
        self._home = home
        self._stay_inside()

    def move_to(self, x: float, y: float) -> None:
        """Slides to a place given as parts of the screen, and stays there."""
        now, top = self._spot()
        area = self._area()
        self._glide.stop()
        self._glide.setStartValue(QPointF((now - area.x()) / area.width(), (top - TOP - area.y()) / area.height()))
        self._glide.setEndValue(QPointF(x, y))
        self._home = QPointF(x, y)
        self._save_place()
        self._glide.start()

    def _drag_to(self, mouse: QPointF) -> None:
        start, (x, y) = self._drag
        x, y = x + mouse.x() - start.x(), y + mouse.y() - start.y()
        screen = QGuiApplication.screenAt(mouse.toPoint())
        if screen:
            self._screen_name = screen.name()
        area = self._area()
        part_x, part_y = (x - area.x()) / area.width(), (y - TOP - area.y()) / area.height()
        if abs(part_x - 0.5) * area.width() < 24:  # the middle and the top attract it a little
            part_x = 0.5
        if part_y * area.height() < 14:
            part_y = 0.0
        self._home = QPointF(max(0.0, min(1.0, part_x)), max(0.0, min(1.0, part_y)))
        self._stay_inside()

    # ---- animation ----
    def go(self, state: str) -> None:
        self._collapse.stop()
        self._shrink.stop()
        if not (self._early and state in (BUSY, ANSWER)):  # it goes on speaking while the answer appears
            self._hush()
        if state == IDLE and self._queue:
            self._notice, state = self._queue.pop(0), NOTICE
            self._collapse.start(int(self._notice.seconds * 1000))
        if state == IDLE and self._live():
            state = MUSIC
        if self.state != state or state == NOTICE:
            self._old = self._scene()  # drawn fading out under the new one
        self.state = state
        self._take_keyboard(state in (CHAT, CHATS))
        self._entered(state)
        if state in PAGES:
            self._reveal.start()
        else:
            self._reveal.stop()
        for name, page in self._pages.items():
            if name != state and page.isVisible():
                page.setEnabled(False)
                self._fade_to(page, 0.0, 90)
        if state == TIMER:
            self._show_timer_buttons()
        if state == CALL:
            self._show_call_buttons()
        if state == AGENT:
            self._show_agent_buttons()
        if state == REPLY:
            self._show_reply_buttons()
        if state == WORKING:
            self._shrink.start()
        self._t0 = time.monotonic()
        hidden = lambda spring: spring.target[:-1] + (0.0,)
        shown = self._song is not None and (state != MUSIC or self._song_live())
        self._art_at.target = (_VIDEO if self._wide else _ART)[state] if shown and state in _ART else hidden(self._art_at)
        shown = shown and (state != MUSIC or not self._live_text())
        self._bars_at.target = _BARS[state] if shown and state in _BARS else hidden(self._bars_at)
        self._glow.target = (100.0 if self._song and state in (MENU, TRACK) else 0.0,)
        self._place_dot()
        self._animate(_HOVER[state] if state in _HOVER and self.underMouse() and not self._on_dot else _SIZES.get(state, _SCAN))

    def _place_dot(self) -> None:
        """They slide out from behind the small capsule, and back into it when the capsule opens."""
        small = self.state in _HOVER
        if not small:
            self._on_dot = None
        works = bool(self._agent_works() or self._claude_state() != "idle")
        for name, spring in self._dots.items():
            if small and {"chat": True, "call": self._call, "agent": works, "people": self._unread, "tray": self.tray.paths}[name]:
                size = _SIZES[self.state][1]
                before = {"agent": 1, "people": 1 + works, "tray": int(self._call is not None)}.get(name, 0)
                spring.target = (8 + size / 2 + (size + 8) * before, size + (5 if self._on_dot == name else 0), 100.0)
            else:
                spring.target = (-15.0, 12.0, 0.0)

    def _dot(self, name: str = "chat") -> tuple[QPointF, float]:
        """Centre, from the middle of the capsule's top edge, and size."""
        away, size, _ = self._dots[name].value
        x = self._spring.value[0] / 2 + away
        return QPointF(-x if name in ("call", "tray") else x, _SIZES[self.state][1] / 2 if self.state in _HOVER else 15.0), size

    def _is_dot(self, position: QPointF) -> str | None:
        """Which round button is there, if any."""
        for name, spring in self._dots.items():
            centre, size = self._dot(name)
            away = position - QPointF(self.width() / 2, TOP) - centre
            if self.state in _HOVER and spring.target[2] and math.hypot(away.x(), away.y()) <= size / 2 + 3:
                return name
        return None

    def _point(self, position: QPointF) -> None:
        """Only what is under the mouse grows: the capsule or a round button."""
        self._on_dot = self._is_dot(position)
        self._place_dot()
        self._animate(_SIZES[self.state] if self._on_dot else _HOVER[self.state])

    def mouseMoveEvent(self, event):
        if self._drag and event.buttons() & Qt.LeftButton:
            mouse = event.globalPosition()
            if not self._dragging and (mouse - self._drag[0]).manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self.setCursor(Qt.SizeAllCursor)
            if self._dragging:
                self._drag_to(mouse)
        elif self.state in _HOVER and self._is_dot(event.position()) != self._on_dot:
            self._point(event.position())

    def _paint_dot(self, p: QPainter, name: str) -> None:
        opacity = min(1.0, self._dots[name].value[2] / 100)
        if opacity < 0.01:
            return
        centre, size = self._dot(name)
        bright = self._on_dot == name
        p.save()
        p.setOpacity(opacity)
        talking = name == "call" and self._call and any(x.speaking for x in self._call.people)
        ring = QColor(_ORANGE if self._claude_state() == "waiting" else _BLUE)
        ring.setAlphaF(0.55 + 0.45 * math.sin(time.monotonic() * 3.5))
        p.setPen(QPen(_GREEN, 2.2) if talking else QPen(ring, 2.2) if name == "agent" else QPen(QColor(255, 255, 255, 90), 1.2))
        p.setBrush(QColor("#f5f5f7") if bright and name == "chat" else self._skin)
        p.drawEllipse(centre, size / 2, size / 2)
        if name == "people":
            who = next(reversed(self._unread), "")
            if who:
                half = size / 2 - 2
                paint_person(p, who, self._photos.get(who), QRectF(centre.x() - half, centre.y() - half, half * 2, half * 2))
                p.setPen(QPen(self._skin, 1.5))
                p.setBrush(QColor("#25d366"))
                p.drawEllipse(centre + QPointF(size * 0.36, -size * 0.32), 5, 5)
            p.restore()
            return
        logo = icons.of_app({"call": DISCORD, "agent": ANTIGRAVITY if self._agent_works() else CLAUDE}[name]) if name not in ("chat", "tray") else None
        if logo:
            half = size / 2 - (3 if name == "call" else 7)
            self._paint_icon(p, logo, QRectF(centre.x() - half, centre.y() - half, half * 2, half * 2), half)
        else:
            self._symbol(p, QRectF(centre.x() - 15, centre.y() - 14, 30, 30), _ICONS[{"chat": "chat", "tray": "tray", "call": "ears", "agent": "write"}[name]],
                         QColor(Qt.black) if bright and name == "chat" else QColor("#f5f5f7"), max(6, round(size * 0.48)))
        if name == "call" and self._call and self._call.muted:
            self._paint_muted(p, centre + QPointF(size * 0.36, size * 0.36), 6.5)
        p.restore()

    def _paint_muted(self, p: QPainter, centre: QPointF, radius: float) -> None:
        p.setPen(QPen(self._skin, 1.5))
        p.setBrush(_RED)
        p.drawEllipse(centre, radius, radius)
        self._symbol(p, QRectF(centre.x() - radius, centre.y() - radius, radius * 2, radius * 2), _ICONS["mic_off"],
                     QColor(Qt.white), round(radius * 1.3))

    def _rest(self) -> None:
        if self.state in RESTING:
            self.go(IDLE)

    # ---- song ----
    def play_changed(self, song: Song | None, cover: bytes | None, player: str = "") -> None:
        turned = False
        self._player = player
        before, self._song = self._song, song
        new = song is not None and not song.same_as(before)
        if cover:
            image = QImage.fromData(cover)
            if not image.isNull():
                wide = image.width() > image.height() * 1.3
                turned, self._wide = wide != self._wide, wide
                self._set_art(image.scaled(688, 688, Qt.KeepAspectRatio, Qt.SmoothTransformation)
                              if max(image.width(), image.height()) > 688 else image)
        elif new:
            self._set_art(None)
        playing = song is not None and song.playing
        self.play_btn.setText(_ICONS["pause" if playing else "play"])
        if song is None:
            self._forget_song.stop()
        elif playing:
            self._forget_song.stop()
        elif before is not None and before.playing:
            self._forget_song.start()  # paused: stay for a while
        if (before is None) != (song is None) or turned:
            self._arrange()
        if self.state == MENU:
            if new or song is None or turned:
                self.go(MENU)
        elif self.state in RESTING:
            started = playing and (new or not before.playing)
            if new and playing and not self.underMouse() and not self._queue:
                self.go(TRACK)
                self._collapse.start(3600)
            elif started or song is None or turned and self.state == MUSIC:
                self.go(IDLE)
            elif turned and self.state == TRACK:
                self.go(TRACK)
                self._collapse.start(3600)
        if new and self.state == TUNES and self._spotify:
            self._ask_next.start()
        if not self._timer.isActive():
            self._animate(self._spring.target)

    def _set_art(self, image: QImage | None) -> None:
        if image == self._art:
            return
        self._old_art, self._art, self._art_t0 = self._art, image, time.monotonic()
        self._accent = accent(image) if image else QColor("#f5f5f7")
        # Shrunk to a few points and grown again: a cheap, very soft blur.
        self._ambient = image.scaled(5, 5, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).scaled(
            64, 64, Qt.IgnoreAspectRatio, Qt.SmoothTransformation) if image else None

    def _paint_glow(self, p: QPainter, now: float, w: float, h: float) -> None:
        """The cover lights the black glass from behind."""
        light = self._glow.value[0] / 100
        if light < 0.01 or not self._ambient:
            return
        p.save()
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.setOpacity(0.5 * light * _ramp(now, self._art_t0, 0.5))
        p.drawImage(QRectF(-w / 2, 0, w, h), self._ambient)
        p.restore()
        shade = QLinearGradient(0, 0, 0, h)
        shade.setColorAt(0, QColor(0, 0, 0, int(70 * light)))
        shade.setColorAt(0.75, QColor(0, 0, 0, int(215 * light)))
        p.fillRect(QRectF(-w / 2, 0, w, h), shade)

    def _paint_art(self, p: QPainter, now: float, w: float) -> None:
        x, y, width, height, corner, opacity = self._art_at.value
        if opacity <= 1:
            return
        box = QRectF(-w / 2 + x, y, width, height)
        hero = _ramp(width, 230, 110)  # how close the picture is to filling the left of the menu
        shape = QPainterPath()
        shape.addRoundedRect(box, corner, corner)
        p.save()
        p.setClipPath(shape, Qt.IntersectClip)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        mix = _ramp(now, self._art_t0, 0.35)
        for image, part in ((self._old_art, 1 - mix), (self._art, mix)):
            if part <= 0:
                continue
            p.setOpacity(opacity / 100 * part)
            if image:
                scale = max(width / image.width(), height / image.height())
                source = QRectF(0, 0, width / scale, height / scale)
                source.moveCenter(QPointF(image.width() / 2, image.height() / 2))
                p.drawImage(box, image, source)
            else:
                p.fillRect(box, QColor(255, 255, 255, 26))
                app, side = icons.of_app(self._player), height * 0.5
                if app:
                    self._paint_icon(p, app, QRectF(box.center().x() - side / 2, box.center().y() - side / 2, side, side), side * 0.24)
        if hero > 0:
            p.setOpacity(hero * opacity / 100)
            fade = QLinearGradient(box.left(), 0, box.right(), 0)
            fade.setColorAt(0, QColor(0, 0, 0, 0))
            fade.setColorAt(0.6, QColor(0, 0, 0, 25))
            fade.setColorAt(0.84, QColor(0, 0, 0, 170))
            fade.setColorAt(1, QColor(0, 0, 0, 255))
            p.fillRect(box, fade)
        p.restore()
        badge = icons.of_app(self._player) if height > 40 and self._art else None  # which program is playing
        if badge:
            small = (QRectF(box.left() + 20, box.top() + 18, 22, 22) if hero > 0.5
                     else QRectF(box.right() - 15, box.bottom() - 15, 20, 20))
            p.save()
            p.setOpacity(opacity / 100 * min(1.0, (height - 40) / 14) * abs(2 * hero - 1))
            p.setPen(Qt.NoPen)
            p.setBrush(Qt.black)
            p.drawEllipse(small.adjusted(-2, -2, 2, 2))
            self._paint_icon(p, badge, small, 11)
            p.restore()

    def _paint_bars(self, p: QPainter, now: float, w: float) -> None:
        right, middle, scale, opacity = self._bars_at.value
        if opacity > 1:
            p.save()
            p.setOpacity(opacity / 100)
            p.translate(w / 2 - right, middle)
            p.scale(scale / 100, scale / 100)
            p.setPen(Qt.NoPen)
            p.setBrush(self._accent)
            for i in range(5):  # a dance, not a measurement of the sound
                beat = 0.5 + 0.5 * math.sin(now * (6.1 + i * 1.3) + i * 1.9) * math.sin(now * (2.3 + i * 0.4) + i)
                tall = 3 + 12 * beat * self._dance
                p.drawRoundedRect(QRectF(i * 4 - 9.25, -tall / 2, 2.5, tall), 1.25, 1.25)
            p.restore()

    @staticmethod
    def _paint_icon(p: QPainter, image: QImage, box: QRectF, corner: float) -> None:
        shape = QPainterPath()
        shape.addRoundedRect(box, corner, corner)
        p.save()
        p.setClipPath(shape, Qt.IntersectClip)  # Windows gives some icons black corners
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawImage(box, image)
        p.restore()

    @staticmethod
    def _symbol(p: QPainter, box: QRectF, symbol: str, color: QColor, size: int) -> None:
        font = QFont()
        font.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
        font.setPixelSize(size)
        p.setFont(font)
        p.setPen(color)
        p.drawText(box, Qt.AlignCenter, symbol)

    def _paint_live(self, p: QPainter, t: float, w: float, h: float) -> None:
        text = self._live_text()
        if not text:
            return
        kind = ("timer" if self._timer_on() else "calendar" if self._soon() is not None else "copying" if self._copied is not None
                else "download")
        color = {"timer": _ORANGE, "calendar": _RED_SOFT}.get(kind, _BLUE)
        if not self._song_live():
            drop = 2.5 * math.sin(t * 5) if kind == "download" else 0
            self._symbol(p, QRectF(-w / 2 + 8, drop, 22, h), _ICONS[kind], color, 15)
        p.setPen(QColor(color.red(), color.green(), color.blue(), 130 if kind == "timer" and self._timer_left is not None else 255))
        font = self._font(14, QFont.DemiBold)
        font.setFeature(QFont.Tag("tnum"), 1)  # digits of one width, so the text does not shake
        p.setFont(font)
        p.drawText(QRectF(0, 0, w / 2 - 14, h), Qt.AlignVCenter | Qt.AlignRight, text)
        if kind in ("copying", "download") and not self._song_live():
            self._paint_part(p, QRectF(-w / 2 + 38, h / 2 - 2, w - 38 - 24 - QFontMetrics(font).horizontalAdvance(text), 4), t, color)

    def _paint_part(self, p: QPainter, bar: QRectF, t: float, color: QColor) -> None:
        """How much of a copy is done. The size of a download is not known, so there a light only passes by."""
        p.save()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 46))
        p.drawRoundedRect(bar, 2, 2)
        shape = QPainterPath()
        shape.addRoundedRect(bar, 2, 2)
        p.setClipPath(shape, Qt.IntersectClip)
        p.setBrush(color)
        if self._copied is not None:
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(4.0, bar.width() * self._copied), 4), 2, 2)
        else:
            size = bar.width() * 0.4
            p.drawRoundedRect(QRectF(bar.x() - size + (bar.width() + size) * (t * 0.7 % 1), bar.y(), size, 4), 2, 2)
        p.restore()

    def _paint_notice(self, p: QPainter, n: Notice, t: float, w: float) -> None:
        pop = 1 + 0.28 * math.exp(-7 * t) * math.cos(13 * t)  # the icon lands with a small bounce
        p.save()
        p.translate(-w / 2 + 42, 42)
        p.scale(pop, pop)
        box = QRectF(-24, -24, 48, 48)
        if n.person in self._photos:
            paint_person(p, n.person, self._photos[n.person], box)
        elif n.image:
            self._paint_icon(p, n.image, box, 13)
        else:
            tint = QColor(n.color)
            tint.setAlpha(50)
            p.setPen(Qt.NoPen)
            p.setBrush(tint)
            p.drawRoundedRect(box, 13, 13)
            self._symbol(p, box, n.symbol, n.color, 24)
        p.restore()
        width = int(w - 84 - 22)
        long = QFontMetrics(self._font(13)).horizontalAdvance(n.text) > width
        for text, font, color, y, rows in (
                (n.title, self._font(15, QFont.DemiBold), QColor("#f5f5f7"), 10 if long else 19, 1),
                (n.text, self._font(13), QColor(245, 245, 247, 175), 32 if long else 42, 2 if long else 1)):
            p.setFont(font)
            p.setPen(color)
            words = QFontMetrics(font).elidedText(text.replace("\n", " "), Qt.ElideRight, int(width * (1.85 if rows == 2 else 1)))
            p.drawText(QRectF(-w / 2 + 84, y, width, 22 if rows == 1 else 40),
                       Qt.AlignVCenter | Qt.AlignLeft | (Qt.TextWordWrap if rows == 2 else 0), words)

    def _paint_timer(self, p: QPainter, w: float) -> None:
        on, area = self._timer_on(), QRectF(-w / 2 + 28, 0, 150, _SIZES[TIMER][1])
        p.setPen(_ORANGE if on else QColor("#f5f5f7"))
        p.setFont(self._font(36 if on else 17, QFont.DemiBold))
        p.drawText(area if on else area.adjusted(0, 0, 0, -20), Qt.AlignVCenter | Qt.AlignLeft,
                   clock(self._remaining()) if on else "Timer")
        if on and self._focus:
            p.setPen(QColor(245, 245, 247, 160))
            p.setFont(self._font(12))
            p.drawText(area.adjusted(0, 50, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, "Modo foco")
        if not on:
            p.setPen(QColor(245, 245, 247, 160))
            p.setFont(self._font(12))
            p.drawText(area.adjusted(0, 24, 0, 0), Qt.AlignVCenter | Qt.AlignLeft, "Escolha os minutos")

    def _paint_names(self, p: QPainter, song: Song, w: float, left: float, top: float) -> None:
        width = int(w - left - 70)
        for text, font, color, y in ((song.title, self._font(15, QFont.DemiBold), QColor("#f5f5f7"), top),
                                     (song.artist, self._font(13), QColor(245, 245, 247, 160), top + 23)):
            p.setFont(font)
            p.setPen(color)
            p.drawText(QRectF(-w / 2 + left, y, width, 22), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetrics(font).elidedText(text, Qt.ElideRight, width))

    def _paint_menu(self, p: QPainter, song: Song | None, now: float, w: float) -> None:
        _, left, names, progress, _, actions = self._layout()
        breath = 0.5 + 0.5 * math.sin(now * 2.1)
        centre, reach = QPointF(self.talk_btn.geometry().center().x() + 1 - w / 2, actions + 34), 42 + 6 * breath
        halo = QRadialGradient(centre, reach)
        for at, alpha in ((0.55, 110), (0.75, 46), (1, 0)):
            halo.setColorAt(at, QColor(self._accent.red(), self._accent.green(), self._accent.blue(), alpha))
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(centre, reach, reach)
        if song:
            self._paint_names(p, song, w, left, names)
            self._paint_progress(p, song, w, left, progress)
            return
        today = datetime.now()
        p.setPen(QColor("#f5f5f7"))
        p.setFont(self._font(54, QFont.Light))
        p.drawText(QRectF(-w / 2 + 16, 32, 280, 58), Qt.AlignCenter, f"{today:%H:%M}")
        p.setPen(QColor(245, 245, 247, 160))
        p.setFont(self._font(13))
        p.drawText(QRectF(-w / 2 + 16, 92, 280, 20), Qt.AlignCenter,
                   f"{_DAYS[today.weekday()]}, {today.day} de {_MONTHS[today.month - 1]}")

    def _paint_progress(self, p: QPainter, song: Song, w: float, left: float, y: float) -> None:
        if song.duration <= 0:
            return  # live streams have no end
        at, full, x = song.now(), w - left - 24, -w / 2 + left
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 46))
        p.drawRoundedRect(QRectF(x, y - 2, full, 4), 2, 2)
        p.setBrush(QColor("#f5f5f7"))
        p.drawRoundedRect(QRectF(x, y - 2, max(4.0, full * at / song.duration), 4), 2, 2)
        p.setFont(self._font(11))
        p.setPen(QColor(245, 245, 247, 150))
        for text, flag in ((clock(int(at)), Qt.AlignLeft), ("-" + clock(int(song.duration - at)), Qt.AlignRight)):
            p.drawText(QRectF(x, y + 4, full, 16), Qt.AlignVCenter | flag, text)

    def _scene(self) -> tuple:
        return self.state, self._text, self._heard, self._ok, self._t0, self._song, self._notice

    def _animate(self, target: tuple) -> None:
        self._spring.target = target
        self._timer.setInterval(6)
        if not self._timer.isActive():
            self._last_frame = time.monotonic()
            self._timer.start()
        self.update()

    def _show_page(self) -> None:
        page = self._pages.get(self.state)
        if page:
            page.setEnabled(True)
            if not page.isVisible():
                page.show()
                for n, button in enumerate(b for b in page.findChildren(TouchButton) if b.isVisible()):
                    button.enter(0.022 * n)
            page.raise_()
            self._clip_menu()
            self._fade_to(page, 1.0, 170)
            if self.state in (CHAT, CHATS):
                (self.chat if self.state == CHAT else self.talk_page).line.setFocus()

    def _fade_to(self, page: QWidget, opacity: float, duration: int) -> None:
        effect, fade = self._fades[page]
        fade.stop()
        fade.setDuration(duration)
        fade.setStartValue(effect.opacity())
        fade.setEndValue(opacity)
        fade.start()

    def _clip_menu(self) -> None:
        """While the capsule changes, the buttons must not show outside it."""
        w, h, _ = self._spring.value
        for name, page in self._pages.items():
            if page.isVisible():
                full = self._spring.settled and self.state == name
                page.setMask(page.rect() if full else
                             QRect(int((page.width() - w) / 2) + 6, 0, int(w) - 12, max(1, int(h) - 8)))

    def _faded(self) -> None:
        for name, page in self._pages.items():
            if self.state != name and self._fades[page][0].opacity() < 0.01:
                page.hide()

    # ---- what is live ----
    def _song_live(self) -> bool:
        return self._song is not None and (self._song.playing or self._forget_song.isActive())

    def _timer_on(self) -> bool:
        return self._ends_at is not None or self._timer_left is not None

    def _remaining(self) -> float:
        return self._timer_left if self._ends_at is None else self._ends_at - time.time()

    def _live(self) -> bool:
        return self._song_live() or self._timer_on() or self._soon() is not None or self._copied is not None or self._download is not None

    def _live_text(self) -> str:
        """What takes the place of the sound bars in the small capsule."""
        if self._timer_on():
            return clock(self._remaining())
        if (soon := self._soon()) is not None:
            return clock(soon)
        if self._copied is not None:
            return f"{self._copied:.0%}"
        return size_text(self._download[0]) if self._download else ""

    def _refresh(self) -> None:
        """Something live appeared or ended: only a resting capsule changes at once."""
        if self.state in (IDLE, MUSIC):
            self.go(IDLE)

    def _tick(self) -> None:
        if self._ends_at is not None and self._remaining() <= 0:
            self._ends_at = None
            winsound.PlaySound("SystemExclamation", winsound.SND_ALIAS | winsound.SND_ASYNC)
            if self.state == TIMER:
                self.go(IDLE)
            if self._focus:
                self._end_focus("O tempo de foco terminou")
            else:
                self.notify(Notice("Tempo esgotado", "O timer terminou", symbol=_ICONS["timer"], color=_ORANGE, seconds=20))
            self._refresh()
        self._tell_events()
        soon = self._soon() is not None
        if soon != self._was_soon:
            self._was_soon = soon
            self._refresh()
        if self.state == MEET:
            self._show_next()
        if not self._timer_on() and not self._events:
            self._second.stop()
        self.update()

    # ---- notices ----
    @staticmethod
    def _notice_of(title: str, text: str, symbol: str, color: QColor, action, seconds: float) -> Notice:
        return Notice(title, text, symbol=symbol, color=color, action=action, seconds=seconds)

    def notify(self, notice: Notice, can_wait: bool = False) -> None:
        if can_wait and self._focus:
            self._held = self._held[-29:] + [notice]
            return
        self._queue = self._queue[-4:] + [notice]
        if self.state in RESTING:
            self.go(IDLE)

    def message_came(self, app: str, who: str, text: str) -> None:
        self.notify(Notice(who, text, icons.of_app(app), "\ue8bd", QColor("#30d158"),
                           action=lambda: self.open_letter(Letter(app, who, text)), person=who), can_wait=True)
        self._whats, self.heard_at = app, time.time()
        self._keep(who, False, text)
        self._find_photo(who)
        self._recent = [m for m in self._recent[-39:] if m[0] > time.time() - 86400] + [(time.time(), who, text)]
        self._letters[who] = (self._letters.pop(who, []) + [text])[-6:]
        self._latest = Letter(app, who, text)
        while len(self._letters) > 20:
            self._letters.pop(next(iter(self._letters)))

    # ---- WhatsApp conversations ----
    def _keep(self, who: str, mine: bool, text: str) -> None:
        self._talks[who] = (self._talks.pop(who, []) + [(mine, text, time.time())])[-40:]
        while len(self._talks) > 30:
            old = next(iter(self._talks))
            del self._talks[old]
            self._unread.pop(old, None)
        shown = self.state == CHATS and self._with == who
        if not mine and not shown:
            self._unread[who] = self._unread.pop(who, 0) + 1
        if shown:
            self.talk_page.add(text, mine)
        self._list_people()
        if self.state in _HOVER:
            self._place_dot()
            self._animate(self._spring.target)

    def _list_people(self) -> None:
        rows = []
        for who, said in reversed(self._talks.items()):
            mine, text, when = said[-1]
            rows.append((who, ("Você: " if mine else "") + text, f"{datetime.fromtimestamp(when):%H:%M}", self._unread.get(who, 0)))
        self.people.fill(rows, self._with)

    def _find_photo(self, who: str) -> None:
        if who in self._photos:
            return
        job = self._make_photo(who)
        job.found.connect(self._photo_came)
        self._photo_jobs = [j for j in self._photo_jobs if j.isRunning()] + [job]
        job.start()

    def _photo_came(self, who: str, photo: QImage) -> None:
        while len(self._photos) >= 60:
            del self._photos[next(iter(self._photos))]
        self._photos[who] = photo
        self.people.update()
        self.update()

    def open_chats(self, who: str = "") -> None:
        who = who or next(reversed(self._unread), "") or self._with or next(reversed(self._talks), "")
        self.go(CHATS)
        self._talk_with(who)
        if not self.underMouse():
            self._close_menu.start(30000)

    def _talk_with(self, who: str) -> None:
        if who != self._with:
            self.talk_page.line.clear()  # never sent to somebody else by mistake
        self._with = who
        self._unread.pop(who, None)
        self.talk_page.clear()
        for mine, text, _ in self._talks.get(who, []):
            self.talk_page.add(text, mine)
        for w in (self.talk_ideas, self.talk_send, self.talk_page.line):
            w.setVisible(bool(who))
        self.talk_page.line.setPlaceholderText(QFontMetrics(self._font(14)).elidedText(f"Mensagem para {who}", Qt.ElideRight, 290))
        self.talk_page.line.setFocus()
        self._list_people()
        self.update()

    def _send_to_person(self, text: str) -> None:
        if self._listening() or not self._with:
            return  # what was typed stays there
        self.talk_page.line.clear()
        self._letter = Letter(self._whats, self._with, text, ideas=[], draft=text)
        self._send_reply()

    def _ideas_for_person(self) -> None:
        theirs = [text for mine, text, _ in self._talks.get(self._with, []) if not mine]
        if theirs:
            self.open_letter(Letter(self._whats, self._with, theirs[-1]))

    def _open_whatsapp(self) -> None:
        self.go(IDLE)
        try:
            os.startfile("shell:AppsFolder\\" + (self._whats or WHATSAPP))
        except OSError:
            logging.warning("WhatsApp could not be opened")

    def _draw_whatsapp(self, p: QPainter) -> None:
        logo = icons.of_app(WHATSAPP)
        middle = QRectF(-11, -11, 22, 22)
        if logo:
            self._paint_icon(p, logo, middle, 7)
        else:
            self._symbol(p, middle, _ICONS["chat"], QColor("#25d366"), 18)

    def _paint_chats(self, p: QPainter, w: float) -> None:
        p.setPen(QColor(255, 255, 255, 28))
        p.drawLine(QPointF(-w / 2 + 256, 22), QPointF(-w / 2 + 256, 254))
        if not self._with:
            return
        paint_person(p, self._with, self._photos.get(self._with), QRectF(-w / 2 + 268, 16, 32, 32))
        font = self._font(14, QFont.DemiBold)
        p.setFont(font)
        p.setPen(QColor("#f5f5f7"))
        p.drawText(QRectF(-w / 2 + 310, 16, 180, 32), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(font).elidedText(self._with, Qt.ElideRight, 180))

    # ---- Spotify ----
    def open_spotify(self) -> None:
        if not (self._spotify and self._spotify.known()):
            self.go(IDLE)
            self.ask_spotify()
            return
        for part in (self.lists, self.coming):
            if not part.rows:
                part.empty = "Carregando…"
        self.go(TUNES)
        self._spotify.refresh()
        if not self.underMouse():
            self._close_menu.start(30000)

    def ask_spotify(self) -> None:
        if not self._spotify:
            return
        os.startfile(spotify.DASHBOARD)
        text, ok = QInputDialog.getText(
            None, "Conectar o Spotify",
            "Abri no navegador a página do Spotify para criar a sua conexão.\n"
            "O Spotify só permite isso em contas Premium. Lá:\n\n"
            "1. Entre na sua conta e clique em “Create app”.\n"
            "2. Dê o nome Ilha e uma descrição qualquer.\n"
            f"3. Em “Redirect URIs”, adicione   {spotify.REDIRECT}\n"
            "    Se perguntar qual API, marque “Web API”. Leia os termos e salve.\n"
            "4. Copie o “Client ID” e cole aqui.\n\n"
            "É só um código público. Não cole senha nem “Client Secret”.\n"
            "Depois, o Spotify vai pedir para você autorizar no navegador.", QLineEdit.Normal, "", Qt.WindowStaysOnTopHint)
        if not ok or not text.strip():
            return
        number = spotify.valid_id(text)
        if number:
            self._spotify.connect_with(number)
            self._spotify_notice("Quase lá", "Autorize a Ilha na página do Spotify")
        else:
            self._spotify_notice("Código não reconhecido", "O Client ID tem 32 letras e números")

    def _spotify_notice(self, title: str, text: str, action=None) -> None:
        self.notify(Notice(title, text, image=spotify_logo(), symbol="play", color=QColor("#1db954"), action=action))

    def _spotify_answered(self, ok: bool, text: str) -> None:
        self._spotify_notice("Spotify conectado" if ok else "Spotify não conectado",
                             "Clique para ver as suas playlists" if ok else text, self.open_spotify if ok else None)

    def _spotify_trouble(self, text: str) -> None:
        for part in (self.lists, self.coming):
            if not part.rows:
                part.empty = "Não deu para carregar"
                part.update()
        self._spotify_notice("Spotify", text)
        if self.state == TUNES:
            self.go(IDLE)  # which shows the notice

    def _playlists_came(self, found: list) -> None:
        self.lists.empty = "Nenhuma playlist"
        self.lists.fill([(i.uri, i.name, i.about, i.cover, "") for i in found], self.lists.now)

    def _next_came(self, found: list, context: str) -> None:
        self.coming.empty = "Nada na fila. Escolha uma playlist"
        self.coming.fill([(f"{n} {i.uri}", i.name, i.about, i.cover, clock(i.seconds) if i.seconds else "") for n, i in enumerate(found)], "")
        self.lists.now = context
        self.lists.update()

    def _cover_came(self, address: str, image: QImage) -> None:
        while len(self._covers) >= 500:
            del self._covers[next(iter(self._covers))]
        self._covers[address] = image
        self.lists.update()
        self.coming.update()

    def _play_list(self, uri: str) -> None:
        self.lists.now = uri
        self.lists.update()
        self._spotify.play(uri)

    def _play_next(self, key: str) -> None:
        n, uri = key.split(" ", 1)
        self._spotify.play_next(int(n), uri)

    def _open_spotify(self) -> None:
        self.go(IDLE)
        try:
            os.startfile("spotify:")
        except OSError:
            self._spotify_notice("Spotify", "Não achei o Spotify instalado neste PC")

    def _draw_spotify(self, p: QPainter) -> None:
        logo = spotify_logo()
        if logo:
            self._paint_icon(p, logo, QRectF(-13, -13, 26, 26), 13)
        else:
            self._symbol(p, QRectF(-13, -13, 26, 26), _ICONS["play"], QColor("#1db954"), 18)

    def _paint_tunes(self, p: QPainter, w: float) -> None:
        p.setPen(QColor(255, 255, 255, 28))
        p.drawLine(QPointF(-w / 2 + 297, 22), QPointF(-w / 2 + 297, 254))
        logo = spotify_logo()
        if logo:
            self._paint_icon(p, logo, QRectF(-w / 2 + 26, 20, 24, 24), 12)
        p.setFont(self._font(15, QFont.DemiBold))
        p.setPen(QColor("#f5f5f7"))
        for x, title in ((60 if logo else 26, "Playlists"), (314, "A seguir")):
            p.drawText(QRectF(-w / 2 + x, 16, 200, 32), Qt.AlignVCenter | Qt.AlignLeft, title)

    # ---- the written conversation ----
    def _take_keyboard(self, wanted: bool) -> None:
        """The island never takes the keyboard from the program in use, except to type in the chat."""
        window = self.windowHandle()
        if window is None or wanted != bool(window.flags() & Qt.WindowDoesNotAcceptFocus):
            return
        if wanted:
            self._before = controls.window_in_front()
            window.setFlag(Qt.WindowDoesNotAcceptFocus, False)
            window.requestActivate()
        else:
            had = window.isActive()
            window.setFlag(Qt.WindowDoesNotAcceptFocus, True)
            if had and self._before:
                controls.bring_back(self._before)

    def open_chat(self) -> None:
        self.go(CHAT)
        if not self.underMouse():
            self._close_menu.start(30000)

    def _ask_chat(self, text: str) -> None:
        if self._listening():
            return  # what was typed stays there
        self.chat.line.clear()
        self.chat.add(text, True)
        self._balloon, self._said_here = self.chat.add("Pensando…", False), ""
        self._heard, self._again = f"“{text}”", False
        job = self._voice = self._chat_job = self._make_chat(text)
        job.working.connect(self._chat_works)
        job.saying.connect(self._chat_says)
        job.timer.connect(self.start_timer)
        job.focus.connect(self.start_focus)
        job.finished_job.connect(self._chat_answered)
        job.finished.connect(self._voice_gone)
        job.start()

    def _chat_works(self, step: str) -> None:
        """Out of the way while the PC is being controlled."""
        self._say(step)
        if self.state == CHAT:
            self.go(BUSY)

    def _chat_says(self, sentence: str) -> None:
        self._said_here = f"{self._said_here} {sentence}".strip()
        self.chat.write(self._balloon, self._said_here)

    def _chat_answered(self, ok: bool, text: str) -> None:
        if self._voice.paused:
            text = "Pausei porque o mouse ou o teclado foi usado. Escreva “continue” para eu seguir."
        self.chat.write(self._balloon, text)
        if self._again:
            return  # _voice_gone starts listening
        if self.state == BUSY:
            self.open_chat()
        elif self.state != CHAT:
            self.notify(Notice("A ilha respondeu", text, None, _ICONS["chat"], _BLUE, action=self.open_chat))

    # ---- Gmail ----
    def mail_came(self, mail: gmail.Mail) -> None:
        letter = Letter("", mail.who, " · ".join(t for t in (mail.subject, mail.text) if t), mail=mail)
        if not mail.automatic:
            self._latest = letter
        self.notify(Notice(mail.who, mail.subject, None, _ICONS["mail"], _MAIL, action=lambda: self.open_letter(letter)), can_wait=True)

    def ask_gmail(self) -> None:
        if self._mail is None:
            return
        address, ok = QInputDialog.getText(
            None, "Conectar o Gmail",
            "Seu endereço do Gmail:" + ("\n(para desconectar, deixe vazio e confirme)" if self._mail.known() else ""),
            QLineEdit.Normal, "", Qt.WindowStaysOnTopHint)
        if not ok:
            return
        if not address.strip():
            if self._mail.known():
                self._mail.disconnect_account()
                self._mail_answered(True, "Gmail desconectado")
            return
        os.startfile(gmail.PASSWORDS)
        password, ok = QInputDialog.getText(
            None, "Conectar o Gmail",
            "Abri no navegador a página de senhas de app do Google. Lá:\n\n"
            "1. Entre na sua conta, dê o nome Ilha e clique em Criar.\n"
            "2. Copie as 16 letras que aparecem e cole aqui.\n\n"
            "Se a página disser que não está disponível, ligue antes a verificação em duas etapas.\n"
            "Não use a sua senha normal. A senha de app dá acesso aos seus e-mails: ela fica criptografada\n"
            "neste PC, e você pode apagá-la nessa mesma página quando quiser.",
            QLineEdit.Password, "", Qt.WindowStaysOnTopHint)
        if not ok or not password.strip():
            return
        try:
            self._mail.connect_with(address, password)
        except gmail.GmailError as e:
            self._mail_answered(False, str(e))

    def _mail_answered(self, ok: bool, text: str) -> None:
        self.notify(Notice(text if ok else "Gmail", "" if ok else text, None, _ICONS["mail"], _MAIL if ok else _ORANGE,
                           action=None if ok else self.ask_gmail))
        if self._settings and self._settings.isVisible():
            self._settings.accounts.check()

    def _send_mail(self, letter: Letter) -> None:
        job = self._make_answer(letter.mail, letter.draft)

        def done(ok: bool, text: str) -> None:
            if ok:
                letter.draft = ""
                self.notify(Notice("E-mail enviado", f"Para {letter.who}", None, _ICONS["mail"], _MAIL))
            else:  # the text is still there
                self.notify(Notice("E-mail não confirmado", text, None, _ICONS["mail"], _ORANGE, action=lambda: self._reopen(letter)))
        job.done.connect(done)
        self._answers = [a for a in self._answers if a.isRunning()] + [job]
        job.start()
        self.go(IDLE)

    def _reopen(self, letter: Letter) -> None:
        self._letter = letter
        self._show_letter()

    # ---- answering a message ----
    def open_letter(self, letter: Letter) -> None:
        """Only now does Claude see the message, to suggest answers."""
        for old in self._ideas:
            old.cancel()
        self._ideas = [i for i in self._ideas if i.isRunning()]
        self._letter = letter
        if letter.mail and letter.mail.automatic:  # also keeps codes and bills away from Claude
            letter.ideas = []
            self._show_letter()
            return
        ideas = (self._make_ideas(letter.who, [letter.text], True) if letter.mail else
                 self._make_ideas(letter.who, self._letters.get(letter.who, [letter.text])))
        ideas.found.connect(lambda texts: self._ideas_came(letter, texts))
        self._ideas.append(ideas)
        ideas.start()
        self._show_letter()

    def _show_letter(self) -> None:
        self._unread.pop(self._letter.who, None)  # it has been seen
        self._list_people()
        self.go(REPLY)
        if not self.underMouse():
            self._close_menu.start(20000)

    def _ideas_came(self, letter: Letter, texts: list) -> None:
        letter.ideas = texts
        if letter is self._letter and self.state == REPLY:
            self._show_reply_buttons()
            self.update()

    def _show_reply_buttons(self) -> None:
        letter, writing = self._letter, bool(self._letter.draft)
        for button in (self.say_btn, self.type_btn, self.whats_btn):
            button.setVisible(not writing and not (button is not self.whats_btn and letter.mail and letter.mail.automatic))
        for button in (self.send_btn, self.change_btn, self.back_btn):
            button.setVisible(writing)
        self.hear_btn.setVisible(self._speaker is not None and speech.chosen() is not None)
        metrics = QFontMetrics(self._font(13, QFont.DemiBold))
        for n, button in enumerate(self._idea_btns):
            there = not writing and n < len(letter.ideas or [])
            button.setVisible(there)
            if there:
                button.setText(metrics.elidedText(letter.ideas[n], Qt.ElideRight, button.width() - 26))
                button.setToolTip(letter.ideas[n])
                button.setAccessibleName(f"Sugestão: {letter.ideas[n]}")

    def _draft(self, text: str) -> None:
        self._letter.draft = text
        self._show_reply_buttons()
        self.update()

    def _open_letter(self) -> None:
        letter = self._letter
        self.go(IDLE)
        try:
            os.startfile(letter.mail.page if letter.mail else "shell:AppsFolder\\" + letter.app)
        except OSError:
            logging.warning("the message could not be opened")

    def _hear_letter(self) -> None:
        self._hush()
        self._speaker.say(f"{self._letter.who} disse: {self._letter.text[:600]}")

    def _dictate_reply(self) -> None:
        self._start_voice(Dictation, self._dictated_reply)

    def _dictated_reply(self, ok: bool, text: str) -> None:
        if self._again:
            return
        if ok:
            self._letter.draft = text
        self._show_letter()  # shown first: speech can be misheard

    def _type_reply(self, text: str = "") -> None:
        letter = self._letter
        self.go(IDLE)
        text, ok = QInputDialog.getMultiLineText(None, f"Responder a {letter.who}", "Sua resposta:", text, Qt.WindowStaysOnTopHint)
        if ok and text.strip():
            letter.draft = text.strip()
        self._letter = letter
        self._show_letter()

    def _send_reply(self) -> None:
        """The person has just seen this text and to whom it goes."""
        letter = self._letter
        if letter.mail and letter.draft:
            self._send_mail(letter)
            return
        if self._listening() or not letter.draft:
            return
        self._heard = f"Para {letter.who}: “{letter.draft}”"
        self._start_voice(lambda: self._make_voice(order(letter.app, letter.who, letter.draft)),
                          lambda ok, text: self._sent(letter, ok, text), True)
        self._say("Enviando…")

    def _sent(self, letter: Letter, ok: bool, text: str) -> None:
        if ok and not self._voice.paused and text.lstrip("“\"").lower().startswith("enviada"):
            self._keep(letter.who, True, letter.draft)
            letter.draft = ""
        self._answered(ok, text)

    def _paint_reply(self, p: QPainter, w: float) -> None:
        letter, left = self._letter, -w / 2 + 28
        if letter is None:
            return
        logo = icons.of_app(letter.app) if letter.app else None
        if letter.mail:
            tint = QColor(_MAIL)
            tint.setAlpha(50)
            p.setPen(Qt.NoPen)
            p.setBrush(tint)
            p.drawRoundedRect(QRectF(left, 20, 44, 44), 12, 12)
            self._symbol(p, QRectF(left, 20, 44, 44), _ICONS["mail"], _MAIL, 22)
        elif letter.who in self._photos:
            paint_person(p, letter.who, self._photos[letter.who], QRectF(left, 20, 44, 44))
        elif logo:
            self._paint_icon(p, logo, QRectF(left, 20, 44, 44), 12)

        def write(area, font, color, text, rows):
            p.setFont(font)
            p.setPen(color)
            metrics = QFontMetrics(font)
            text = " ".join(text.split())
            flags = Qt.AlignLeft | (Qt.TextWordWrap | Qt.AlignTop if rows > 1 else Qt.AlignVCenter)
            box = QRectF(0, 0, area.width(), 2000).toRect()
            if rows == 1:
                text = metrics.elidedText(text, Qt.ElideRight, int(area.width()))
            cut = text
            while rows > 1 and cut and metrics.boundingRect(box, flags, text).height() > area.height():
                cut = cut[:int(len(cut) * 0.93)]
                text = cut.rstrip() + "…"
            p.drawText(area, flags, text)
        white, dim = QColor("#f5f5f7"), QColor(245, 245, 247, 175)
        write(QRectF(left + 58, 16, w - 180, 20), self._font(14, QFont.DemiBold), white, letter.who, 1)
        write(QRectF(left + 58, 38, w - 180, 40), self._font(13), dim, letter.text, 2)
        wide = w - 28 - 24 - 66 * 3 - 24
        if letter.draft:
            write(QRectF(left, 94, wide, 18), self._font(12), dim,
                  f"Enviar para {letter.mail.address}?" if letter.mail else "Enviar esta resposta?", 1)
            write(QRectF(left, 116, wide, 92), self._font(14), white, letter.draft, 4)
        elif not letter.ideas:
            write(QRectF(left, 128, wide, 44), self._font(13), dim,
                  "Este remetente não recebe respostas." if letter.mail and letter.mail.automatic else
                  "Pensando em respostas…" if letter.ideas is None else "Sem sugestões agora. Fale ou escreva a sua.", 1)

    def download_changed(self, progress) -> None:
        before, self._download = self._download, progress
        if (before is None) != (progress is None):
            self._refresh()
        self.update()

    def download_done(self, path: str) -> None:
        self.notify(Notice(os.path.basename(path), "Download concluído. Clique para ver na pasta", icons.of_file(path),
                           _ICONS["download"], _BLUE,
                           action=lambda: subprocess.Popen(f'explorer /select,"{path}"')), can_wait=True)  # shows it, never runs it

    # ---- Discord ----
    def call_changed(self, call: Call | None) -> None:
        self._call = call
        if self.state == CALL:
            self._show_call_buttons()
            if call is None:
                self.go(IDLE)
        self._place_dot()
        self._animate(self._spring.target)

    def _face_came(self, who: str, picture: bytes) -> None:
        image = QImage.fromData(picture)
        if not image.isNull():
            self._faces[who] = image
            self.update()

    def _show_call_buttons(self) -> None:
        if self._call:
            self.quiet_btn.setText(_ICONS["mic_off" if self._call.muted else "talk"])
            self.quiet_btn.fill = _RED if self._call.muted else None
            self.deaf_btn.fill = _RED if self._call.deaf else None
            self.quiet_btn.update()
            self.deaf_btn.update()

    def _toggle_quiet(self) -> None:
        if self._call:
            self._discord.set_muted(not self._call.muted)

    def _toggle_deaf(self) -> None:
        if self._call:
            self._discord.set_deaf(not self._call.deaf)

    def _leave_call(self) -> None:
        self._discord.leave()

    def _discord_notice(self, title: str, text: str, action=None) -> None:
        self.notify(Notice(title, text, icons.of_app(DISCORD), _ICONS["ears"], _BLUE, action, seconds=9))

    def show_call(self) -> None:
        if self._discord is None:
            return
        if self._call:
            self.go(CALL)
            return
        self.go(IDLE)
        if self._discord.known():
            self._discord_notice("Nenhuma chamada agora", "Clique para abrir o Discord",
                                 lambda: os.startfile("shell:AppsFolder\\" + DISCORD))
        else:
            self.ask_discord()

    def show_accounts(self) -> None:
        self.settings("contas")

    def settings(self, page: str = "", window: int = 0) -> None:
        if self._settings is None:
            self._settings = Settings(self, _PLACES)
        self._settings.open(page, window)

    def update_found(self, version: str) -> None:
        if not atualizar.told(version):
            self.notify(Notice(f"Saiu a versão {version} da ilha", "Clique para atualizar", symbol=_ICONS["update"], color=QColor("#30d158"),
                               action=lambda: self.settings("sobre"), seconds=12), can_wait=True)

    def ask_discord(self) -> None:
        os.startfile(DEVELOPERS)
        text, ok = QInputDialog.getText(
            None, "Conectar o Discord",
            "Abri no navegador a página do Discord para criar a sua conexão. Lá:\n\n"
            "1. Clique em “New Application”, dê o nome Ilha e crie.\n"
            "2. Em “OAuth2”, ligue “Public Client”, adicione em Redirects\n"
            "    http://127.0.0.1   e salve.\n"
            "3. Em “General Information”, copie o “Application ID” e cole aqui.\n\n"
            "É só um número público. Não cole senha, “Client Secret” nem token.\n"
            "Depois, o Discord vai pedir para você autorizar.", QLineEdit.Normal, "", Qt.WindowStaysOnTopHint)
        if not ok or not text.strip():
            return
        number = valid_id(text)
        if number:
            self._discord.connect_with(number)
            self._discord_notice("Quase lá", "Autorize a Ilha na janela do Discord")
        else:
            self._discord_notice("Número não reconhecido", "O Application ID tem de 17 a 20 números")

    def _discord_answered(self, ok: bool, text: str) -> None:
        self._discord_notice("Discord conectado" if ok else "Discord não conectado",
                             "Entre em uma chamada e veja a bolinha ao lado" if ok else text)

    def _paint_call(self, p: QPainter, w: float) -> None:
        call = self._call
        if not call:
            return
        left, count = -w / 2 + 28, len(call.people)
        logo = icons.of_app(DISCORD)
        if logo:
            self._paint_icon(p, logo, QRectF(left, 14, 20, 20), 10)
        font = self._font(14, QFont.DemiBold)
        name = QFontMetrics(font).elidedText(call.name, Qt.ElideRight, 230)
        p.setFont(font)
        p.setPen(QColor("#f5f5f7"))
        p.drawText(QRectF(left + 28, 13, 240, 22), Qt.AlignVCenter | Qt.AlignLeft, name)
        p.setFont(self._font(12))
        p.setPen(QColor(245, 245, 247, 150))
        p.drawText(QRectF(left + 38 + QFontMetrics(font).horizontalAdvance(name), 13, 110, 22), Qt.AlignVCenter | Qt.AlignLeft,
                   "1 pessoa" if count == 1 else f"{count} pessoas")
        shown = call.people if count <= 6 else call.people[:5]
        for n, person in enumerate(shown):
            centre = QPointF(left + 24 + 64 * n, 68)
            ring = self._rings[person.id] = self._rings.get(person.id, 0.0) + (
                (1.0 if person.speaking else 0.0) - self._rings.get(person.id, 0.0)) * 0.3
            if ring > 0.02:
                glow = QColor(_GREEN)
                glow.setAlphaF(min(1.0, ring))
                p.setPen(QPen(glow, 3))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(centre, 21 + 3 * ring, 21 + 3 * ring)
            face = QRectF(centre.x() - 21, centre.y() - 21, 42, 42)
            if person.id in self._faces:
                self._paint_icon(p, self._faces[person.id], face, 21)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(QColor.fromHsv(sum(map(ord, person.id)) * 47 % 360, 110, 150))
                p.drawEllipse(face)
                p.setPen(Qt.white)
                p.setFont(self._font(17, QFont.DemiBold))
                p.drawText(face, Qt.AlignCenter, person.name[:1].upper())
            if person.muted:
                self._paint_muted(p, centre + QPointF(15, 15), 8)
            small = self._font(11)
            p.setFont(small)
            p.setPen(QColor(245, 245, 247, 235 if person.speaking else 160))
            p.drawText(QRectF(centre.x() - 32, 97, 64, 16), Qt.AlignCenter,
                       QFontMetrics(small).elidedText(person.name, Qt.ElideRight, 58))
        if count > len(shown):
            centre = QPointF(left + 24 + 64 * len(shown), 68)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 30))
            p.drawEllipse(centre, 21, 21)
            p.setPen(QColor("#f5f5f7"))
            p.setFont(self._font(14, QFont.DemiBold))
            p.drawText(QRectF(centre.x() - 21, centre.y() - 21, 42, 42), Qt.AlignCenter, f"+{count - len(shown)}")

    # ---- Antigravity ----
    def _agent_works(self) -> bool:
        return self._job is not None or self._busy is not None

    def _agent_changed(self) -> None:
        if self.state == AGENT:
            self._show_agent_buttons()
        self._place_dot()
        self._fit_agent()

    def _fit_agent(self) -> None:
        """As tall as the sessions it shows."""
        lines = max(1, min(_LINES, len(self._agent_lines())))
        self._first = max(0, min(self._first, len(self._agent_lines()) - _LINES))
        _SIZES[AGENT] = (_SIZES[AGENT][0], self._list_top() + 16 + _LINE * lines, 40.0)
        self._animate(_SIZES[AGENT] if self.state == AGENT else self._spring.target)

    def _list_top(self) -> float:
        return 110.0 if self._agent else 48.0  # without Antigravity there are only the sessions

    def _agent_lines(self) -> list[tuple[str, str, str, str]]:
        """(kind, title, text, status) of the sessions or, inside one, of its agents and latest steps."""
        inside = next((s for s in self._claude if s.id == self._looking), None)
        if inside is None:
            texts = {"waiting": "Esperando a sua resposta", "idle": "Livre"}
            return [("session", s.title or s.project or "Conversa", texts.get(s.status, s.step) + (
                "" if not s.agents else f"  ·  {len(s.agents)} agente" + ("s" if len(s.agents) > 1 else "")), s.status)
                for s in self._claude]
        now = {"waiting": "Esperando a sua resposta", "idle": "Livre"}.get(inside.status, inside.step)
        return ([("back", inside.title or inside.project or "Conversa", now, inside.status)]
                + [("agent", a.name, a.step, "busy") for a in inside.agents]
                + [("step", text, "Antes disso", "idle") for text in inside.recent])

    def _press_line(self, position: QPointF) -> bool:
        """A session opens, its first line goes back. False when the click was not on a line."""
        at = (position.y() - TOP - self._list_top() - 4) / _LINE
        lines = self._agent_lines()
        if self.state != AGENT or not 0 <= at < _LINES or self._first + int(at) >= len(lines):
            return False
        n = self._first + int(at)
        if self._looking is None:
            self._looking, self._first = self._claude[n].id, 0
        elif lines[n][0] == "back":
            self._looking, self._first = None, 0
        self._fit_agent()
        return True

    def wheelEvent(self, event):
        if self.state == AGENT:
            self._first += -1 if event.angleDelta().y() > 0 else 1
            self._fit_agent()
        else:
            super().wheelEvent(event)

    def agent_busy(self, title: str | None) -> None:
        self._busy = title
        self._agent_changed()

    def agent_done(self, title: str) -> None:
        self._agent_notice("O Antigravity terminou", title or "Clique para abrir", self._open_editor)

    def _agent_notice(self, title: str, text: str, action=None) -> None:
        self.notify(Notice(title, text, icons.of_app(ANTIGRAVITY), _ICONS["write"], _BLUE, action, seconds=9))

    def _claude_state(self) -> str:
        return self._claude[0].status if self._claude else "idle"  # the one that matters most comes first

    def claude_changed(self, sessions: tuple[Session, ...]) -> None:
        self._claude = sessions
        if self._looking not in {s.id for s in sessions}:
            self._looking = None
        self._place_dot()
        self._fit_agent()

    def _claude_notice(self, title: str, session: Session) -> None:
        self.notify(Notice(title, session.title or session.project, icons.of_app(CLAUDE), _ICONS["chat"], _ORANGE,
                           self._open_editor, seconds=9), can_wait=True)

    def claude_done(self, session: Session) -> None:
        self._claude_notice("O Claude Code terminou", session)

    def claude_waits(self, session: Session) -> None:
        self._claude_notice("O Claude Code precisa de você", session)

    def show_agent(self) -> None:
        if self._agent is None and not self._claude:
            self.go(IDLE)
            self._agent_notice("Nenhuma sessão aberta", "As sessões do Claude Code aparecem aqui")
            return
        self._projects = self._agent.projects() if self._agent else []
        self._looking, self._first = None, 0
        self._fit_agent()
        if self._project not in self._projects:
            self._project = self._projects[0] if self._projects else None
        self.go(AGENT)

    def _show_agent_buttons(self) -> None:
        ours = self._job is not None
        for button in (self.dictate_btn, self.write_btn):
            button.setVisible(not ours and self._agent is not None)
            button.setEnabled(self._project is not None)
        self.stop_btn.setVisible(ours)
        self.open_btn.setVisible(self._agent is not None)
        metrics = QFontMetrics(self._font(13, QFont.DemiBold))
        for n, chip in enumerate(self._project_btns):
            chip.setVisible(n < len(self._projects))
            if n < len(self._projects):
                place = self._projects[n]
                chip.setText(metrics.elidedText(place.name, Qt.ElideRight, 98))
                chip.setToolTip(str(place))
                chip.setAccessibleName(f"Projeto {place.name}")
                chip.fill = QColor("#2f6db5") if place == self._project else None
                chip.setEnabled(not ours)
                chip.update()

    def _choose_project(self, n: int) -> None:
        self._project = self._projects[n]
        self._show_agent_buttons()

    def _open_project(self) -> None:
        self._open_editor(self._project)

    def _open_editor(self, project=None) -> None:
        """Without a project, the window that is already open comes to the front."""
        self.go(IDLE)
        try:
            if self._agent:
                self._agent.open_editor(project)
        except OSError:
            logging.warning("Antigravity could not be opened")

    def dictate(self) -> None:
        if self._job is None and self._project:
            self._start_voice(self._agent.make_dictation, self._dictated)

    def _dictated(self, ok: bool, text: str) -> None:
        if self._again:
            return
        self.go(IDLE)
        if ok:
            QTimer.singleShot(0, lambda: self.ask_agent(text))  # shown first: speech can be misheard
        elif text != "Cancelado":
            self._agent_notice(text, "Clique para falar de novo", self.dictate)

    def ask_agent(self, text: str = "") -> None:
        """Nothing is sent before the person sees the text and presses OK."""
        if self._job is not None or self._project is None:
            return
        project = self._project
        self.go(IDLE)
        text, ok = QInputDialog.getMultiLineText(
            None, f"Pedir ao Antigravity: {project.name}",
            f"Pedido para o projeto {project.name}. Confira o texto antes de enviar.\n"
            "O Antigravity pode mudar arquivos deste projeto.", text, Qt.WindowStaysOnTopHint)
        if not ok or not text.strip() or self._job is not None:
            return
        self._job, self._job_step = self._agent.make_job(project, text.strip()), "Começando…"
        self._job.step.connect(self._agent_step)
        self._job.finished_job.connect(self._agent_answered)
        self._job.finished.connect(self._agent_gone)
        self._job.start()
        self._said = ""
        self._agent_changed()

    def _agent_step(self, text: str) -> None:
        self._job_step = text
        self.update()

    def _agent_answered(self, ok: bool, text: str) -> None:
        self._said = text
        if text != "Cancelado":
            again = lambda: self.go(AGENT)
            self._agent_notice("O Antigravity respondeu" if ok else "O Antigravity parou", text if not ok else "Clique para ler",
                               lambda: self._show_answer(ok, text, reply=again))

    def _agent_gone(self) -> None:
        self._job = None
        self._agent_changed()

    def _stop_agent(self) -> None:
        if self._job:
            self._job_step = "Parando…"
            threading.Thread(target=self._job.cancel, daemon=True).start()
            self.update()

    def _paint_agent(self, p: QPainter, w: float) -> None:
        left = -w / 2 + 28
        if self._agent is None:
            p.setFont(self._font(14, QFont.DemiBold))
            p.setPen(QColor("#f5f5f7"))
            p.drawText(QRectF(left, 15, 300, 22), Qt.AlignVCenter | Qt.AlignLeft, "Sessões do Claude")
            self._paint_claude(p, left, w)
            return
        logo = icons.of_app(ANTIGRAVITY)
        if logo:
            self._paint_icon(p, logo, QRectF(left, 16, 20, 20), 4)
        font = self._font(14, QFont.DemiBold)
        p.setFont(font)
        p.setPen(QColor("#f5f5f7"))
        p.drawText(QRectF(left + 28, 15, 200, 22), Qt.AlignVCenter | Qt.AlignLeft, "Antigravity")
        works = self._agent_works()
        state = self._job_step if self._job else self._busy or (self._said and "Terminou") or (
            "Livre" if self._projects else "Abra um projeto nele primeiro")
        small, x = self._font(12), left + 38 + QFontMetrics(font).horizontalAdvance("Antigravity")
        p.setFont(small)
        p.setPen(_BLUE if works else QColor(245, 245, 247, 150))
        p.drawText(QRectF(x, 15, 250, 22), Qt.AlignVCenter | Qt.AlignLeft,
                   QFontMetrics(small).elidedText(state, Qt.ElideRight, 230))
        self._paint_claude(p, left, w)

    def _paint_claude(self, p: QPainter, left: float, w: float) -> None:
        top, lines = self._list_top(), self._agent_lines()
        if self._agent:
            p.setPen(QPen(QColor(255, 255, 255, 28), 1))
            p.drawLine(QPointF(left, top - 2), QPointF(w / 2 - 28, top - 2))
        if not lines:
            lines = [("session", "Claude Code", "Nenhuma sessão aberta", "idle")]
        bold, small, wide = self._font(13, QFont.DemiBold), self._font(12), w - 56 - 34 - 24
        grey = QColor(245, 245, 247, 150)
        for n, (kind, title, text, status) in enumerate(lines[self._first:self._first + _LINES]):
            y = top + 4 + _LINE * n
            colour = {"busy": _BLUE, "waiting": _ORANGE}.get(status, grey)
            logo = icons.of_app(CLAUDE) if kind == "session" else None
            if logo:
                self._paint_icon(p, logo, QRectF(left, y + 9, 24, 24), 6)
            else:
                symbol = QFont()
                symbol.setFamilies(["Segoe Fluent Icons", "Segoe MDL2 Assets"])
                symbol.setPixelSize(14)
                p.setFont(symbol)
                p.setPen(grey if kind == "step" else QColor("#f5f5f7"))
                p.drawText(QRectF(left, y + 9, 24, 24), Qt.AlignCenter, {"back": "\ue76b", "agent": "\ue99a", "step": "\ue73e"}.get(kind, "\ue8bd"))
            p.setFont(bold)
            p.setPen(grey if kind == "step" else QColor("#f5f5f7"))
            p.drawText(QRectF(left + 34, y + 2, wide, 20), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetrics(bold).elidedText(title, Qt.ElideRight, int(wide)))
            p.setFont(small)
            p.setPen(colour)
            p.drawText(QRectF(left + 34, y + 20, wide, 20), Qt.AlignVCenter | Qt.AlignLeft,
                       QFontMetrics(small).elidedText(text, Qt.ElideRight, int(wide)))
            if status in ("busy", "waiting"):
                light = QColor(colour)
                light.setAlphaF(0.55 + 0.45 * math.sin(time.monotonic() * 3.5 + n))
                p.setPen(Qt.NoPen)
                p.setBrush(light)
                p.drawEllipse(QPointF(w / 2 - 38, y + 21), 4.5, 4.5)
        if len(lines) > _LINES:  # where in the list we are; the wheel moves it
            tall = _LINE * _LINES - 8
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 30))
            p.drawRoundedRect(QRectF(w / 2 - 20, top + 6, 3, tall), 1.5, 1.5)
            p.setBrush(QColor(255, 255, 255, 130))
            p.drawRoundedRect(QRectF(w / 2 - 20, top + 6 + tall * self._first / len(lines), 3, tall * _LINES / len(lines)), 1.5, 1.5)

    # ---- timer ----
    # ---- focus ----
    def start_focus(self, seconds: int = 1500) -> None:
        """A timer during which the island keeps the notices for later. Appointments still come."""
        if not seconds:
            if self._focus:
                self._ends_at = self._timer_left = None
                self._end_focus("Modo foco encerrado")
                self._refresh()
            return
        held = self._held
        self.start_timer(seconds)
        self._focus, self._held = True, held

    def _end_focus(self, title: str) -> None:
        self._focus = False
        held, self._held = self._held, []
        count = len(held)

        def show() -> None:
            self._queue += held[-10:]
            self.go(IDLE)
        text = "Nenhum aviso chegou" if not count else f"{count} aviso{'s' if count > 1 else ''} guardado{'s' if count > 1 else ''}. Clique para ver"
        self.notify(Notice(title, text, symbol=_ICONS["timer"], color=_ORANGE, action=show if held else None, seconds=20))

    # ---- texts and the day, written by Claude ----
    def _write_in_chat(self, title: str, rules: str, text, picture: bytes | None = None, then=lambda ok, answer: answer) -> None:
        """picture: a PNG that Claude also sees. then: what is written instead of the answer."""
        self.chat.add(title, True)
        balloon = self.chat.add("Pensando…", False)
        job = self._make_writer(rules, text, picture) if picture else self._make_writer(rules, text)

        def done(ok: bool, answer: str) -> None:
            answer = then(ok, answer)
            self.chat.write(balloon, answer)
            if self.state != CHAT:
                self.notify(Notice(title, answer, None, _ICONS["chat"], _BLUE, action=self.open_chat))
        job.done.connect(done)
        self._writers = [w for w in self._writers if w.isRunning()] + [job]
        job.start()
        self.open_chat()

    def use_text(self, action: str, window: int) -> None:
        """window: the program the person was using when the menu opened."""
        if window and controls.window_in_front() != window:
            controls.bring_back(window)
        self.copies.quiet = True  # what is taken now was not copied by the person
        QTimer.singleShot(1500, lambda: setattr(self.copies, "quiet", False))
        self._selection = texto.Selection(window)

        def taken(text: str) -> None:
            if not text:
                self.notify(Notice("Nenhum texto selecionado", "Selecione o texto, ou copie com Ctrl + C, e tente de novo",
                                   symbol=_ICONS["write"], color=_ORANGE))
                return
            short = " ".join(text.split())
            self._write_in_chat(f"{action}: “{short[:90]}{'…' if len(short) > 90 else ''}”", texto.ACTIONS[action], text)
        self._selection.taken.connect(taken)

    def day_summary(self) -> None:
        resumo.told(datetime.now().date())
        now = datetime.now().astimezone()
        events = [e for e in self._events if e.start >= now]
        messages = [(who, text) for when, who, text in self._recent if when > time.time() - 86400]
        self._write_in_chat("Resumo do dia", texto.DAY, lambda: resumo.gather(events, messages))

    def _good_morning(self) -> None:
        now = datetime.now()
        if self.state in RESTING and not self._focus and resumo.is_time(now, resumo.idle_seconds()):
            resumo.told(now.date())
            self.notify(Notice("Bom dia", "Clique para ver o resumo do dia", symbol=_ICONS["calendar"], color=_ORANGE,
                               action=self.day_summary, seconds=15))

    # ---- colour ----
    def _set_theme(self, color: QColor) -> None:
        self._skin = temas.save(color)
        self.update()

    def _pick_theme(self) -> None:
        color = QColorDialog.getColor(self._skin, None, "Cor da ilha")
        if color.isValid():
            self._set_theme(color)

    # ---- the round buttons ----
    def _fill_editor(self) -> None:
        if self._settings is None:
            return
        names = {key: self._links[key][0] if key in self._links else button.label for key, button in self._buttons.items()}
        self._settings.editor.fill(self._order, names, self._links)

    def _buttons_changed(self, order: list, again: bool = False) -> None:
        self._order = list(order)
        botoes.save(self._order, self._links)
        self._arrange()
        if again:
            self._fill_editor()

    def _draw_button(self, p: QPainter, key: str) -> None:
        button = self._buttons.get(key)
        if button and button.draw:
            button.draw(p)
        else:
            self._symbol(p, QRectF(-20, -20, 40, 40), button.text() if button else "",
                         QColor(Qt.black) if key == botoes.TALK else QColor("#f5f5f7"), 19)

    def _make_link(self, key: str) -> None:
        name, what = self._links[key]
        logo = None if what.startswith("http") else icons.of_file(what)
        label = QFontMetrics(self._font(11)).elidedText(name, Qt.ElideRight, 54)
        button = TouchButton(_ICONS["site" if what.startswith("http") else "open"], f"Abrir {name}", lambda: self._open_link(key), "round", label,
                             draw=(lambda p: self._paint_icon(p, logo, QRectF(-13, -13, 26, 26), 6)) if logo else None)
        button.setParent(self.menu)
        self._buttons[key] = button

    def _open_link(self, key: str) -> None:
        name, what = self._links[key]
        self.go(IDLE)
        try:
            botoes.open_target(what)
        except OSError:
            self.notify(Notice(name, "Não consegui abrir. O programa mudou de lugar?", symbol="open"))

    def _add_program(self) -> None:
        start = os.path.expandvars(r"%ProgramData%\Microsoft\Windows\Start Menu\Programs")
        path, _ = QFileDialog.getOpenFileName(None, "Escolha o programa", start, "Programas (*.exe *.lnk)", options=QFileDialog.DontResolveSymlinks)
        if path:
            self._add_link(Path(path).stem, str(Path(path)))

    def _add_site(self) -> None:
        text, ok = QInputDialog.getText(None, "Novo atalho", "Endereço do site, por exemplo youtube.com", QLineEdit.Normal, "", Qt.WindowStaysOnTopHint)
        if not ok or not text.strip():
            return
        address = botoes.site(text)
        if not address:
            self._settings.editor.say("Não reconheci esse endereço")
            return
        host = address.split("://", 1)[1].split("/")[0].removeprefix("www.")
        name, ok = QInputDialog.getText(None, "Novo atalho", "Nome do botão", QLineEdit.Normal, host.split(".")[0].capitalize(), Qt.WindowStaysOnTopHint)
        if ok and name.strip():
            self._add_link(name.strip(), address)

    def _add_link(self, name: str, what: str) -> None:
        if not botoes.target(what):
            return
        if len(self._links) >= botoes.MOST_LINKS:
            self._settings.editor.say(f"Cabem {botoes.MOST_LINKS} atalhos seus. Apague um antes")
            return
        key = next(k for n in range(1, 99) if (k := f"link{n}") not in self._links)
        self._links[key] = (name[:40], what)
        self._make_link(key)
        self._buttons_changed(self._order + [key] if len(self._order) < botoes.MOST else self._order, True)

    def _remove_link(self, key: str) -> None:
        self._links.pop(key, None)
        button = self._buttons.pop(key, None)
        self._buttons_changed([k for k in self._order if k != key], True)
        if button:
            button.hide()
            button.deleteLater()

    # ---- plugins ----
    def run_plugin(self, plugin: plugins.Plugin) -> None:
        if not plugin.allowed:
            answer = QMessageBox.warning(
                None, "Permitir este plugin?",
                f"“{plugin.name}” ({plugin.file}) é um programa feito por outra pessoa ou por você.\n\n"
                "Ele pode fazer tudo o que você faz neste PC, como ler e apagar arquivos. Permita só se confia em quem fez.\n"
                "Se o arquivo mudar, a ilha pergunta de novo.", QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes:
                return
            plugins.allow(plugin)
        job = plugins.Running(plugin)
        note = lambda title, text: self.notify(Notice(title, text, symbol=_ICONS["open"], color=_BLUE))
        job.notice.connect(note)
        job.failed.connect(lambda why: note(f"{plugin.name} parou", why))
        job.speak.connect(lambda text: self._speaker and self._speaker.say(text))
        job.show.connect(lambda text: (self.chat.add(text, False), self.open_chat()))
        self._writers = [w for w in self._writers if w.isRunning()] + [job]
        job.start()

    def start_timer(self, seconds: int) -> None:
        if self._focus:
            self._end_focus("Modo foco encerrado")
        self._ends_at, self._timer_left = time.time() + seconds, None
        self._second.start()
        if self.state in PAGES:
            self.go(IDLE)
        else:
            self._refresh()

    def pause_timer(self) -> None:
        if self._ends_at is not None:
            self._timer_left, self._ends_at = self._remaining(), None
        elif self._timer_left is not None:
            self._ends_at, self._timer_left = time.time() + self._timer_left, None
        self._show_timer_buttons()
        self.update()

    def cancel_timer(self) -> None:
        self._ends_at = self._timer_left = None
        if self._focus:
            self._end_focus("Modo foco encerrado")
        self._show_timer_buttons()
        self.go(IDLE)

    def _show_timer_buttons(self) -> None:
        self._timer_rows[0].setVisible(not self._timer_on())
        self._timer_rows[1].setVisible(self._timer_on())
        self.pause_btn.setText("Pausar" if self._ends_at is not None else "Continuar")

    # ---- calendar ----
    def events_loaded(self, events) -> None:
        if events is None:
            return  # keep what was known; it is tried again later
        self._events = events
        if events:
            self._second.start()

    def _tell_events(self) -> None:
        now = datetime.now().astimezone()
        for e in self._events:
            left = (e.start - now).total_seconds()
            for limit, text in ((0, "Começa agora"), (600, f"Começa em {max(1, round(left / 60))} min")):
                if limit - 90 < left <= limit and (e, limit) not in self._told:
                    self._told.add((e, limit))
                    place = agenda.where(e)
                    self.notify(Notice(e.title, text + (f" · {place}" if place else "") + (" · Clique para entrar" if e.link else ""),
                                       symbol=_ICONS["calendar"], color=_RED_SOFT, seconds=12,
                                       action=(lambda e=e: self._enter_call(e.link)) if e.link else lambda: self.go(MEET)))

    def show_agenda(self) -> None:
        if self._agenda is None:
            return
        if agenda.load_address() is None:
            self.go(IDLE)
            self.ask_calendar()
            return
        self.go(MEET)

    def ask_calendar(self) -> None:
        text, ok = QInputDialog.getText(
            None, "Conectar a agenda",
            "Google Agenda no computador: Configurações → sua agenda → Integrar agenda →\n"
            "copie o “Endereço secreto no formato iCal” e cole aqui.\n\n"
            "Ele funciona como uma senha: fica criptografado só neste PC.", QLineEdit.Password)
        if not ok or not text.strip():
            return
        try:
            agenda.save_address(text)
        except ValueError:
            self.notify(Notice("Endereço não reconhecido", "Ele começa com https:// e termina em .ics",
                               symbol=_ICONS["calendar"], color=_ORANGE))
            return
        self._agenda.refresh()
        self.notify(Notice("Agenda conectada", "Aviso 10 minutos antes de cada compromisso", symbol=_ICONS["calendar"],
                           color=_RED_SOFT))

    def paintEvent(self, _):
        now = time.monotonic()
        passed, self._last_frame = now - self._last_frame, now
        springs = (self._spring, self._art_at, self._bars_at, *self._dots.values(), self._glow)
        for spring in springs:
            spring.step(passed)
        playing = self._song is not None and self._song.playing
        self._dance += ((1.0 if playing else 0.0) - self._dance) * min(1.0, passed * 7)
        t = now - self._t0
        calm = t > 0.5 and now - self._art_t0 > 0.5 and all(s.settled for s in springs) and self.state in STILL
        moving = self.state == MUSIC and self._download is not None  # the arrow, and the light that passes by
        moving = moving or self._speaking or self.state in (MENU, CALL, AGENT) or self._dots["agent"].target[2] and self.state in _HOVER  # the light behind the voice button breathes
        if calm and not moving and (not playing and self._dance < 0.02 or self._bars_at.value[-1] < 1):
            self._timer.stop()
        else:  # only the bars moving needs far fewer frames
            self._timer.setInterval(6 if not calm else 16 if self._speaking else 33)
        w, h, r = self._spring.value
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width() / 2, TOP)
        for name in self._dots:
            self._paint_dot(p, name)
        capsule = QPainterPath()
        capsule.addRoundedRect(QRectF(-w / 2, 0, w, h), min(r, h / 2), min(r, h / 2))
        p.setPen(QPen(QColor(255, 255, 255, 90), 1.2))  # or it vanishes over dark title bars
        p.setBrush(self._skin)
        p.drawPath(capsule)
        p.setClipPath(capsule)
        self._paint_glow(p, now, w, h)
        self._paint_art(p, now, w)
        if self._old:
            gone = _ramp(t, 0, 0.1)
            if gone < 1:
                self._paint_scene(p, self._old, now, w, h, 1 - gone)
            else:
                self._old = None
        self._paint_scene(p, self._scene(), now, w, h, _ramp(t, 0.07, 0.18))
        self._paint_bars(p, now, w)

    def _paint_scene(self, p: QPainter, scene: tuple, now: float, w: float, h: float, opacity: float) -> None:
        state, text, heard, ok, since, song, notice = scene
        if opacity <= 0 or (state == TRACK and not song):  # the buttons are widgets
            return
        t = now - since
        p.save()
        p.setOpacity(opacity)
        if state != IDLE:  # what arrives comes closer, what leaves goes past
            entering = scene[4] == self._t0 and state == self.state
            zoom = 0.9 + 0.1 * opacity if entering else 1 + 0.08 * (1 - opacity)
            p.translate(0, h / 2 + (10 * (1 - opacity) if entering else 0))
            p.scale(zoom, zoom)
            p.translate(0, -h / 2)
        if state == MUSIC:
            self._paint_live(p, t, w, h)
        elif state == NOTICE:
            self._paint_notice(p, notice, t, w)
        elif state == TIMER:
            self._paint_timer(p, w)
        elif state == CALL:
            self._paint_call(p, w)
        elif state == AGENT:
            self._paint_agent(p, w)
        elif state == REPLY:
            self._paint_reply(p, w)
        elif state == CHAT:
            pass  # its own widgets show everything
        elif state == CHATS:
            self._paint_chats(p, w)
        elif state == TUNES:
            self._paint_tunes(p, w)
        elif state in extras.SIZES:
            self._title(p, state, w)
        elif state == TRACK:
            self._paint_names(p, song, w, 124 if self._wide else 84, 19)
        elif state == MENU:
            self._paint_menu(p, song, now, w)
        elif state in VOICE:
            self._paint_voice(p, state, text, heard, ok, t, w, h)
        elif state == IDLE:
            p.translate(0, h / 2)
            p.scale(0.21, 0.21)
            self._paint_face(p, t)
        else:
            current, self.state = self.state, state  # the face is drawn according to the state
            p.save()
            p.translate(0, 82)
            p.scale(0.98, 0.98)
            (self._paint_success if state == SUCCESS else self._paint_face)(p, t)
            p.restore()
            self.state = current
            p.setPen(Qt.white)
            p.setFont(self._font(13, QFont.DemiBold))
            p.drawText(QRectF(-_SCAN[0] / 2 + 12, 146, _SCAN[0] - 24, 44), Qt.AlignCenter | Qt.TextWordWrap, text)
        p.restore()

    @staticmethod
    def _font(size: int, weight=QFont.Medium) -> QFont:
        font = QFont("Segoe UI Variable")
        font.setPixelSize(size)
        font.setWeight(weight)
        return font

    def _close_at(self) -> QPointF:
        """Centre of the ×, measured from the middle of the capsule's top edge."""
        w, h, _ = self._spring.target
        return QPointF(w / 2 - 20, h / 2 if h < 50 else 22)

    def _paint_voice(self, p, state, text, heard, ok, t, w, h) -> None:
        white, dim = QColor("#f5f5f7"), QColor(245, 245, 247, 160)

        def write(area, font, color, words, flags=Qt.AlignCenter | Qt.TextWordWrap):
            p.setPen(color)
            p.setFont(font)
            p.drawText(area, flags, words)

        def bars(x, y, levels, step, tall):
            p.setPen(Qt.NoPen)
            p.setBrush(white)
            for i, level in enumerate(levels):
                size = 4 + tall * level
                p.drawRoundedRect(QRectF(x + (i - (len(levels) - 1) / 2) * step - 1.75, y - size / 2, 3.5, size), 1.75, 1.75)

        def wave(count):
            return [0.5 + 0.5 * math.sin(t * 5 - i * 0.8) for i in range(count)]

        if state == BUSY:
            bars(-w / 2 + 28, h / 2, wave(4), 6, 9)
            write(QRectF(-w / 2 + 50, 0, w - 92, h), self._font(13), white, text, Qt.AlignVCenter | Qt.AlignLeft)
        elif state == LISTENING:
            count = len(self._shown)
            self._shown = [a + (b - a) * 0.12 for a, b in zip(self._shown, self._levels)]  # glide between readings
            bars(0, 36, [v * math.sin(math.pi * (i + 1) / (count + 1)) for i, v in enumerate(self._shown)], 7, 36)
            write(QRectF(-w / 2, h - 34, w, 20), self._font(12), dim, text)
        elif state == WORKING:
            font, width = self._font(14), _SIZES[WORKING][0] - 84
            words = QFontMetrics(font).elidedText(heard, Qt.ElideRight, int(width * 1.8))
            write(QRectF(-width / 2, 12, width, h - 60), font, white, words)
            bars(0, h - 38, wave(5), 6, 7)
            write(QRectF(-w / 2, h - 28, w, 18), self._font(12), dim, text)
        else:
            width = _TALK - _ANSWER_MARGIN
            write(QRectF(-width / 2, 14, width, h - 50), self._font(14), white if ok else QColor("#ff9f0a"), text)
            if self._speaking:
                count = len(self._shown)
                self._shown = [a + (b - a) * 0.3 for a, b in zip(self._shown, self._levels)]
                bars(0, h - 21, [v * math.sin(math.pi * (i + 1) / (count + 1)) for i, v in enumerate(self._shown)], 6, 18)
            else:
                write(QRectF(-w / 2, h - 30, w, 18), self._font(12), dim, self._hint)
        c = self._close_at()
        p.setPen(QPen(dim, 1.6, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(c + QPointF(-4, -4), c + QPointF(4, 4))
        p.drawLine(c + QPointF(-4, 4), c + QPointF(4, -4))

    # ---- mouse ----
    def enterEvent(self, event):
        self._close_menu.stop()
        if self.state == NOTICE:
            self._collapse.stop()  # time to read
        if self.state in _HOVER:
            self._point(event.position())

    def leaveEvent(self, _):
        if self.state in _HOVER:
            self._on_dot = None
            self._place_dot()
            self._animate(_SIZES[self.state])
        elif self.state in PAGES:
            self._close_menu.start({REPLY: 8000, CHAT: 30000, CHATS: 30000, TUNES: 6000, TRAY: 2500, COPIES: 2500, PC: 2500, MEET: 2500}.get(self.state, 900))
        elif self.state == NOTICE:
            self._collapse.start(1500)

    def _left(self) -> None:
        if self.slider.isSliderDown():
            self._close_menu.start(900)
        elif self.state == CHAT and (self.chat.line.text() or self._listening()) or self.state == CHATS and self.talk_page.line.text():
            self._close_menu.start(30000)
        elif self.state in PAGES:
            self.go(IDLE)

    def mousePressEvent(self, event):
        """The glass gives way under the finger; letting go springs it into the next screen."""
        if event.button() != Qt.LeftButton:
            return
        self._glide.stop()
        self._drag, self._dragging = (event.globalPosition(), self._spot()), False
        if name := self._is_dot(event.position()):
            away, size, opacity = self._dots[name].target
            self._dots[name].target = (away, size - 9, opacity)
            self._animate(self._spring.target)
        elif self.state in RESTING + (NOTICE, ANSWER):
            w, h, corner = self._spring.target
            self._animate((w * 0.95, h * 0.93, corner))

    def _drop(self, position: QPointF) -> None:
        self._dragging = False
        self.setCursor(Qt.PointingHandCursor)
        self._save_place()
        if self.state in _HOVER:
            self._point(position)
        else:
            self._animate(_SIZES.get(self.state, self._spring.target))

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag = None
            if self._dragging:  # it was moved, not clicked
                self._drop(event.position())
                return
        if event.button() == Qt.RightButton:
            self.settings(window=controls.window_in_front())
        elif event.button() == Qt.LeftButton:
            if name := self._is_dot(event.position()):
                {"chat": self.open_chat, "call": lambda: self.go(CALL), "agent": self.show_agent, "people": self.open_chats, "tray": lambda: self.go(TRAY)}[name]()
            elif self.state == AGENT and self._press_line(event.position()):
                pass
            elif self.state in RESTING:
                self.open_menu()
            elif self.state == NOTICE:
                action = self._notice.action
                self.go(IDLE)
                if action:
                    try:
                        action()
                    except OSError:
                        logging.warning("the notice's program could not be opened")
            elif self.state in (WAITING, SCANNING):
                self._worker.cancel()
            elif self.state in VOICE:
                away = event.position() - QPointF(self.width() / 2, TOP) - self._close_at()
                self._voice_clicked(close=abs(away.x()) < 18 and abs(away.y()) < 18)

    def shortcut(self) -> None:
        """Ctrl + Windows: talk; again: that is all, or listen to something else."""
        if self.state in VOICE:
            self._voice_clicked(close=False)
        elif self.state not in (WAITING, SCANNING):
            self.talk()

    @staticmethod
    def shortcut_on() -> bool:
        return not NO_SHORTCUT.exists()

    def use_shortcut(self, on: bool) -> None:
        NO_SHORTCUT.unlink(missing_ok=True) if on else NO_SHORTCUT.touch()
        self.keys.start() if on else self.keys.stop()

    def _voice_clicked(self, close: bool) -> None:
        if self.state == ANSWER:
            if close:
                self.go(IDLE)
            elif self._reply:
                self._reply()
            else:
                self.talk(voice.CONTINUE if self._voice.paused else None)  # never automatic
        elif close:
            self._again = False
            self._hush()
            self._say("Cancelando…")
            self._voice.cancel()
        elif self.state == LISTENING:
            self._voice.finish_speaking()
        elif not self._again:  # working: stop it and listen to something else
            self._again = True
            self._hush()
            self._say("Um instante…")
            self._voice.cancel()

    def _yield_to_full_screen(self) -> None:
        if self.state in RESTING + (NOTICE,) and not self._shot:
            self.setVisible(not controls.full_screen_app_running())

    # ---- actions ----
    def introduce(self) -> None:
        """Open the menu for a moment at start, so it is clear where the island is."""
        self.open_menu()
        QTimer.singleShot(4000, lambda: None if self.underMouse() else self._left())

    def open_menu(self) -> None:
        if self._volume:
            self._volume.close()
        try:
            self._volume = controls.Volume()  # the output device may have changed
            level = round(self._volume.level * 100)
        except OSError:
            self._volume, level = None, 0
        self.slider.blockSignals(True)  # showing the level must not write it back
        self.slider.setValue(level)
        self.slider.blockSignals(False)
        self.slider.setEnabled(self._volume is not None)
        self.mute_btn.setEnabled(self._volume is not None)
        self._show_mute()
        self.go(MENU)

    def _lock(self) -> None:
        self.go(IDLE)
        if not controls.lock_pc():
            logging.error("Windows refused to lock the session")

    def _audio(self, action) -> None:
        """The device can vanish while the menu is open, for example when unplugging headphones."""
        if self._volume is None:
            return
        try:
            action(self._volume)
        except OSError:
            self._volume = None
            self.slider.setEnabled(False)
            self.mute_btn.setEnabled(False)

    def _set_volume(self, value: int) -> None:
        def change(v):
            v.level = value / 100
            if value and v.muted:
                v.muted = False
        self._audio(change)
        self._show_mute()

    def _toggle_mute(self) -> None:
        def change(v):
            v.muted = not v.muted
        self._audio(change)
        self._show_mute()

    def _show_mute(self) -> None:
        def show(v):
            self.mute_btn.setText(_ICONS["muted" if v.muted else "volume"])
        self._audio(show)

    def talk(self, text: str | None = None) -> None:
        if text and not self._listening():
            self._heard = "Continuando de onde parou"
        self._start_voice(lambda: self._make_voice(text), self._answered, bool(text))

    def _listening(self) -> bool:
        return self._voice is not None and self._voice.isRunning()

    def _start_voice(self, make, answered, given: bool = False) -> None:
        if self._listening():
            return
        self._levels = self._shown = [0.0] * len(self._levels)
        self._again = False
        self._spoken = ""
        self._voice = make()
        self._voice.ready.connect(lambda: self._say("Pode falar"))
        self._voice.level.connect(self._hear)
        self._voice.heard.connect(self._understood)
        self._voice.working.connect(self._say)
        self._voice.saying.connect(self._read_early)
        self._voice.timer.connect(self.start_timer)
        self._voice.focus.connect(self.start_focus)
        self._voice.finished_job.connect(answered)
        self._voice.finished.connect(self._voice_gone)
        self.go(WORKING if given else LISTENING)
        self._say("Pensando…" if given else "Abrindo o microfone…")
        self._voice.start()

    def _hear(self, level: float) -> None:
        # Newest in the middle, moving outwards on both sides.
        half = self._levels[len(self._levels) // 2:]
        half = [half[0] * 0.5 + level * 0.5] + half[:-1]
        self._levels = half[:0:-1] + half

    def _choose_voice(self, name: str | None) -> None:
        speech.choose(name)
        self._hush()
        if name and self._speaker:
            self._speaker.say(f"Oi, eu sou {'o' if name == 'Daniel' else 'a'} {name}.")

    def _read_early(self, sentence: str) -> None:
        if self._speaker and not self._again and self.state in (WORKING, BUSY) and self._speaker.feed(sentence):
            self._early = True

    def _hush(self) -> None:
        self._speaking = self._early = False
        if self._speaker:
            self._speaker.stop()

    def _spoke(self) -> None:
        if self._speaking:
            self._speaking = False
            self._collapse.start(self._reading)
            self.update()

    def _understood(self, text: str) -> None:
        if self._again:
            return
        self.go(WORKING)
        self._heard = f"“{text}”"
        self._spoken = text
        self._say("Pensando…")

    def _voice_gone(self) -> None:
        if self._again:
            self.talk()

    def _answered(self, ok: bool, text: str) -> None:
        if self._again:
            return  # _voice_gone starts listening
        paused = self._voice.paused
        if paused or not ok:
            self._hush()
        if paused:
            text = "Pausei porque o mouse ou o teclado foi usado."
        if self._spoken:  # what was said aloud is in the chat too
            self.chat.add(self._spoken, True)
            self.chat.add(text, False)
            self._spoken = ""
        self._show_answer(ok, text, paused)

    def _show_answer(self, ok: bool, text: str, paused: bool = False, reply=None) -> None:
        """With reply, the answer is somebody else's: it is not read aloud, and a click goes back to them."""
        aloud, self._reply = text, reply
        area = QRectF(0, 0, _TALK - _ANSWER_MARGIN, 1000).toRect()

        def height() -> int:
            return QFontMetrics(self._font(14)).boundingRect(area, Qt.AlignCenter | Qt.TextWordWrap, text).height()
        while height() > 190:  # keep a long answer inside the island
            text = text[:int(len(text) * 0.85)].rstrip(" …") + "…"
        _SIZES[ANSWER] = (_TALK, max(76.0, height() + 56.0), 34.0)
        self.go(ANSWER)
        self._ok = ok
        self._hint = ("Clique para continuar" if paused else "Clique para pedir mais" if reply else
                      "Clique para responder" if text.endswith("?") else "Clique para falar de novo")
        self._say(text)
        waits = paused or reply or aloud.endswith("?")
        self._reading = 20000 if waits else 4000  # after it has been read aloud
        early, self._early = self._early, False
        if early:
            self._speaker.end()
        if early or aloud != "Cancelado" and not reply and self._speaker and self._speaker.say(aloud):
            self._levels = self._shown = [0.0] * len(self._levels)
            self._speaking = True
            self._animate(self._spring.target)
        else:
            self._collapse.start(20000 if waits else min(15000, 4000 + 60 * len(text)))

    def test_face(self) -> None:
        self._say("Preparando…")
        self.go(WAITING)
        if self._worker is None or self._worker.isFinished():
            self._worker = self._make_worker()  # loads the models only when first needed
            self._worker.message.connect(self._say)
            self._worker.camera_on.connect(lambda: self.go(SCANNING))
            self._worker.finished_job.connect(self._tested)
            self._worker.finished.connect(self._worker_gone)
            self._worker.start()
        self._worker.submit("unlock")

    def _say(self, text: str) -> None:
        self._text = text
        self.update()

    def _tested(self, ok: bool, text: str) -> None:
        self._say(text)
        self.go(SUCCESS if ok else FAILED)
        self._collapse.start(2400)

    def _worker_gone(self) -> None:
        if self.state in (WAITING, SCANNING):  # it stopped before giving a result
            self._tested(False, self._text or "Não foi possível testar")

    def _look_for_call(self) -> None:
        """Opening the island again, from its icon, shows the one that is already open."""
        if SHOW.exists():
            SHOW.unlink(missing_ok=True)
            self.show()
            if self.state in RESTING:
                self.introduce()

    def shutdown(self) -> None:
        logging.info("closed")
        self._hush()
        if self._worker and self._worker.isRunning():
            self._worker.stop()
            self._worker.wait(3000)
        if self._voice and self._voice.isRunning():
            self._voice.cancel()
            self._voice.wait(3000)
        if self._job and self._job.isRunning():
            self._job.cancel()
            self._job.wait(3000)
        for job in self._writers:
            if hasattr(job, "cancel"):
                job.cancel()
        for job in self._photo_jobs:
            job.wait(2000)
        for job in self._answers:
            job.wait(5000)  # an answer on its way
        for ideas in self._ideas:
            ideas.cancel()
            ideas.wait(2000)
        for source in self._sources:
            source.stop()
        for source in self._sources:
            source.wait(2000)
        speech.close()
        voice.forget_screens()


def main() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    only_one = QLockFile(str(config.DATA_DIR / "ilha.lock"))
    if not only_one.tryLock(100):
        SHOW.touch()
        return
    if sys.stderr is None:  # opened with Windows, without a console
        try:
            if (config.DATA_DIR / "ilha.log").exists():  # what happened before is still there after reopening
                (config.DATA_DIR / "ilha.log").replace(config.DATA_DIR / "ilha.anterior.log")
        except OSError:
            pass
        try:
            sys.stdout = sys.stderr = open(config.DATA_DIR / "ilha.log", "w", encoding="utf-8", buffering=1)
        except OSError:
            sys.stdout = sys.stderr = open(os.devnull, "w")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    island = DesktopIsland(speaker=speech.Speaker(), media=Media(), downloads=Downloads(), calendar=agenda.Agenda(), discord=Discord(), claude=ClaudeCode(), mail=gmail.Gmail(), tunes=spotify.Spotify(), monitor=Monitor(), updates=atualizar.Updates(),
                           agent=Antigravity() if Antigravity.installed() else None)
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Ilha.Digital")  # not grouped with other Python programs
    app.setWindowIcon(QIcon(str(Path(__file__).with_name("ilha.ico"))))
    controls.name_sound()
    faulthandler.enable()  # a crash leaves its reason in the log
    SHOW.unlink(missing_ok=True)
    called = QTimer(island, interval=700, timeout=island._look_for_call)
    called.start()
    island.show()
    if not NO_SHORTCUT.exists():
        island.keys.start()
    island.copies.use(not copias.OFF.exists())
    QTimer.singleShot(600, island.introduce)
    welcomed = config.DATA_DIR / "contas.visto"
    if not welcomed.exists():  # the first time, show where to connect the accounts
        welcomed.touch()
        QTimer.singleShot(1500, island.show_accounts)
    threading.Thread(target=voice.prepare, daemon=True).start()
    threading.Thread(target=speech.prepare, daemon=True).start()
    code = app.exec()
    island.shutdown()
    only_one.unlock()
    os._exit(code)  # MediaPipe's native shutdown would block for about 40 s


if __name__ == "__main__":
    main()
