"""What each Claude Code session on this PC is doing, and its helper agents, from the status it keeps on this PC. Shown only on the island."""
from __future__ import annotations

import ctypes
import json
import os
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

APP = "Claude_pzs8sxrjxfjjc!Claude"  # its icon
HOME = Path("\\\\?\\" + str(Path.home())) / ".claude"  # the prefix allows its very long paths
PLACES = {"claude-vscode": "editor", "claude-desktop": "app Claude", "cli": "terminal"}  # not the island's own requests
TAILS = (400_000, 4_000_000)  # one large result, such as a picture, can fill the end of the file
RECENT = 6
QUIET = 180.0  # an agent that wrote nothing for this long is taken as ended
SHORT = 5.0  # finishing something this quick is not worth a notice


@dataclass(frozen=True)
class Agent:
    name: str
    step: str


@dataclass(frozen=True)
class Session:
    id: str
    project: str
    title: str
    status: str  # busy, waiting or idle
    step: str = ""
    place: str = "editor"
    recent: tuple[str, ...] = ()  # what it did before, newest first
    agents: tuple[Agent, ...] = ()  # helpers working now


def _alive(pid: int) -> bool:
    kernel = ctypes.WinDLL("kernel32")
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    kernel.GetExitCodeProcess(ctypes.c_void_p(handle), ctypes.byref(code))
    kernel.CloseHandle(ctypes.c_void_p(handle))
    return code.value == 259  # STILL_ACTIVE


def step_text(block: dict) -> str:
    kind = block.get("type")
    if kind != "tool_use":
        return "Escrevendo a resposta…" if kind == "text" else "Pensando…"
    tool, given = block.get("name", ""), block.get("input") or {}
    name = os.path.basename(str(given.get("file_path") or given.get("notebook_path") or "").replace("\\", "/"))
    if tool in ("Bash", "PowerShell"):
        return f"Rodando: {given['description']}" if given.get("description") else "Rodando um comando…"
    if tool == "Read":
        return f"Lendo {name}"
    if tool in ("Edit", "Write", "NotebookEdit"):
        return f"Editando {name}"
    if tool == "Skill":
        return f"Usando a habilidade {given.get('skill', '')}".rstrip()
    if tool in ("Agent", "Task"):
        return f"Agente: {given['description']}" if given.get("description") else "Usando um agente…"
    if tool.startswith("mcp__"):
        server = tool.split("__")[1].casefold()
        for part, text in (("chrome", "Usando o Chrome…"), ("browser", "Usando o navegador…"), ("playwright", "Usando o navegador…"),
                           ("deskdive", "Usando o computador…"), ("computer", "Usando o computador…"), ("mobile", "Usando o celular…"),
                           ("ccd_", "Organizando as tarefas…")):
            if part in server:
                return text
        known = re.fullmatch(r"[a-z][a-z _-]{2,20}", server)
        return f"Usando {server.replace('_', ' ').strip()}…" if known else "Usando um conector…"
    return {"Grep": "Procurando no projeto…", "Glob": "Procurando no projeto…", "WebSearch": "Pesquisando na internet…",
            "WebFetch": "Lendo uma página…", "TodoWrite": "Organizando as tarefas…", "ToolSearch": "Procurando ferramentas…",
            "AskUserQuestion": "Tem uma pergunta para você"}.get(tool, "Usando uma ferramenta…")


def last_steps(transcript: Path, count: int = RECENT) -> list[str]:
    """The latest things it did, newest first, reading only the end of the file. Thoughts count only as the newest."""
    size = transcript.stat().st_size
    steps: list[str] = []
    for tail in TAILS:
        with transcript.open("rb") as f:
            f.seek(max(0, size - tail))
            lines = f.read().split(b"\n")
        steps, first = [], True
        for line in reversed(lines):
            if b'"assistant"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue  # cut in the middle, or still being written
            content = (event.get("message") or {}).get("content")
            if event.get("type") != "assistant" or not isinstance(content, list):
                continue
            for block in reversed(content):
                if block.get("type") == "tool_use" or first:
                    text = step_text(block)
                    if not steps or steps[-1] != text:
                        steps.append(text)
                first = False
            if len(steps) >= count:
                return steps[:count]
        if steps or size <= tail:
            break
    return steps or ["Trabalhando…"]


class Reader:
    def __init__(self):
        self._transcripts: dict[str, Path] = {}
        self._steps: dict[str, tuple[int, str]] = {}  # size when it was read, and what it said

    def _transcript(self, session: str) -> Path | None:
        place = self._transcripts.get(session)
        if place is None:
            place = next((HOME / "projects").glob(f"*/{session}.jsonl"), None)
            if place:
                self._transcripts[session] = place
        return place

    def _read(self, place: Path, count: int = RECENT) -> list[str]:
        """Again only when the file has grown."""
        size = place.stat().st_size
        if self._steps.get(str(place), (-1,))[0] != size:
            self._steps[str(place)] = size, last_steps(place, count)
        return self._steps[str(place)][1]

    def _agents(self, transcript: Path) -> tuple[Agent, ...]:
        """The helpers of a session that are working now, oldest first."""
        found = []
        for folder, _, files in os.walk(transcript.with_suffix("") / "subagents"):
            for name in files:
                if not name.endswith(".jsonl"):
                    continue
                place = Path(folder, name)
                try:
                    if time.time() - place.stat().st_mtime > QUIET:
                        continue
                    meta = json.loads(place.with_suffix(".meta.json").read_text("utf-8"))
                    if not meta.get("finished"):
                        found.append((place.stat().st_ctime, Agent(meta.get("description") or meta.get("agentType") or "Agente",
                                                                   self._read(place, 1)[0])))
                except (OSError, ValueError):
                    continue
        return tuple(a for _, a in sorted(found, key=lambda x: x[0]))

    def look(self) -> tuple[Session, ...]:
        """Working ones first, then the most recent."""
        found = []
        for file in (HOME / "sessions").glob("*.json"):
            try:
                data = json.loads(file.read_text("utf-8"))
                if data.get("entrypoint") not in PLACES or not _alive(data["pid"]):
                    continue
                status = data.get("status") if data.get("status") in ("busy", "waiting") else "idle"
                transcript = self._transcript(data["sessionId"])
                steps = self._read(transcript) if transcript else ["Trabalhando…"] if status == "busy" else []
                agents = self._agents(transcript) if transcript else ()
            except (OSError, ValueError, KeyError, TypeError):
                continue
            found.append((("waiting", "busy", "idle").index(status), -data.get("updatedAt", 0), Session(
                data["sessionId"], os.path.basename(data.get("cwd", "").rstrip("\\/")), data.get("name") or "", status,
                steps[0] if status == "busy" else "", PLACES[data["entrypoint"]], tuple(steps[1:] if status == "busy" else steps), agents)))
        return tuple(x[2] for x in sorted(found, key=lambda x: x[:2]))


class ClaudeCode(QThread):
    changed = Signal(object)  # the sessions
    done = Signal(object)  # one that has just finished
    waiting = Signal(object)  # one that needs an answer

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        reader, before, since = Reader(), (), {}
        while not self._stop.wait(1.5):
            now = reader.look()
            if now == before:
                continue
            self.changed.emit(now)
            old = {s.id: s.status for s in before}
            for s in now:
                if s.status == "busy":
                    since.setdefault(s.id, time.monotonic())
                elif s.status == "waiting" and old.get(s.id) == "busy":
                    self.waiting.emit(s)
                elif s.status == "idle" and time.monotonic() - since.pop(s.id, time.monotonic()) > SHORT:
                    self.done.emit(s)
            before = now
