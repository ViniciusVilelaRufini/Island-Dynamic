"""New versions of the island: finds out, downloads the installer from the project's own page and opens it."""
from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import subprocess
import tempfile
import threading
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QThread, Signal

from face_hello import config

VERSION = "1.3"
PROJECT = "ViniciusVilelaRufini/Island-Dynamic"
LATEST = f"https://api.github.com/repos/{PROJECT}/releases/latest"
FILE = "Instalar-Ilha.exe"
OFF, TOLD = config.DATA_DIR / "sem_novidades", config.DATA_DIR / "versao.avisada"
LARGEST = 100 << 20
EVERY = 12 * 3600  # seconds between two looks


@dataclass(frozen=True)
class Release:
    version: str
    address: str
    sha256: str


def number(version: str) -> tuple[int, ...]:
    """"v1.2.1" -> (1, 2, 1), without zeros at the end. Empty when it is not a version."""
    if not re.fullmatch(r"v?\d+(\.\d+)*", version):
        return ()
    parts = [int(n) for n in version.lstrip("v").split(".")]
    while parts and not parts[-1]:
        parts.pop()
    return tuple(parts)


def newer(answer: dict, than: str = VERSION) -> Release | None:
    """The published version, only if it is newer and its file has a fingerprint and is in this project."""
    version = str(answer.get("tag_name", ""))
    if number(version) <= number(than):
        return None
    for file in answer.get("assets", []):
        digest, address = str(file.get("digest") or ""), str(file.get("browser_download_url", ""))
        if (file.get("name") == FILE and re.fullmatch(r"sha256:[0-9a-f]{64}", digest)
                and address.startswith(f"https://github.com/{PROJECT}/releases/download/")):
            return Release(version.lstrip("v"), address, digest[7:])
    raise ValueError("a release without its installer")


def _open(address: str, timeout: float = 20):
    return urllib.request.urlopen(urllib.request.Request(address, headers={"User-Agent": "Ilha"}), timeout=timeout)


def look() -> Release | None:
    with _open(LATEST) as answer:
        return newer(json.loads(answer.read(2 << 20)))


def download(release: Release, folder: Path, progress=lambda part: None, stopped=lambda: False) -> Path:
    """Raises OSError when it did not come whole; a file that is not the published one is never kept."""
    file, seen, mark = folder / FILE, 0, hashlib.sha256()
    try:
        with _open(release.address, 60) as source, open(file, "wb") as out:
            whole = int(source.headers.get("Content-Length") or 0)
            while block := source.read(1 << 16):
                seen += len(block)
                if stopped() or seen > LARGEST:
                    raise OSError("stopped")
                mark.update(block)
                out.write(block)
                progress(min(1.0, seen / whole) if whole else 0.0)
        if mark.hexdigest() != release.sha256:
            raise OSError("not the published file")
    except BaseException:
        file.unlink(missing_ok=True)
        raise
    return file


def start(file: Path) -> None:
    """The installer closes this island, so it must not depend on it."""
    subprocess.Popen([str(file), "/atualizar"], cwd=file.parent, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Updates(QThread):
    """Looks for a new version now and then, and when asked; downloads only when the person clicks."""
    changed = Signal()
    found = Signal(str)  # a new version, seen without being asked

    def __init__(self, first: float = 25.0):
        super().__init__()
        self.release: Release | None = None
        self.state = ""  # "", "looking", "latest", "new", "downloading", "opening", "failed"
        self.part = 0.0
        self._first, self._stop, self._wake, self._wanted = first, threading.Event(), threading.Event(), ""

    def ask(self) -> None:
        self._want("look", "looking")

    def update(self) -> None:
        if self.release:
            self.part = 0.0
            self._want("download", "downloading")

    def _want(self, what: str, state: str) -> None:
        if self.state not in ("looking", "downloading"):
            self._wanted = what
            self._say(state)
            self._wake.set()

    def _say(self, state: str) -> None:
        self.state = state
        self.changed.emit()

    def _progress(self, part: float) -> None:
        if part >= 1 or part - self.part > 0.02:
            self.part = part
            self.changed.emit()

    def run(self) -> None:
        wait = self._first
        while not self._stop.is_set():
            asked = self._wake.wait(wait)
            self._wake.clear()
            if self._stop.is_set():
                return
            wanted, self._wanted, wait = self._wanted if asked else "", "", EVERY
            if not wanted and OFF.exists():
                continue
            try:
                if wanted == "download":
                    for old in Path(tempfile.gettempdir()).glob("ilha-nova-*"):
                        shutil.rmtree(old, ignore_errors=True)  # the installers of earlier updates
                    file = download(self.release, Path(tempfile.mkdtemp(prefix="ilha-nova-")), self._progress, self._stop.is_set)
                    self._say("opening")
                    start(file)
                    continue
                self.release = look()
                self._say("new" if self.release else "latest")
                if self.release and not wanted:
                    self.found.emit(self.release.version)
            except Exception as e:
                logging.warning("update: %s", type(e).__name__)
                if wanted:
                    self._say("failed")

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()


def told(version: str) -> bool:
    """Whether the notice about this version was already shown; from now on, it was."""
    try:
        if TOLD.read_text(encoding="utf-8") == version:
            return True
    except OSError:
        pass
    try:
        TOLD.write_text(version, encoding="utf-8")
    except OSError:
        logging.warning("the version told could not be kept")
    return False
