"""The current Discord call, through the local connection Discord itself offers to programs on this PC.

It uses the person's own Discord application, whose public number is all we ask for: no password and no secret key.
The permission Discord grants is kept encrypted for this Windows user and is never logged.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import queue
import secrets
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, replace

from PySide6.QtCore import QThread, Signal

from .voice import HOME

STORE = HOME / "voz" / "discord.bin"
PIPE = r"\\.\pipe\discord-ipc-"
TOKEN_URL, REDIRECT = "https://discord.com/api/v10/oauth2/token", "http://127.0.0.1"
SCOPES = ["rpc", "rpc.voice.read", "rpc.voice.write"]  # nothing about messages
IN_CALL = ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE", "VOICE_STATE_DELETE", "SPEAKING_START", "SPEAKING_STOP")


@dataclass(frozen=True)
class Person:
    id: str
    name: str
    avatar: str = ""
    muted: bool = False
    deaf: bool = False
    speaking: bool = False


@dataclass(frozen=True)
class Call:
    name: str
    people: tuple[Person, ...] = ()
    muted: bool = False
    deaf: bool = False


def save(data: dict) -> None:
    import win32crypt
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_bytes(win32crypt.CryptProtectData(json.dumps(data).encode(), "discord", None, None, None, 0))


def load() -> dict:
    import pywintypes
    import win32crypt
    try:
        return json.loads(win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 0)[1])
    except (OSError, pywintypes.error, ValueError):
        return {}


def valid_id(text: str) -> str | None:
    text = text.strip()
    return text if text.isdigit() and 17 <= len(text) <= 20 else None


def _person(data: dict) -> Person:
    user, state = data["user"], data.get("voice_state", {})
    return Person(user["id"], data.get("nick") or user.get("global_name") or user.get("username", ""),
                  user.get("avatar") or "", bool(state.get("self_mute") or state.get("mute")),
                  bool(state.get("self_deaf") or state.get("deaf")))


class Conversation:
    """What Discord says about the call, and what to ask it next. No input or output here."""

    def __init__(self, send):
        self.send, self.channel, self.name = send, None, ""
        self.people: dict[str, Person] = {}
        self.muted = self.deaf = False

    def start(self) -> None:
        for event in ("VOICE_CHANNEL_SELECT", "VOICE_SETTINGS_UPDATE"):
            self.send("SUBSCRIBE", {}, event)
        self.send("GET_VOICE_SETTINGS")
        self.send("GET_SELECTED_VOICE_CHANNEL")

    @property
    def call(self) -> Call | None:
        return Call(self.name, tuple(self.people.values()), self.muted, self.deaf) if self.channel else None

    def _enter(self, channel: dict | None) -> None:
        new = channel["id"] if channel else None
        if self.channel != new:
            for command, where in (("UNSUBSCRIBE", self.channel), ("SUBSCRIBE", new)):
                for event in IN_CALL if where else ():
                    self.send(command, {"channel_id": where}, event)
        self.channel, self.people = new, {}
        if channel:
            self.name = channel.get("name") or "Chamada"
            self.people = {p.id: p for p in map(_person, channel.get("voice_states") or [])}

    def handle(self, message: dict) -> None:
        kind, data = message.get("cmd"), message.get("data") or {}
        event = message.get("evt")
        if event == "ERROR":
            logging.warning("discord: %s refused with code %s", kind, data.get("code"))
        elif kind == "GET_SELECTED_VOICE_CHANNEL":
            self._enter(message.get("data"))
        elif kind in ("GET_VOICE_SETTINGS", "SET_VOICE_SETTINGS") or event == "VOICE_SETTINGS_UPDATE" and kind == "DISPATCH":
            self.muted, self.deaf = bool(data.get("mute", self.muted)), bool(data.get("deaf", self.deaf))
        elif kind != "DISPATCH":
            return
        elif event == "VOICE_CHANNEL_SELECT":
            if data.get("channel_id"):
                self.send("GET_SELECTED_VOICE_CHANNEL")  # brings the name and the people
            else:
                self._enter(None)
        elif event in ("VOICE_STATE_CREATE", "VOICE_STATE_UPDATE") and self.channel:
            p = _person(data)
            old = self.people.get(p.id)
            self.people[p.id] = replace(p, speaking=bool(old and old.speaking and not p.muted))
        elif event == "VOICE_STATE_DELETE":
            self.people.pop(data["user"]["id"], None)
        elif event in ("SPEAKING_START", "SPEAKING_STOP") and data.get("user_id") in self.people:
            who = data["user_id"]
            self.people[who] = replace(self.people[who], speaking=event == "SPEAKING_START")


class Pipe:
    def __init__(self):
        import pywintypes
        import win32file
        self._file, self._handle = win32file, None
        for n in range(10):
            try:
                self._handle = win32file.CreateFile(PIPE + str(n), win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                                                    0, None, win32file.OPEN_EXISTING, 0, None)
                return
            except pywintypes.error:
                continue
        raise OSError("Discord is not open")

    def write(self, code: int, data: dict) -> None:
        body = json.dumps(data).encode()
        self._file.WriteFile(self._handle, struct.pack("<II", code, len(body)) + body)

    def _read(self, size: int) -> bytes:
        data = b""
        while len(data) < size:
            part = self._file.ReadFile(self._handle, size - len(data))[1]
            if not part:
                raise OSError("Discord closed")
            data += part
        return data

    def read(self) -> tuple[int, dict] | None:
        """One message, or None when there is none yet: a waiting read would also block writing."""
        import win32pipe
        if win32pipe.PeekNamedPipe(self._handle, 0)[1] < 8:
            return None
        code, size = struct.unpack("<II", self._read(8))
        return code, json.loads(self._read(size)) if size else {}

    def close(self) -> None:
        self._handle.Close()


def _post(fields: dict) -> dict:
    request = urllib.request.Request(TOKEN_URL, urllib.parse.urlencode(fields).encode(),
                                     {"User-Agent": "Ilha/1.0", "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(request, timeout=20) as answer:
        return json.loads(answer.read(1 << 20))


class Refused(Exception):
    """A message that can be shown on the island."""


class Discord(QThread):
    changed = Signal(object)  # Call or None
    avatar = Signal(str, bytes)
    connected = Signal(bool, str)  # the result of connecting for the first time

    def __init__(self):
        super().__init__()
        self._stop, self._wake, self._ask = threading.Event(), threading.Event(), False
        self._orders: queue.Queue = queue.Queue()
        self._pictures: set[str] = set()

    # ---- from the island ----
    def connect_with(self, number: str) -> None:
        save({"id": number})
        self._ask = True
        self._wake.set()

    @staticmethod
    def known() -> bool:
        return bool(load().get("access"))

    def set_muted(self, muted: bool) -> None:
        self._orders.put(("SET_VOICE_SETTINGS", {"mute": muted}))

    def set_deaf(self, deaf: bool) -> None:
        self._orders.put(("SET_VOICE_SETTINGS", {"deaf": deaf}))

    def leave(self) -> None:
        self._orders.put(("SELECT_VOICE_CHANNEL", {"channel_id": None}))

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()

    # ---- the connection ----
    def run(self) -> None:
        import pywintypes
        while not self._stop.is_set():
            self._wake.clear()
            data, first = load(), self._ask
            if data.get("id") and (first or data.get("access")):
                self._ask = False
                pipe = None
                try:
                    pipe = Pipe()
                    self._session(pipe, data, first)
                except Refused as e:
                    self.connected.emit(False, str(e))
                except (OSError, ValueError, KeyError, pywintypes.error) as e:
                    if pipe is not None:  # being closed is nothing to write down every few seconds
                        logging.info("discord: %s", type(e).__name__)
                    if first:
                        self.connected.emit(False, "Abra o Discord e tente de novo" if pipe is None
                                            else "O Discord não aceitou a conexão")
                finally:
                    if pipe:
                        pipe.close()
                        self.changed.emit(None)
            self._wake.wait(8)  # Discord may be opened later

    def _send(self, pipe: Pipe, command: str, args: dict | None = None, event: str | None = None) -> None:
        pipe.write(1, {"nonce": str(uuid.uuid4()), "cmd": command, "args": args or {}, **({"evt": event} if event else {})})

    def _wait_for(self, pipe: Pipe, command: str, seconds: float) -> dict:
        end = time.monotonic() + seconds
        while time.monotonic() < end and not self._stop.is_set() and not self._ask:
            got = pipe.read()
            if got is None:
                time.sleep(0.05)
                continue
            code, message = got
            if code == 3:
                pipe.write(4, message)
            elif code == 2:
                raise Refused("O Discord não reconheceu esse número" if message.get("code") == 4000
                              else "O Discord fechou a conexão")
            elif message.get("cmd") == command or message.get("evt") == command:
                return message
        raise Refused("O Discord não respondeu a tempo")

    def _session(self, pipe: Pipe, data: dict, first: bool) -> None:
        pipe.write(0, {"v": 1, "client_id": data["id"]})
        self._wait_for(pipe, "READY", 10)
        if first:
            data = self._authorize(pipe, data["id"])
        elif data.get("expires", 0) < time.time() + 3600:
            data = self._renew(data)
        self._send(pipe, "AUTHENTICATE", {"access_token": data["access"]})
        if self._wait_for(pipe, "AUTHENTICATE", 15).get("evt") == "ERROR":
            save({"id": data["id"]})  # permission withdrawn: ask again only when the person wants to
            raise Refused("Conecte o Discord de novo")
        if first:
            self.connected.emit(True, "")
        while not self._orders.empty():  # clicks from before the connection
            self._orders.get_nowait()
        talk = Conversation(lambda command, args=None, event=None: self._send(pipe, command, args, event))
        talk.start()
        last = None
        while not self._stop.is_set() and not self._ask:
            idle = True
            while not self._orders.empty():
                self._send(pipe, *self._orders.get_nowait())
            while (got := pipe.read()) is not None:
                idle = False
                code, message = got
                if code == 3:
                    pipe.write(4, message)
                elif code == 2:
                    return
                else:
                    talk.handle(message)
            if talk.call != last:
                last = talk.call
                self.changed.emit(last)
                for person in last.people if last else ():
                    self._picture(person)
            if idle:
                time.sleep(0.05)

    def _authorize(self, pipe: Pipe, number: str) -> dict:
        proof = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(proof.encode()).digest()).decode().rstrip("=")
        self._send(pipe, "AUTHORIZE", {"client_id": number, "scopes": SCOPES, "response_type": "code",
                                       "code_challenge": challenge, "code_challenge_method": "S256"})
        answer = self._wait_for(pipe, "AUTHORIZE", 180)  # the person decides inside Discord
        if answer.get("evt") == "ERROR":
            logging.warning("discord: authorization refused with code %s", answer.get("data", {}).get("code"))
            raise Refused("A autorização não foi concluída no Discord")
        try:
            return self._keep(number, _post({"client_id": number, "grant_type": "authorization_code",
                                             "code": answer["data"]["code"], "code_verifier": proof,
                                             "redirect_uri": REDIRECT}))
        except urllib.error.HTTPError as e:
            logging.warning("discord: token refused with status %s", e.code)
            raise Refused("Confira o endereço http://127.0.0.1 na página OAuth2") from None

    def _renew(self, data: dict) -> dict:
        try:
            return self._keep(data["id"], _post({"client_id": data["id"], "grant_type": "refresh_token",
                                                 "refresh_token": data["refresh"]}))
        except urllib.error.HTTPError as e:
            logging.warning("discord: renewal refused with status %s", e.code)
            if data.get("expires", 0) > time.time():
                return data
            save({"id": data["id"]})
            raise Refused("A permissão do Discord venceu. Conecte de novo") from None

    @staticmethod
    def _keep(number: str, answer: dict) -> dict:
        data = {"id": number, "access": answer["access_token"], "refresh": answer.get("refresh_token", ""),
                "expires": time.time() + answer.get("expires_in", 0)}
        save(data)
        return data

    def _picture(self, person: Person) -> None:
        key = person.id + person.avatar
        if not person.avatar or not person.id.isdigit() or not person.avatar.isalnum() and "_" not in person.avatar \
                or key in self._pictures:
            return
        self._pictures.add(key)

        def fetch():
            address = f"https://cdn.discordapp.com/avatars/{person.id}/{urllib.parse.quote(person.avatar)}.png?size=128"
            try:
                with urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Ilha/1.0"}),
                                            timeout=15) as answer:
                    self.avatar.emit(person.id, answer.read(1 << 20))
            except OSError:
                self._pictures.discard(key)  # tried again when something changes in the call
        threading.Thread(target=fetch, daemon=True).start()
