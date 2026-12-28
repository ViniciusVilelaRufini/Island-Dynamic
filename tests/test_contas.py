"""The accounts window, with invented answers from Claude and Windows. It opens no page and no program."""
import json

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from faceid import contas, voice


@pytest.fixture
def app():
    return QApplication.instance() or QApplication([])


@pytest.mark.parametrize("answer, button, ready", [
    ('{"loggedIn": true}', "Pronto", True), ('{"loggedIn": false}', "Entrar", False), ("", "Entrar", False)])
def test_claude(monkeypatch, tmp_path, answer, button, ready):
    monkeypatch.setattr(voice, "claude_exe", lambda: "claude")
    monkeypatch.setattr(voice, "DESKDIVE", tmp_path)
    monkeypatch.setattr(voice, "MODEL", tmp_path)
    monkeypatch.setattr(contas, "_output", lambda *_: answer)
    state = contas.claude_state()
    assert (state.button, state.ready) == (button, ready)


def test_claude_not_installed(monkeypatch):
    def missing():
        raise voice.VoiceError("x")
    monkeypatch.setattr(voice, "claude_exe", missing)
    assert contas.claude_state().button == "Instalar"


@pytest.mark.parametrize("installed, access, button, action", [
    (False, "Allowed", "Instalar", contas.WHATSAPP_STORE), (True, "Denied", "Permitir", contas.NOTIFICATIONS),
    (True, "Allowed", "Abrir", "shell:AppsFolder\\" + contas.WHATSAPP)])
def test_whatsapp(monkeypatch, installed, access, button, action):
    monkeypatch.setattr(contas, "_output", lambda *_: json.dumps({"installed": installed, "access": access, "running": True}))
    state = contas.whatsapp_state()
    assert (state.button, state.action) == (button, action)


@pytest.mark.parametrize("found, heard, words, ready", [
    ({}, ("ok", 0.0), "Esperando", True), ({}, ("ok", 1e9), "Última mensagem", True), ({}, ("denied", 0.0), "Ligue o acesso", False),
    ({"access": "Unspecified"}, ("ok", 1e9), "Última mensagem", True), ({"access": "Unspecified"}, ("ok", 0.0), "Ligue o acesso", False),
    ({"silent": True}, ("ok", 0.0), "Windows estão desligadas", False), ({"muted": True}, ("ok", 0.0), "WhatsApp estão desligados", False),
    ({"running": False}, ("ok", 0.0), "fechado", False), ({}, ("error", 0.0), "Não consegui", False)])
def test_what_is_missing_for_whatsapp(monkeypatch, found, heard, words, ready):
    whole = {"installed": True, "access": "Allowed", "silent": False, "muted": False, "running": True, **found}
    monkeypatch.setattr(contas, "_output", lambda *_: json.dumps(whole))
    state = contas.whatsapp_state(*heard)
    assert words in state.text and state.ready is ready and state.action


def test_buttons_do_what_they_say(app, monkeypatch):
    done = []
    monkeypatch.setattr(contas.os, "startfile", done.append)
    monkeypatch.setattr(contas.agenda, "load_address", lambda: None)
    window = contas.Accounts(lambda: done.append("discord"), lambda: done.append("agenda"), lambda: False)
    window._checking = True  # nothing is asked in the background
    window.check()
    window._show("whatsapp", contas.State("", "Instalar", action=contas.WHATSAPP_STORE))
    for key in ("discord", "agenda", "whatsapp"):
        window.buttons[key].click()
    assert done == ["discord", "agenda", contas.WHATSAPP_STORE]
    window._show("claude", contas.State("", "Pronto", True))
    assert not window.buttons["claude"].isEnabled()
