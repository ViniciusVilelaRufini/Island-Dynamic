"""ChatGPT as the island's AI, with an invented Codex. Nothing is sent to any account."""
import json
import os
import sys

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from faceid import chatgpt, contas, texto, voice
from test_voice import job  # noqa: F401

ID = "01a2becc-454b-7a02-860a-793d35ba30e6"


def line(**event) -> str:
    return json.dumps(event)


START = line(type="thread.started", thread_id=ID)


def message(text, **more):
    return line(type="item.completed", item={"type": "agent_message", "text": text, **more})


DONE = line(type="turn.completed", usage={})


@pytest.fixture(autouse=True)
def apart(monkeypatch, tmp_path):
    monkeypatch.setattr(chatgpt, "CHOICE", tmp_path / "ia.txt")


@pytest.fixture
def gpt(job, monkeypatch):  # noqa: F811
    """The same requests of test_voice, answered by an invented Codex."""
    monkeypatch.setattr(voice, "brain", lambda: "chatgpt")
    monkeypatch.setattr(voice, "codex_exe", lambda: "codex")
    job.asked = []

    def fake(script):
        def command(exe, rules, work, server, needed, resume, keep):
            job.asked.append((resume, needed))
            return [sys.executable, "-c", script]
        monkeypatch.setattr(chatgpt, "command", command)
    job.codex = fake
    return job


def test_a_request_and_the_next_one(gpt):
    said = []
    gpt.saying.connect(said.append)
    use = lambda kind, **more: line(type=kind, item={"type": "mcp_tool_call", "server": "deskdive", "tool": "desktop_act", **more})
    gpt.codex("import sys\ntext=sys.stdin.buffer.read().decode()\nassert 'ação' in text\n"
              + "\n".join(f"print({part!r})" for part in (START, "not json", message("Vou olhar.", phase="commentary"), use("item.started"),
                                                       use("item.completed", result={"content": [], "structured_content": None}),
                                                       message("Pronto. Abri a página."), DONE)))
    assert gpt.ask("ação") == (True, "Pronto. Abri a página.")
    assert gpt.steps == ["Agindo no PC…"] and "".join(said).replace(".A", ". A") == "Pronto. Abri a página." and not gpt.paused
    gpt.ask("mais uma ação")
    assert gpt.asked == [(None, True), (ID, True)]
    assert set((voice.WORK / "conversas.txt").read_text().split()) == {ID}


def test_a_conversation_does_not_go_to_the_other_ai(gpt, monkeypatch):
    gpt.codex(f"import sys\nsys.stdin.read()\nprint({START!r})\nprint({message('ok')!r})\nprint({DONE!r})")
    assert gpt.ask("a")[0]
    monkeypatch.setattr(voice, "brain", lambda: "claude")
    gpt.fake("import sys\nsys.stdin.readline()\nprint('{\"type\":\"result\",\"result\":\"oi\",\"session_id\":\"c1\"}')")
    assert gpt.ask("b") == (True, "oi") and gpt.used == [None]


def test_a_pause_is_noticed(gpt):
    done = line(type="item.completed", item={"type": "mcp_tool_call", "tool": "desktop_act", "result": {
        "content": [{"type": "text", "text": json.dumps({"outcome": {"state": "paused"}})}]}})
    gpt.codex(f"import sys\nsys.stdin.read()\nprint({START!r})\nprint({done!r})\nprint({message('Parei.')!r})\nprint({DONE!r})")
    gpt.ask("a")
    assert gpt.paused


def test_when_the_control_of_the_pc_is_busy(gpt, monkeypatch):
    gpt.codex("import sys; sys.exit(1)")
    monkeypatch.setattr(gpt._stop, "wait", lambda _: None)
    assert gpt.ask("a") == (False, "O ChatGPT não respondeu")
    assert [needed for _, needed in gpt.asked] == [True, True, True, False]  # at last without it, to say so


@pytest.mark.parametrize("words, told", [("You've hit your usage limit.", "limite"), ("401 Unauthorized", "Entre de novo"), ("boom", "não respondeu")])
def test_problems_are_said_in_plain_words(gpt, words, told):
    failed = line(type="turn.failed", error={"message": words})
    gpt.codex(f"import sys\nsys.stdin.read()\nprint({START!r})\nprint({failed!r})")
    ok, answer = gpt.ask("a")
    assert not ok and told in answer and voice.VoiceJob._last[0] is None
    assert chatgpt.said(START + "\n" + failed) == (False, answer)


