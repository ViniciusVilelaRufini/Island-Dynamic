"""Voice requests with a fake Claude: no microphone, no network, no control of the PC."""
import json
import subprocess
import sys

import numpy as np
import pytest

pytest.importorskip("PySide6")
from faceid import voice


def blocks(level, seconds):
    rng = np.random.default_rng(1)
    return [rng.normal(0, level, voice.BLOCK).astype(np.float32) for _ in range(int(seconds / 0.03))]


def run(end, parts):
    for i, b in enumerate(parts):
        if end.feed(b):
            return i * 0.03
    return None


def test_waits_for_the_end_of_the_sentence():
    end = voice.EndOfSpeech()
    at = run(end, blocks(.001, 1) + blocks(.05, 2) + blocks(.001, .6) + blocks(.05, 1) + blocks(.001, 3))
    assert end.started and 5.3 < at < 5.9  # 0.9 s after the last word, not at the pause of 0.6 s


def test_silence_and_a_click_are_not_speech():
    end = voice.EndOfSpeech()
    assert run(end, blocks(.001, 2) + blocks(.2, .09) + blocks(.001, 10)) > 7 and not end.started


def test_steady_fan_noise_is_not_speech():
    end = voice.EndOfSpeech()
    assert run(end, blocks(.01, 12)) and not end.started


@pytest.fixture
def job(monkeypatch, tmp_path):
    monkeypatch.setattr(voice, "WORK", tmp_path / "w")
    monkeypatch.setattr(voice, "brain", lambda: "claude")
    monkeypatch.setattr(voice.VoiceJob, "_whose", "")
    monkeypatch.setattr(voice, "POLICY", tmp_path / "p.toml")
    monkeypatch.setattr(voice.VoiceJob, "_last", (None, 0.0))
    monkeypatch.setattr(voice.VoiceJob, "_closing", None)
    monkeypatch.setattr(voice.VoiceJob, "_did", "")
    monkeypatch.setattr(voice, "_apps", {"Bloco de notas": "Notepad!App", "Terminal": "Microsoft.WindowsTerminal!App",
                                         "Google Chrome": "Chrome", "WhatsApp": "WA!App"})
    forgotten = []
    monkeypatch.setattr(voice, "forget_screens", lambda: forgotten.append(1))
    used = []

    def fake(script):
        monkeypatch.setattr(voice, "command", lambda resume: used.append(resume) or [sys.executable, "-c", script])
    job = voice.VoiceJob()
    job.fake, job.used, job.steps, job.forgotten = fake, used, [], forgotten
    job.working.connect(job.steps.append)
    return job


OK = """
import json,sys
text=json.loads(sys.stdin.buffer.readline())["message"]["content"]
print("not json")
for n in ("observe","act"):
    print(json.dumps({"type":"assistant","message":{"content":[{"type":"tool_use","name":"mcp__deskdive__desktop_"+n}]}}))
print(json.dumps({"type":"result","is_error":False,"session_id":"s1","result":"ouvi "+text}))
"""


def test_answer_progress_and_follow_up(job):
    job.fake(OK)
    assert job.ask("ação") == (True, "ouvi ação")
    job.ask("de novo")
    assert len(job.forgotten) == 1  # old screenshots go when a new conversation starts
    assert job.used == [None, "s1"] and job.steps[:2] == ["Olhando a tela…", "Agindo no PC…"]


def test_failures_are_reported_and_forget_the_conversation(job):
    job.fake("print('{\"type\":\"result\",\"is_error\":true,\"result\":\"limite\",\"session_id\":\"x\"}')")
    assert job.ask("a") == (False, "limite")
    job.fake("import sys; sys.exit(3)")
    assert not job.ask("a")[0]
    assert job.used == [None, None]


def test_too_long_is_stopped(job, monkeypatch):
    monkeypatch.setattr(voice, "LONGEST_JOB", 0.5)
    job.fake("import time; time.sleep(30)")
    assert job.ask("a") == (False, "Demorou demais e eu parei")


def test_cancel_before_claude_starts_kills_it(job):
    job.fake("import time; time.sleep(30)")
    job.cancel()
    assert not job.ask("a")[0]


