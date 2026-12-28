"""Google Antigravity: its recent projects, whether its agent is busy, and requests through its own command line.

Conversations are never read: only a title and whether it is running. Requests follow the person's own permission
settings in Antigravity; what needs an approval is refused by Antigravity itself, never approved from here.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import time
import urllib.parse
from contextlib import closing
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from .voice import VoiceJob

APP = "Google.AntigravityIDE"
EDITOR = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs/Antigravity IDE/Antigravity IDE.exe"
AGENT = Path.home() / ".gemini/bin/agy.exe"
RECENTS = Path(os.environ.get("APPDATA", "")) / "Antigravity IDE/User/globalStorage/state.vscdb"
SUMMARIES = Path.home() / ".gemini/antigravity/conversation_summaries.db"  # the editor's; ours are kept elsewhere
STALE = 30 * 60  # "running" with nothing written for this long was left behind by a crash
LONGEST = "30m"
STEPS = (("read", "Lendo arquivos…"), ("list", "Lendo arquivos…"), ("search_web", "Pesquisando na internet…"),
         ("search", "Procurando no projeto…"), ("write", "Editando arquivos…"), ("edit", "Editando arquivos…"),
         ("replace", "Editando arquivos…"), ("run_command", "Rodando um comando…"), ("browser", "Usando o navegador…"))


def _look(database: Path, query: str) -> list:
    with closing(sqlite3.connect(f"{database.as_uri()}?mode=ro", uri=True, timeout=1)) as db:
        return db.execute(query).fetchall()


def projects(limit: int = 3) -> list[Path]:
    """The folders opened most recently in Antigravity that still exist on this PC."""
    try:
        rows = _look(RECENTS, "select value from ItemTable where key='history.recentlyOpenedPathsList'")
        entries = json.loads(rows[0][0])["entries"] if rows else []
    except (sqlite3.Error, ValueError, KeyError, OSError):
        return []
    found: list[Path] = []
    for entry in entries:
        address = urllib.parse.urlsplit(entry.get("folderUri", ""))
        if address.scheme == "file" and not address.netloc:
            place = Path(urllib.parse.unquote(address.path).lstrip("/"))
            if place.is_dir() and place not in found:
                found.append(place)
        if len(found) == limit:
            break
    return found


def open_editor(project: Path | None) -> None:
    subprocess.Popen([str(EDITOR), str(project) if project else "--reuse-window"], close_fds=True)


def running() -> list[tuple[str, str]]:
    """(conversation, title) of what the editor's agent is doing now."""
    written = max((f.stat().st_mtime for f in (SUMMARIES, Path(f"{SUMMARIES}-wal")) if f.exists()), default=0)
    if time.time() - written > STALE:
        return []
    return _look(SUMMARIES, "select conversation_id, title from conversation_summaries "
                            "where status = 'CASCADE_RUN_STATUS_RUNNING' and parent_conversation_id = '' and killed = 0")


def plain(text: str) -> str:
    """The answer without the marks of Markdown."""
    text = re.sub(r"```.*?```", " (código) ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\s+", " ", re.sub(r"[*`#>]+", "", text)).strip()


class Dictation(VoiceJob):
    """Only turns speech into text; nothing is sent to anyone."""
    timers = prepares = False

    def ask(self, text: str) -> tuple[bool, str]:
        return True, text


class AgentJob(QThread):
    step = Signal(str)
    finished_job = Signal(bool, str)
    _conversations: dict[Path, str] = {}  # one for each project, while the island is open

    def __init__(self, project: Path, text: str):
        super().__init__()
        self.project, self.text = project, text
        self._stop, self._process = threading.Event(), None

    def cancel(self) -> None:
        self._stop.set()
        p = self._process
        if p and p.poll() is None:  # with the commands it may have started
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True,
                           creationflags=subprocess.CREATE_NO_WINDOW)

    def command(self) -> list[str]:
        before = self._conversations.get(self.project)
        return [str(AGENT), "--no-server", "--output-format=stream-json", f"--print-timeout={LONGEST}",
                "--disable-slash-commands", *([f"--conversation={before}"] if before else []), f"--print={self.text}"]

    def run(self) -> None:
        try:
            ok, answer = self._ask()
        except OSError:
            logging.warning("antigravity: its command line could not be started")
            ok, answer = False, "Não consegui abrir o Antigravity"
        if self._stop.is_set():
            ok, answer = False, "Cancelado"
        self.finished_job.emit(ok, answer)

    def _ask(self) -> tuple[bool, str]:
        result: dict = {}
        with tempfile.TemporaryFile() as notes:
            self._process = p = subprocess.Popen(
                self.command(), cwd=self.project, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=notes,
                text=True, encoding="utf-8", errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
            if self._stop.is_set():
                self.cancel()
            for line in p.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("event") == "result":
                    result = event.get("result") or {}
                elif tool := (event.get("step_update") or {}).get("tool_name"):
                    self.step.emit(next((text for key, text in STEPS if key in tool), "Trabalhando…"))
            p.wait()
            notes.seek(0)
            said = notes.read(20000).decode("utf-8", "replace").lower()
        logging.info("antigravity: status=%s exit=%s", result.get("status"), p.returncode)
        if result.get("conversation_id"):
            self._conversations[self.project] = result["conversation_id"]
        if result.get("status") != "SUCCESS":
            return False, ("Entre na sua conta do Antigravity e tente de novo" if "authentication" in said
                           else "O Antigravity não conseguiu terminar")
        answer = plain(result.get("response", "")) or "Pronto"
        if "permission" in said or "denied" in said:
            answer = "Uma parte precisava da sua aprovação e não foi feita. " + answer
        return True, answer


class Antigravity(QThread):
    """Watches the editor's agent, and is the island's way to everything above."""
    busy = Signal(object)  # the title of what is running, or None
    done = Signal(str)
    projects, open_editor = staticmethod(projects), staticmethod(open_editor)
    make_job, make_dictation = AgentJob, Dictation

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()

    @staticmethod
    def installed() -> bool:
        return EDITOR.exists() and AGENT.exists()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        before: dict[str, str] = {}
        while not self._stop.wait(2.0):
            try:
                now = dict(running())
            except (sqlite3.Error, OSError):
                continue  # being written, or not there yet
            if now != before:
                self.busy.emit(next(iter(now.values())) or "Trabalhando…" if now else None)
                for gone in before.keys() - now.keys():
                    self.done.emit(before[gone])
                before = now