def test_codex_can_only_use_deskdive(tmp_path, monkeypatch):
    import tomllib
    args = chatgpt.command("codex", "regras com \"aspas\"", tmp_path, ["C:\\a b\\deskdive.exe", "mcp", "--x"], keep=True, resume=ID)
    given = {}
    for n, part in enumerate(args):
        if part == "-c":
            key, value = args[n + 1].split("=", 1)
            given[key] = tomllib.loads("x=" + value)["x"]
    assert given["mcp_servers.deskdive.command"] == "C:\\a b\\deskdive.exe" and given["mcp_servers.deskdive.args"] == ["mcp", "--x"]
    assert given["approval_policy"] == "never" and given["features.shell_tool"] is False and given["web_search"] == "disabled"
    assert open(given["model_instructions_file"], encoding="utf-8").read() == "regras com \"aspas\""
    assert args[args.index("-s") + 1] == "read-only" and "--ignore-user-config" in args and args[-3:] == ["resume", ID, "-"]
    assert not any("dangerous" in part for part in args) and "--ephemeral" not in args
    plain = chatgpt.command("codex", "r", tmp_path)
    assert "--ephemeral" in plain and not any("deskdive" in part for part in plain) and "features.code_mode_host=false" in plain
    monkeypatch.setenv("OPENAI_API_KEY", "x")
    monkeypatch.setenv("CODEX_API_KEY", "x")
    assert not {"OPENAI_API_KEY", "CODEX_API_KEY"} & set(chatgpt.environment())


def test_texts_and_pictures(monkeypatch, tmp_path):
    seen = {}

    class Process:
        returncode = 0

        def __init__(self, command, **_):
            seen["command"] = command

        def communicate(self, text, timeout):
            seen["text"], seen["picture"] = text, open(seen["command"][seen["command"].index("-i") + 1], "rb").read()
            return "\n".join((START, message(" Olá "), DONE)), None
    monkeypatch.setattr(texto, "WORK", tmp_path)
    monkeypatch.setattr(texto, "brain", lambda: "chatgpt")
    monkeypatch.setattr(texto, "codex_exe", lambda: "codex")
    monkeypatch.setattr(texto.subprocess, "Popen", Process)
    assert texto.write("regras", "oi", picture=b"png") == "Olá"
    assert (seen["text"], seen["picture"]) == ("oi", b"png") and not list(tmp_path.glob("*.png")), "the picture must not stay there"


def test_only_our_conversations_are_deleted(monkeypatch, tmp_path):
    home = tmp_path / "codex/sessions/2026"
    home.mkdir(parents=True)
    (home / f"rollout-{ID}.jsonl").touch()
    (home / "rollout-other.jsonl").touch()
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "codex"))
    monkeypatch.setattr(chatgpt, "codex_exe", lambda: "codex")
    monkeypatch.setattr(chatgpt.subprocess, "run", lambda *_, **__: None)
    chatgpt.forget(tmp_path)  # nothing to forget
    chatgpt.remember(tmp_path, ID)
    (tmp_path / "conversas.txt").open("a").write("*\n")
    chatgpt.forget(tmp_path)
    assert os.listdir(home) == ["rollout-other.jsonl"]


def test_which_ai_answers(monkeypatch):
    def missing():
        raise voice.VoiceError("x")
    monkeypatch.setattr(voice, "claude_exe", lambda: "claude")
    monkeypatch.setattr(chatgpt, "codex_exe", lambda: "codex")
    assert voice.brain() == "claude"
    chatgpt.choose("chatgpt")
    assert voice.brain() == "chatgpt"
    chatgpt.CHOICE.unlink()
    monkeypatch.setattr(voice, "claude_exe", missing)
    assert voice.brain() == "chatgpt"


def test_choosing_in_the_accounts(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(voice, "DESKDIVE", tmp_path)
    monkeypatch.setattr(voice, "MODEL", tmp_path)
    window = contas.Accounts(lambda: None, lambda: None, lambda: False)
    window._checking = True
    for key in chatgpt.NAMES:
        window._show(key, contas.in_use(key, contas.State("Conectado", "Pronto", True), "claude"))
    buttons = lambda: (window.buttons["claude"].text(), window.buttons["chatgpt"].text())
    assert buttons() == ("Em uso", "Usar")
    window.buttons["chatgpt"].click()
    assert buttons() == ("Usar", "Em uso") and chatgpt.choice() == "chatgpt" and app
    out = contas.State("", "Entrar", action="chatgpt")
    assert contas.in_use("chatgpt", out, "chatgpt") is out


@pytest.mark.parametrize("exe, code, button", [("", 0, "Instalar"), ("codex", 1, "Entrar"), ("codex", 0, "Pronto")])
def test_the_state_of_the_account(monkeypatch, exe, code, button):
    class Ended:
        returncode = code
    monkeypatch.setattr(chatgpt, "codex_exe", lambda: exe)
    monkeypatch.setattr(contas.subprocess, "run", lambda *_, **__: Ended)
    assert contas.chatgpt_state().button == button
