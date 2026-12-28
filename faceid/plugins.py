"""Small programs people write for the island. They run with everything the person can do on the PC, so each one must be
allowed first, and again whenever its file changes."""
from __future__ import annotations

import ast
import hashlib
import json
import logging
import shutil
import webbrowser
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from face_hello import config

from . import texto

FOLDER = config.DATA_DIR / "plugins"
ALLOWED = config.DATA_DIR / "plugins_permitidos.json"
EXAMPLES = Path(__file__).with_name("exemplos")


@dataclass(frozen=True)
class Plugin:
    file: str
    name: str
    code: bytes

    @property
    def mark(self) -> str:
        return hashlib.sha256(self.code).hexdigest()

    @property
    def allowed(self) -> bool:
        return _allowed().get(self.file) == self.mark


def _allowed() -> dict:
    try:
        found = json.loads(ALLOWED.read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def allow(plugin: Plugin) -> None:
    ALLOWED.write_text(json.dumps({**_allowed(), plugin.file: plugin.mark}), encoding="utf-8")


def folder() -> Path:
    if not FOLDER.exists():
        FOLDER.mkdir(parents=True)
        for example in EXAMPLES.glob("*.py"):
            shutil.copy(example, FOLDER)
    return FOLDER


def found() -> list[Plugin]:
    """Reads the names without running anything."""
    plugins = []
    for path in sorted(folder().glob("*.py"))[:20]:
        try:
            code = path.read_bytes()
            title = (ast.get_docstring(ast.parse(code)) or path.stem).strip().splitlines()[0]
        except (OSError, SyntaxError, ValueError):
            title, code = f"{path.stem} (com erro)", b""
        plugins.append(Plugin(path.name, title[:60], code))
    return plugins


class Running(QThread):
    """One plugin at work. It is also what the plugin receives as "ilha"."""
    notice, show, speak, failed = Signal(str, str), Signal(str), Signal(str), Signal(str)

    def __init__(self, plugin: Plugin):
        super().__init__()
        self.plugin = plugin

    def run(self) -> None:
        try:
            space = {"__name__": "plugin", "__file__": str(FOLDER / self.plugin.file)}
            exec(compile(self.plugin.code, self.plugin.file, "exec"), space)  # exactly what was allowed
            space["executar"](self)
        except Exception as e:
            logging.exception("plugin %s", self.plugin.file)
            self.failed.emit(f"{type(e).__name__}: {e}"[:200])

    # ---- for the plugins ----
    def avisar(self, titulo: str, texto: str = "") -> None:
        self.notice.emit(str(titulo), str(texto))

    def mostrar(self, texto: str) -> None:
        self.show.emit(str(texto))

    def falar(self, texto: str) -> None:
        self.speak.emit(str(texto))

    def perguntar(self, pergunta: str) -> str:
        """Claude's answer, without any access to the PC."""
        return texto.write(texto.PLAIN, str(pergunta))

    def abrir(self, endereco: str) -> None:
        if not str(endereco).startswith(("https://", "http://")):
            raise ValueError("abrir só aceita endereços http ou https")
        webbrowser.open(str(endereco))
