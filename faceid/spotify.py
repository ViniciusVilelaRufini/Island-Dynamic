"""Playlists and the next songs, through Spotify's official Web API.

It uses the person's own Spotify application, whose public Client ID is all we ask for. The person signs in on Spotify's
page; the permission granted is kept encrypted for this Windows user and is never logged, nor are songs or playlists.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import platform
import queue
import re
import secrets
import socketserver
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlencode, urlsplit

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage

from .voice import HOME

STORE = HOME / "voz" / "spotify.bin"
DASHBOARD = "https://developer.spotify.com/dashboard"
REDIRECT = "http://127.0.0.1:8000/callback"  # what is registered; Spotify accepts any port on this PC
AUTHORIZE, TOKEN, API = "https://accounts.spotify.com/authorize", "https://accounts.spotify.com/api/token", "https://api.spotify.com/v1"
SCOPES = "playlist-read-private user-read-playback-state user-modify-playback-state"
_PAGE = """<!doctype html><meta charset="utf-8"><title>Ilha</title><body style="font:20px 'Segoe UI';background:#0b0b0c;color:#f5f5f7;
display:grid;place-items:center;height:90vh">{}</body>"""


@dataclass(frozen=True)
class Item:
    """A playlist or a song."""
    uri: str
    name: str
    about: str = ""
    cover: str = ""
    seconds: int = 0


class Refused(Exception):
    """A message that can be shown on the island."""


class _Status(Exception):
    def __init__(self, code: int):
        super().__init__(code)
        self.code = code


def save(data: dict) -> None:
    import win32crypt
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_bytes(win32crypt.CryptProtectData(json.dumps(data).encode(), "spotify", None, None, None, 0))


def load() -> dict:
    import pywintypes
    import win32crypt
    try:
        return json.loads(win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 0)[1])
    except (OSError, pywintypes.error, ValueError):
        return {}


def valid_id(text: str) -> str | None:
    text = text.strip().lower()
    return text if re.fullmatch(r"[0-9a-f]{32}", text) else None


def cover_allowed(address: str) -> bool:
    parts = urlsplit(address)
    return parts.scheme == "https" and (parts.hostname or "").endswith((".scdn.co", ".spotifycdn.com"))


def _cover(images) -> str:
    """The smallest one, which Spotify puts last."""
    address = (images or [{}])[-1].get("url") or ""
    return address if cover_allowed(address) else ""


def playlist(data: dict) -> Item:
    count = (data.get("items") or data.get("tracks") or {}).get("total")
    about = (data.get("owner") or {}).get("display_name") or "" if count is None else "1 música" if count == 1 else f"{count} músicas"
    return Item(data["uri"], data.get("name") or "Sem nome", about, _cover(data.get("images")))


