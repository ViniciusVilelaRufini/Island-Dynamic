"""Antigravity and Claude Code, with invented files and an invented command line."""
import json
import os
import sqlite3
import sys

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt

from faceid import antigravity, claude_code


def test_recent_projects_that_still_exist(monkeypatch, tmp_path):
    good = tmp_path / "Meu Projeto"
    good.mkdir()
    entries = [{"folderUri": (tmp_path / "apagado").as_uri()}, {"fileUri": "file:///c%3A/x.txt"},
               {"folderUri": good.as_uri().replace(":/", "%3A/").replace("file%3A", "file:")}, {"folderUri": good.as_uri()}]
    monkeypatch.setattr(antigravity, "RECENTS", tmp_path / "state.vscdb")
    assert antigravity.projects() == []
    with sqlite3.connect(tmp_path / "state.vscdb") as db:
        db.execute("create table ItemTable (key text, value text)")
        db.execute("insert into ItemTable values ('history.recentlyOpenedPathsList', ?)", [json.dumps({"entries": entries})])
    db.close()
    assert antigravity.projects() == [good]


def test_only_what_is_running_now(monkeypatch, tmp_path):
    path = tmp_path / "s.db"
    monkeypatch.setattr(antigravity, "SUMMARIES", path)
    assert antigravity.running() == []
    db = sqlite3.connect(path)
    db.execute("create table conversation_summaries (conversation_id, title, status, parent_conversation_id, killed)")
    db.executemany("insert into conversation_summaries values (?,?,?,?,?)", [
        ("a", "Um", "CASCADE_RUN_STATUS_RUNNING", "", 0), ("b", "Dois", "CASCADE_RUN_STATUS_IDLE", "", 0),
        ("c", "Ajudante", "CASCADE_RUN_STATUS_RUNNING", "a", 0)])
    db.commit()
    db.close()
    assert antigravity.running() == [("a", "Um")]
    os.utime(path, (1, 1))
    assert antigravity.running() == []  # left behind by a crash


@pytest.mark.parametrize("status, notes, expected", [
    ("SUCCESS", "", (True, "Feito em app.py")),
    ("SUCCESS", "tool denied", (True, "Uma parte precisava da sua aprovação e não foi feita. Feito em app.py")),
    ("ERROR", "authentication required", (False, "Entre na sua conta do Antigravity e tente de novo"))])
def test_a_request(monkeypatch, tmp_path, status, notes, expected):
    events = [{"event": "step_update", "step_update": {"tool_name": "edit_file"}},
              {"event": "result", "result": {"conversation_id": "c1", "status": status, "response": "**Feito** em `app.py`"}}]
    code = f"import sys; sys.stderr.write({notes!r}); print({json.dumps(events[0])!r}); print({json.dumps(events[1])!r})"
    job = antigravity.AgentJob(tmp_path, "--oi")
    assert job.command()[-1] == "--print=--oi" and not any("skip-permissions" in part for part in job.command())
    monkeypatch.setattr(job, "command", lambda: [sys.executable, "-c", code])
    monkeypatch.setattr(antigravity.AgentJob, "_conversations", {})
    steps, got = [], []
    job.step.connect(steps.append, Qt.DirectConnection)
    job.finished_job.connect(lambda ok, text: got.append((ok, text)), Qt.DirectConnection)
    job.run()
    assert steps == ["Editando arquivos…"] and got == [expected]
    monkeypatch.undo()


def test_what_claude_code_is_doing(monkeypatch, tmp_path):
    monkeypatch.setattr(claude_code, "HOME", tmp_path)
    (tmp_path / "sessions").mkdir()
    (tmp_path / "projects/x").mkdir(parents=True)

    def session(name, **more):
        data = {"pid": os.getpid(), "sessionId": name, "cwd": "C:\\a\\loja", "entrypoint": "claude-vscode", "status": "busy",
                "updatedAt": 1, "name": name, **more}
        (tmp_path / f"sessions/{name}.json").write_text(json.dumps(data), "utf-8")
    session("parada", status="idle", updatedAt=9)
    session("ativa")
    session("espera", status="waiting")
    session("da ilha", entrypoint="sdk-cli")
    session("morta", pid=4_000_000)
    edit = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "C:\\a\\app.py"}}]}}
    (tmp_path / "projects/x/ativa.jsonl").write_text(json.dumps(edit) + "\n" + json.dumps({"type": "user"}) + "\n{cortado", "utf-8")
    seen = claude_code.Reader().look()
    assert [(s.id, s.project, s.step) for s in seen] == [("espera", "loja", ""), ("ativa", "loja", "Editando app.py"), ("parada", "loja", "")]


def test_opening_the_editor(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(antigravity.subprocess, "Popen", lambda args, **_: opened.append(args[1:]))
    antigravity.open_editor(tmp_path)
    antigravity.open_editor(None)  # the window already open, not a new empty one
    assert opened == [[str(tmp_path)], ["--reuse-window"]]


def test_steps_and_agents_of_a_session(monkeypatch, tmp_path):
    monkeypatch.setattr(claude_code, "HOME", tmp_path)
    (tmp_path / "sessions").mkdir()
    helpers = tmp_path / "projects/x/s/subagents"
    helpers.mkdir(parents=True)
    (tmp_path / "sessions/s.json").write_text(json.dumps({
        "pid": os.getpid(), "sessionId": "s", "cwd": "C:\\a", "entrypoint": "claude-desktop", "status": "busy"}), "utf-8")

    def line(*blocks):
        return json.dumps({"type": "assistant", "message": {"content": list(blocks)}}) + "\n"
    use = lambda name, **given: {"type": "tool_use", "name": name, "input": given}
    (tmp_path / "projects/x/s.jsonl").write_text(
        line(use("Read", file_path="a.py")) + line({"type": "text", "text": "segredo"})
        + line(use("mcp__claude-in-chrome__browser_batch")) + json.dumps({"type": "user", "x": "y" * 500_000}) + "\n", "utf-8")
    for name, meta in (("a", {"description": "Conferir os testes"}), ("b", {"description": "Acabou", "finished": True}), ("c", {"description": "Antigo"})):
        (helpers / f"agent-{name}.jsonl").write_text(line(use("Grep")), "utf-8")
        (helpers / f"agent-{name}.meta.json").write_text(json.dumps(meta), "utf-8")
    os.utime(helpers / "agent-c.jsonl", (1, 1))
    seen, = claude_code.Reader().look()
    assert seen.step == "Usando o Chrome…" and seen.recent == ("Lendo a.py",) and seen.place == "app Claude"
    assert seen.agents == (claude_code.Agent("Conferir os testes", "Procurando no projeto…"),)


@pytest.mark.parametrize("tool, text", [
    ("mcp__1a59c906-04da-521d-bda7-7f71b9f9e01c__read", "Usando um conector…"), ("mcp__notion__search", "Usando notion…"),
    ("NovaFerramenta", "Usando uma ferramenta…")])
def test_other_tools_have_a_name(tool, text):
    assert claude_code.step_text({"type": "tool_use", "name": tool}) == text
