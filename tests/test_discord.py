"""The Discord connection against an invented Discord on a pipe of its own: the real one is never touched."""
import json
import struct
import threading
import time

import pytest

pytest.importorskip("PySide6")
import win32file
import win32pipe
from PySide6.QtCore import Qt

from faceid import discord


def state(uid, name, mute=False):
    return {"user": {"id": uid, "username": name, "avatar": None}, "nick": name, "voice_state": {"self_mute": mute}}


class FakeDiscord(threading.Thread):
    def __init__(self, name):
        super().__init__(daemon=True)
        self.asked, self.muted, self.channel = [], False, {"id": "7", "name": "Sala", "voice_states": [state("1", "Ana"), state("2", "Bia", True)]}
        self.pipe = win32pipe.CreateNamedPipe(name + "0", win32pipe.PIPE_ACCESS_DUPLEX, win32pipe.PIPE_TYPE_BYTE, 1, 65536, 65536, 0, None)

    def out(self, data, code=1):
        body = json.dumps(data).encode()
        win32file.WriteFile(self.pipe, struct.pack("<II", code, len(body)) + body)

    def read(self, n):
        return win32file.ReadFile(self.pipe, n)[1]

    def run(self):
        win32pipe.ConnectNamedPipe(self.pipe, None)
        try:
            while True:
                code, size = struct.unpack("<II", self.read(8))
                m = json.loads(self.read(size))
                self.asked.append((m.get("cmd", "HANDSHAKE"), m.get("evt"), m.get("args")))
                cmd = m.get("cmd")
                if code == 0:
                    self.out({"cmd": "DISPATCH", "evt": "READY", "data": {}})
                elif cmd == "AUTHORIZE":
                    self.out({"cmd": cmd, "data": {"code": "abc"}})
                elif cmd == "AUTHENTICATE":
                    self.out({"cmd": cmd, "data": {"user": {}}})
                elif cmd == "GET_SELECTED_VOICE_CHANNEL":
                    self.out({"cmd": cmd, "data": self.channel})
                    self.out({"cmd": "DISPATCH", "evt": "SPEAKING_START", "data": {"user_id": "1"}})
                elif cmd == "SET_VOICE_SETTINGS":
                    self.out({"cmd": cmd, "data": m["args"]})
                elif cmd == "SELECT_VOICE_CHANNEL":
                    self.out({"cmd": "DISPATCH", "evt": "VOICE_CHANNEL_SELECT", "data": {"channel_id": None}})
        except Exception:
            pass


def until(check, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.02)
    return False


def test_first_connection_call_and_buttons(monkeypatch, tmp_path):
    name = rf"\\.\pipe\ilha-teste-{time.time_ns()}-"
    monkeypatch.setattr(discord, "PIPE", name)
    monkeypatch.setattr(discord, "STORE", tmp_path / "d.bin")
    posted = []
    monkeypatch.setattr(discord, "_post", lambda f: posted.append(f) or {"access_token": "TOKEN", "refresh_token": "R", "expires_in": 604800})
    fake = FakeDiscord(name)
    fake.start()
    d, calls, results = discord.Discord(), [], []
    d.changed.connect(calls.append, Qt.DirectConnection)
    d.connected.connect(lambda ok, text: results.append((ok, text)), Qt.DirectConnection)
    d.start()
    d.connect_with("123456789012345678")
    try:
        assert until(lambda: calls and calls[-1] and any(p.speaking for p in calls[-1].people)), (results, fake.asked)
        call = calls[-1]
        assert results == [(True, "")] and call.name == "Sala"
        assert [(p.name, p.muted, p.speaking) for p in call.people] == [("Ana", False, True), ("Bia", True, False)]
        assert posted[0]["code"] == "abc" and "client_secret" not in posted[0] and len(posted[0]["code_verifier"]) >= 43
        assert b"TOKEN" not in discord.STORE.read_bytes() and discord.load()["access"] == "TOKEN"
        d.set_muted(True)
        assert until(lambda: calls[-1].muted)
        d.leave()
        assert until(lambda: calls[-1] is None)
        assert ("SELECT_VOICE_CHANNEL", None, {"channel_id": None}) in fake.asked
    finally:
        d.stop()
        assert d.wait(5000)


def test_people_come_go_and_change_channel():
    sent = []
    c = discord.Conversation(lambda command, args=None, event=None: sent.append((command, args, event)))
    c.handle({"cmd": "GET_SELECTED_VOICE_CHANNEL", "data": {"id": "7", "name": "Sala", "voice_states": [state("1", "Ana")]}})
    c.handle({"cmd": "DISPATCH", "evt": "VOICE_STATE_CREATE", "data": state("2", "Bia")})
    c.handle({"cmd": "DISPATCH", "evt": "VOICE_STATE_DELETE", "data": state("1", "Ana")})
    assert [p.name for p in c.call.people] == ["Bia"]
    sent.clear()
    c.handle({"cmd": "GET_SELECTED_VOICE_CHANNEL", "data": {"id": "8", "name": "Outra", "voice_states": []}})
    assert ("UNSUBSCRIBE", {"channel_id": "7"}, "SPEAKING_START") in sent and ("SUBSCRIBE", {"channel_id": "8"}, "SPEAKING_START") in sent
    c.handle({"cmd": "GET_SELECTED_VOICE_CHANNEL", "data": None})
    assert c.call is None


def test_only_an_application_number_is_accepted():
    assert discord.valid_id(" 123456789012345678 ") == "123456789012345678"
    assert discord.valid_id("minha senha") is None and discord.valid_id("123") is None