def tune(data: dict) -> Item:
    """A song, or an episode of a podcast."""
    album = data.get("album") or data.get("show") or {}
    about = ", ".join(a.get("name") or "" for a in data.get("artists") or ()) or album.get("name") or ""
    return Item(data["uri"], data.get("name") or "", about, _cover(album.get("images") or data.get("images")), (data.get("duration_ms") or 0) // 1000)


def best_device(devices: list[dict]) -> dict | None:
    """Where it already plays; or else this computer, another computer, anything."""
    able = [d for d in devices if d.get("id") and not d.get("is_restricted")]
    here = platform.node().lower()
    return max(able, default=None, key=lambda d: (bool(d.get("is_active")), str(d.get("name")).lower() == here,
                                                  str(d.get("type")).lower() == "computer"))


class _Return(socketserver.TCPServer):
    """Receives the answer when the browser comes back from Spotify's page. Only this PC can reach it."""

    def __init__(self, state: str):
        self.state, self.code, self.refused = state, None, False
        super().__init__(("127.0.0.1", 0), _Handler)
        self.timeout = 0.5

    def handle_error(self, *_):
        pass  # the browser gave up on that connection


class _Handler(BaseHTTPRequestHandler):
    timeout = 2

    def do_GET(self):
        parts = urlsplit(self.path)
        said = {k: v[0] for k, v in parse_qs(parts.query).items()}
        ours = parts.path == "/callback" and secrets.compare_digest(said.get("state", "").encode(), self.server.state.encode())
        if ours:
            self.server.code, self.server.refused = said.get("code"), "code" not in said
        body = _PAGE.format("Pronto! Pode voltar para a ilha." if ours and self.server.code else "A conexão não foi concluída.").encode()
        self.send_response(200 if ours else 404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass  # the address has the code


def _post(fields: dict) -> dict:
    request = urllib.request.Request(TOKEN, urlencode(fields).encode(),
                                     {"User-Agent": "Ilha/1.0", "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(request, timeout=15) as answer:
        return json.loads(answer.read(1 << 20))


class Spotify(QThread):
    playlists = Signal(list)
    coming = Signal(list, str)  # the next songs, and the playlist or album they come from
    cover = Signal(str, QImage)
    connected = Signal(bool, str)
    trouble = Signal(str)

    def __init__(self):
        super().__init__()
        self._stop, self._orders = threading.Event(), queue.Queue()
        self._attempt, self._quiet_until = 0, 0.0
        self._wanted: list[str] = []
        self._seen: set[str] = set()
        self._next: list[Item] = []
        self._context = ""

    # ---- from the island ----
    @staticmethod
    def known() -> bool:
        return bool(load().get("refresh"))

    def connect_with(self, number: str) -> None:
        self._attempt += 1  # an earlier one stops waiting
        self._orders.put(lambda attempt=self._attempt: self._connect(number, attempt))

    def refresh(self, lists: bool = True) -> None:
        if lists:
            self._orders.put(self._playlists)
        self._orders.put(self._queue)

    def play(self, uri: str) -> None:
        self._orders.put(lambda: self._play({"context_uri": uri}))

    def play_next(self, n: int, uri: str) -> None:
        self._orders.put(lambda: self._jump(n, uri))

    def stop(self) -> None:
        self._stop.set()
        self._orders.put(lambda: None)

    # ---- in the background ----
    def run(self) -> None:
        while not self._stop.is_set():
            try:
                order = self._orders.get(block=not self._wanted)
            except queue.Empty:
                self._fetch(self._wanted.pop(0))  # pictures wait for everything else
                continue
            try:
                order()
            except Refused as e:
                self.trouble.emit(str(e))
            except _Status as e:
                logging.info("spotify: status %s", e.code)
                self.trouble.emit("O Spotify não respondeu direito")
            except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
                logging.info("spotify: %s", type(e).__name__)
                self.trouble.emit("Sem resposta do Spotify. Confira a internet")

    def _connect(self, number: str, attempt: int) -> None:
        proof, state = secrets.token_urlsafe(48), secrets.token_urlsafe(24)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("=")
        try:
            with _Return(state) as server:
                back = REDIRECT.replace("8000", str(server.server_address[1]))
                os.startfile(AUTHORIZE + "?" + urlencode({
                    "client_id": number, "response_type": "code", "redirect_uri": back, "state": state, "scope": SCOPES,
                    "code_challenge_method": "S256", "code_challenge": challenge}))
                end = time.monotonic() + 300
                while not server.code and not server.refused and time.monotonic() < end:
                    server.handle_request()
                    if self._stop.is_set() or attempt != self._attempt:
                        return
                if not server.code:
                    self.connected.emit(False, "A autorização não foi concluída no navegador")
                    return
            self._keep(number, _post({"client_id": number, "grant_type": "authorization_code", "code": server.code,
                                      "redirect_uri": back, "code_verifier": proof}))
        except (OSError, ValueError, KeyError) as e:
            logging.warning("spotify: connecting failed, %s", getattr(e, "code", type(e).__name__))
            self.connected.emit(False, "O Spotify não aceitou a conexão. Confira o Client ID")
            return
        self.connected.emit(True, "")

    @staticmethod
    def _keep(number: str, answer: dict, old: str = "") -> dict:
        data = {"id": number, "access": answer["access_token"], "refresh": answer.get("refresh_token") or old,
                "expires": time.time() + answer.get("expires_in", 3600)}
        save(data)
        return data

    def _access(self, renew: bool = False) -> str:
        data = load()
        if not data.get("refresh"):
            raise Refused("Conecte o Spotify de novo")
        if renew or data["expires"] < time.time() + 60:
            try:
                data = self._keep(data["id"], _post({"client_id": data["id"], "grant_type": "refresh_token",
                                                     "refresh_token": data["refresh"]}), data["refresh"])
            except urllib.error.HTTPError as e:
                logging.warning("spotify: renewal refused with status %s", e.code)
                if e.code == 400:  # after 180 days, or when the person removed the permission
                    save({"id": data["id"]})
                    raise Refused("A permissão do Spotify venceu. Conecte de novo") from None
                raise _Status(e.code) from None
        return data["access"]

    def _api(self, method: str, path: str, body: dict | None = None, again: bool = True) -> dict:
        if time.monotonic() < self._quiet_until:
            raise Refused("O Spotify pediu para esperar um pouco")
        request = urllib.request.Request(API + path, json.dumps(body).encode() if body is not None else None, {
            "Authorization": "Bearer " + self._access(not again), "Content-Type": "application/json", "User-Agent": "Ilha/1.0"}, method=method)
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                text = answer.read(8 << 20)
                return json.loads(text) if method == "GET" and text else {}
        except urllib.error.HTTPError as e:
            if e.code == 401 and again:
                return self._api(method, path, body, False)
            if e.code == 429:
                wait = e.headers.get("Retry-After") or ""
                self._quiet_until = time.monotonic() + (int(wait) if wait.isdigit() else 30)
                raise Refused("O Spotify pediu para esperar um pouco") from None
            raise _Status(e.code) from None

    def _asking(self, path: str) -> dict:
        try:
            return self._api("GET", path)
        except _Status as e:
            if e.code == 403:
                raise Refused("O Spotify não deixou. A conta que criou a conexão precisa ser Premium") from None
            raise

    def _playlists(self) -> None:
        found = []
        for start in range(0, 200, 50):
            page = self._asking(f"/me/playlists?limit=50&offset={start}")
            found += [playlist(x) for x in page["items"] if x]
            if not page.get("next"):
                break
        self.playlists.emit(found)
        self._want(found)

    def _queue(self) -> None:
        self._context = ((self._asking("/me/player") or {}).get("context") or {}).get("uri") or ""
        self._next = [tune(x) for x in self._asking("/me/player/queue").get("queue") or () if x]
        self.coming.emit(self._next, self._context)
        self._want(self._next)

    def _play(self, body: dict) -> None:
        device = best_device(self._asking("/me/player/devices")["devices"]) or self._open_player()
        try:
            self._api("PUT", "/me/player/play" + ("" if device.get("is_active") else "?" + urlencode({"device_id": device["id"]})), body)
        except _Status as e:
            if e.code == 403:
                raise Refused("O Spotify não deixou tocar. Isso precisa de conta Premium") from None
            raise
        self._stop.wait(1.2)  # Spotify takes a moment to know what comes next
        self._queue()

    def _open_player(self) -> dict:
        try:
            os.startfile("spotify:")
        except OSError:
            raise Refused("Abra o Spotify e tente de novo") from None
        for _ in range(8):
            if self._stop.wait(2):
                break
            device = best_device(self._asking("/me/player/devices")["devices"])
            if device:
                return device
        raise Refused("Abra o Spotify e tente de novo")

    def _jump(self, n: int, uri: str) -> None:
        if not (n < len(self._next) and self._next[n].uri == uri):  # the list changed under the click
            self._queue()
            return
        if self._context.startswith(("spotify:playlist:", "spotify:album:")):
            try:
                self._play({"context_uri": self._context, "offset": {"uri": uri}})
                return
            except _Status:
                pass  # a song added by hand is not in the playlist
        self._play({"uris": [t.uri for t in self._next[n:]]})

    def _want(self, items: list[Item]) -> None:
        if len(self._seen) > 400:
            self._seen.clear()  # the island forgets the old pictures too
        new = [i.cover for i in items if i.cover and i.cover not in self._seen]
        self._seen.update(new)
        self._wanted += dict.fromkeys(new)

    def _fetch(self, address: str) -> None:
        try:
            with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Ilha/1.0"}), timeout=8) as answer:
                image = QImage.fromData(answer.read(4 << 20))
        except (OSError, ValueError):
            self._seen.discard(address)
            return
        if not image.isNull():
            self.cover.emit(address, image.scaled(96, 96, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