def test_claude_gets_only_deskdive(monkeypatch):
    monkeypatch.setattr(voice, "claude_exe", lambda: "claude")
    monkeypatch.setenv("CLAUDE_CODE_X", "1")
    args = voice.command(None)
    assert args[args.index("--tools") + 1] == "" and args[args.index("--allowedTools") + 1] == "mcp__deskdive"
    server = json.loads(args[args.index("--mcp-config") + 1])["mcpServers"]["deskdive"]["args"]
    assert server[server.index("--review-policy") + 1] == "standard" and "--strict-mcp-config" in args
    assert not any(k.startswith("CLAUDE") for k in voice.clean_environment())


def test_only_the_named_programs_are_sent_and_terminals_never(job):
    assert voice.mentioned_apps("Abra o bloco de notas e o WhatsApp no terminal do Google") == {
        "WhatsApp": "WA!App", "Bloco de notas": "Notepad!App"}
    import tomllib
    denied = tomllib.loads(voice.policy())["policy"]["denied_apps"]
    assert "cmd.exe" in denied and "Microsoft.WindowsTerminal!App" in denied and "WA!App" not in denied


def test_a_pause_by_the_person_is_noticed(job):
    job.fake("""
import json
print(json.dumps({"type":"user","message":{"content":[{"type":"tool_result","content":[{"type":"text","text":json.dumps({"outcome":{"state":"paused"}})}]}]}}))
print(json.dumps({"type":"result","is_error":False,"session_id":"s","result":"parei"}))
""")
    job.ask("a")
    assert job.paused


def test_an_interrupted_request_is_remembered(job):
    job.fake("""
import json,time
print(json.dumps({"type":"system","session_id":"s9"}),flush=True)
print(json.dumps({"type":"assistant","message":{"content":[{"type":"tool_use","name":"desktop_observe"}]}}),flush=True)
time.sleep(30)
""")
    from PySide6.QtCore import Qt
    job.working.connect(lambda _: job.cancel(), Qt.DirectConnection)
    job.ask("a")
    assert voice.VoiceJob._last[0] == "s9"


@pytest.mark.parametrize("said, opened", [
    ("Abra o WhatsApp.", "shell:AppsFolder\\WA!App"), ("por favor, abre o bloco de notas", "shell:AppsFolder\\Notepad!App"),
    ("Abra o Chrome", "shell:AppsFolder\\Chrome"), ("Abra o yo-tube.", "https://www.youtube.com"),
    ("Abra o Yo-Tube e pesquise por bolo de maçã.", "https://www.youtube.com/results?search_query=bolo+de+ma%C3%A7%C3%A3"),
    ("Pesquise preço do dólar no Google", "https://www.google.com/search?q=pre%C3%A7o+do+d%C3%B3lar")])
def test_simple_requests_are_done_at_once(job, said, opened):
    assert voice.simple_request(said)[0] == opened


@pytest.mark.parametrize("said", [
    "Abra o terminal", "Abra a porta", "Abra o WhatsApp e mande oi para a Ana", "Pesquise bolo no YouTube e clique no primeiro",
    "Abra o YouTube e pesquise bolo e abra o primeiro", "Como abrir o WhatsApp no celular?", "Pesquise o preço do dólar",
    "Não abra o WhatsApp", "Feche o Chrome", "Abra", "O que é o YouTube?"])
def test_anything_more_goes_to_claude(job, said):
    assert voice.simple_request(said) is None


def whole(job, words, monkeypatch, opened):
    from PySide6.QtCore import Qt
    monkeypatch.setattr(job, "listen", lambda: voice.np.zeros(16000, voice.np.float32))
    monkeypatch.setattr(voice, "transcribe", lambda _: words)
    monkeypatch.setattr(voice.os, "startfile", opened.append)
    got = []
    job.finished_job.connect(lambda ok, text: got.append((ok, text)), Qt.DirectConnection)
    job.run()
    return got


