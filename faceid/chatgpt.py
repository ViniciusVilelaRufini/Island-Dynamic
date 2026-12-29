"""ChatGPT as the island's AI, through Codex, OpenAI's own program: the person signs in with their own account there.

Codex runs without its shell, web, plugins or the person's own settings: it only writes, or uses DeskDive.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
from pathlib import Path

from face_hello import config

CHOICE = config.DATA_DIR / "ia.txt"
NAMES = {"claude": "Claude", "chatgpt": "ChatGPT"}
_OFF = ("shell_tool", "unified_exec", "apps", "plugins", "remote_plugin", "hooks", "browser_use", "computer_use", "image_generation",
        "multi_agent", "goals", "tool_suggest", "view_image", "sleep_tool", "skill_mcp_dependency_install", "memories", "workspace_dependencies")
_lock = threading.Lock()


def choice() -> str:
    """The AI the person chose, or nothing."""
    try:
        made = CHOICE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return made if made in NAMES else ""


def choose(name: str) -> None:
    CHOICE.parent.mkdir(parents=True, exist_ok=True)
    CHOICE.write_text(name, encoding="utf-8")


def codex_exe() -> str:
    """The newest Codex on this PC: from its installer, the Codex app, or an editor's extension. Empty when there is none."""
    local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
    found = [*local.glob("Programs/OpenAI/Codex/bin/codex.exe"), *local.glob("OpenAI/Codex/bin/*/codex.exe")]
    for editor in (".antigravity-ide", ".antigravity", ".vscode", ".cursor"):
        found += (Path.home() / editor / "extensions").glob("openai.chatgpt-*/bin/windows-x86_64/codex.exe")
    if found:
        return str(max(found, key=lambda p: p.stat().st_mtime))
    return shutil.which("codex.exe") or ""


def environment() -> dict:
    """The person's own ChatGPT login: never a key that some other program left in the environment."""
    return {k: v for k, v in os.environ.items()
            if k.upper() == "CODEX_HOME" or not k.upper().startswith(("CODEX", "OPENAI", "CLAUDE", "ANTHROPIC"))}


def command(exe: str, rules: str, work: Path, server: list[str] | None = None, needed: bool = True, resume: str | None = None,
            keep: bool = False, picture: Path | None = None) -> list[str]:
    """The request itself is read from the input. server: DeskDive's command. needed: end at once when it cannot be used."""
    file = work / f"regras-{hashlib.sha256(rules.encode()).hexdigest()[:12]}.md"
    if not file.exists():
        file.write_text(rules, encoding="utf-8")
    text = lambda value: json.dumps(value, ensure_ascii=False)  # also how TOML writes it
    settings = ['approval_policy="never"', 'web_search="disabled"', 'model_reasoning_effort="low"', "project_doc_max_bytes=0",
                "skills.include_instructions=false", "skills.bundled.enabled=false", f"model_instructions_file={text(str(file))}",
                *(f"features.{name}=false" for name in _OFF)]
    if server:
        settings += [f"mcp_servers.deskdive.command={text(server[0])}", f"mcp_servers.deskdive.args={text(server[1:])}",
                     f"mcp_servers.deskdive.required={text(needed)}", 'mcp_servers.deskdive.default_tools_approval_mode="approve"']
    else:
        settings.append("features.code_mode_host=false")  # what runs the tools
    args = [exe, "exec", "--json", "--ignore-user-config", "--ignore-rules", "--skip-git-repo-check", "-s", "read-only"]
    for setting in settings:
        args += ["-c", setting]
    if not keep:
        args.append("--ephemeral")
    if picture:
        args += ["-i", str(picture)]
    return args + (["resume", resume] if resume else []) + ["-"]


def _trouble(message: str) -> str:
    if re.search(r"usage limit|quota|rate limit|too many requests|\b429\b", message, re.I):
        return "O limite do seu plano do ChatGPT acabou por enquanto"
    if re.search(r"\b401\b|unauthori[sz]ed|log ?in|sign ?in|token", message, re.I):
        return "Entre de novo no ChatGPT, em Ajustes, Contas"
    return "O ChatGPT não respondeu"


class Translator:
    """Says what Codex tells in the words of Claude Code, which the rest of the island understands."""

    def __init__(self):
        self.session, self.text, self.trouble = None, "", ""

    def __call__(self, event: dict) -> list[dict]:
        kind, item = event.get("type"), event.get("item") or {}
        if kind == "thread.started":
            self.session = event.get("thread_id")
            return [{"type": "system", "session_id": self.session}]
        if kind == "error":
            self.trouble = str(event.get("message", ""))
        elif kind == "turn.failed":
            message = str((event.get("error") or {}).get("message") or self.trouble)
            logging.warning("chatgpt: %s", _trouble(message))
            return [{"type": "result", "is_error": True, "result": _trouble(message), "session_id": self.session}]
        elif kind == "turn.completed":
            return [{"type": "result", "result": self.text, "session_id": self.session}]
        elif item.get("type") == "agent_message" and kind == "item.completed" and item.get("phase") != "commentary":
            self.text = str(item.get("text") or "").strip()
            return [{"type": "stream_event", "event": {"type": "message_start"}},
                    {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": self.text}}}]
        elif item.get("type") == "mcp_tool_call" and kind == "item.started":
            return [{"type": "assistant", "message": {"content": [{"type": "tool_use", "name": str(item.get("tool"))}]}}]
        elif item.get("type") == "mcp_tool_call" and kind == "item.completed":
            result = item.get("result") or {}
            seen = [part for part in result.get("content") or [] if part.get("type") == "text"]
            return [{"type": "user", "message": {"content": [
                {"type": "tool_result", "content": seen + [result.get("structured_content")]}]}}]
        return []


def said(lines: str) -> tuple[bool, str]:
    """(whether it worked, the answer) of a whole run."""
    translate = Translator()
    for line in lines.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        for told in translate(event) if isinstance(event, dict) else ():
            if told["type"] == "result":
                return not told.get("is_error") and bool(told["result"]), told["result"]
    return False, ""


# ---- Codex keeps each conversation, screenshots included, in its history. Ours are deleted. ----
def remember(work: Path, session: str) -> None:
    with _lock, open(work / "conversas.txt", "a", encoding="utf-8") as file:
        file.write(session + "\n")


def forget(work: Path) -> None:
    """Only the conversations that the island began. May take some seconds."""
    file, exe = work / "conversas.txt", codex_exe()
    try:
        with _lock:
            sessions = set(re.findall(r"^[0-9a-f-]{36}$", file.read_text(encoding="utf-8"), re.M))
    except OSError:
        return
    gone = set()
    for session in sessions if exe else ():
        try:
            subprocess.run([exe, "delete", "--force", session], env=environment(), stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=30, creationflags=subprocess.CREATE_NO_WINDOW)
            kept = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "sessions"
            for old in kept.rglob(f"*{session}*"):  # an older Codex, without that command
                old.unlink()
            gone.add(session)
        except (OSError, subprocess.TimeoutExpired):
            logging.warning("chatgpt: a conversation could not be deleted yet")
    with _lock:
        left = [s for s in file.read_text(encoding="utf-8").split() if s not in gone]
        file.write_text("".join(s + "\n" for s in left), encoding="utf-8") if left else file.unlink()