def test_a_simple_request_never_reaches_claude_but_it_is_told_later(job, monkeypatch):
    opened = []
    job.fake("import time; time.sleep(30)")
    assert whole(job, "Abra o WhatsApp", monkeypatch, opened) == [(True, "Abrindo WhatsApp.")]
    assert opened == ["shell:AppsFolder\\WA!App"] and job._process.wait(5) is not None  # the waiting Claude was closed
    after = voice.VoiceJob()
    job.fake(OK)
    ok, answer = after.ask("agora feche")
    assert ok and "já atendeu este pedido: Abra o WhatsApp" in answer


def test_deskdive_in_use_is_tried_again_and_then_explained(job, monkeypatch, tmp_path):
    count = tmp_path / "n"
    script = f"""
import json,sys,pathlib
c=pathlib.Path({str(count)!r}); n=int(c.read_text())+1 if c.exists() else 1; c.write_text(str(n))
text=json.loads(sys.stdin.buffer.readline())["message"]["content"]
print(json.dumps({{"type":"system","subtype":"init","mcp_servers":[{{"name":"deskdive","status":"failed" if n<LIMIT else "connected"}}]}}),flush=True)
print(json.dumps({{"type":"result","is_error":False,"session_id":"s","result":text}}),flush=True)
"""
    job.fake(script.replace("LIMIT", "2"))
    assert job.ask("oi") == (True, "oi") and count.read_text() == "2"
    count.unlink()
    job.fake(script.replace("LIMIT", "99"))
    ok, answer = job.ask("oi")
    assert ok and "outro programa" in answer and count.read_text() == "4"


def test_the_answer_is_read_while_it_is_written():
    said = []
    aloud = voice.Aloud(said.append)
    aloud.event({"event": {"type": "message_start"}})
    for part in ("Custa 5.4", "0 reais. Quer", " que eu pes", "quise?"):
        aloud.event({"event": {"delta": {"type": "text_delta", "text": part}}})
    assert said == ["Custa 5.40 reais."]
    aloud.finish("Custa 5.40 reais. Quer que eu pesquise?")
    assert said[1:] == ["Quer que eu pesquise?"]


def test_text_from_a_pause_is_used_only_if_nothing_else_was_said(job, monkeypatch):
    heard = []
    monkeypatch.setattr(voice, "transcribe", lambda audio: heard.append(len(audio)) or f"texto {len(heard)}")
    end = voice.EndOfSpeech()
    loud, quiet = voice.np.full(480, 0.2, voice.np.float32), voice.np.full(480, 0.001, voice.np.float32)
    audio = []

    def feed(block, times):
        for _ in range(times):
            audio.append(block)
            if end.feed(block):
                return True
            job._pause(end, audio)
    feed(quiet, 5), feed(loud, 20), feed(quiet, 15)  # a pause in the middle
    assert job._early
    job._listener.join(5)
    feed(loud, 20)
    assert job._early is None
    assert feed(quiet, 60)
    assert job._words(voice.np.concatenate(audio)) == "texto 2" and len(heard) == 2


def test_a_long_speech_is_transcribed_one_at_a_time(job, monkeypatch):
    import threading
    go, started = threading.Event(), []
    monkeypatch.setattr(voice, "transcribe", lambda audio: started.append(1) or go.wait(5) or "tudo")
    end = voice.EndOfSpeech()
    loud, quiet = voice.np.full(480, 0.2, voice.np.float32), voice.np.full(480, 0.001, voice.np.float32)
    audio = []
    for block in ([loud] * 20 + [quiet] * 15) * 6:
        audio.append(block)
        end.feed(block)
        job._pause(end, audio)
    go.set()
    job._listener.join(5)
    assert len(started) == 1
    job._early = None
    assert job._words(voice.np.concatenate(audio))


def test_typed_requests_are_done_at_once_too(monkeypatch):
    opened = []
    monkeypatch.setattr(voice.os, "startfile", opened.append)
    monkeypatch.setattr(voice.VoiceJob, "prepares", False)
    assert voice.ChatJob("abra o YouTube")._answer()[0] and opened
    asked = []
    monkeypatch.setattr(voice.VoiceJob, "ask", lambda self, text: asked.append(text) or (True, "ok"))
    voice.VoiceJob("abra o YouTube")._answer()  # a "continue" or a confirmed message goes as it is
    assert asked == ["abra o YouTube"] and len(opened) == 1
