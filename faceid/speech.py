"""Speaks the island's answers in Portuguese: "Dora" (Kokoro) or a voice of Windows. Offline, nothing is sent or saved."""
from __future__ import annotations

import json
import logging
import queue
import re
import struct
import subprocess
import sys
import threading
from pathlib import Path
from typing import Iterator

import numpy as np
from PySide6.QtCore import QObject, Signal

from . import system_controls as controls
from .voice import HOME

VOICES = ("Dora", "Maria", "Daniel")
SPARE = "Maria"  # when Dora cannot speak
DORA = HOME / "voz" / "dora"
CHOICE = HOME / "voz" / "fala.txt"  # one of VOICES, or "nenhuma"
RATE, DORA_RATE = 22050, 24000
_TOKENS = r"HKEY_LOCAL_MACHINE\SOFTWARE\Microsoft\Speech_OneCore\Voices"


def chosen() -> str | None:
    try:
        name = CHOICE.read_text(encoding="utf-8").strip()
    except OSError:
        return VOICES[0]
    return name if name in VOICES else None


def choose(name: str | None) -> None:
    CHOICE.parent.mkdir(parents=True, exist_ok=True)
    CHOICE.write_text(name or "nenhuma", encoding="utf-8")


def speakable(text: str) -> str:
    """Without what sounds bad when read aloud: addresses, formatting and emojis."""
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"[*_`#>|“”\"]|[^\w\s.,;:!?()%$/+'’ºª°&@=-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def synthesize(text: str, name: str) -> np.ndarray:
    import pythoncom
    import win32com.client
    pythoncom.CoInitialize()
    try:
        voices = win32com.client.Dispatch("SAPI.SpObjectTokenCategory")
        voices.SetId(_TOKENS, False)
        portuguese = [t for t in voices.EnumerateTokens() if "416" in t.GetAttribute("Language")]
        if not portuguese:
            raise OSError("no Portuguese voice")
        speaker = win32com.client.Dispatch("SAPI.SpVoice")
        speaker.Voice = next((t for t in portuguese if name in t.GetDescription()), portuguese[0])
        speaker.Rate = 1
        stream = win32com.client.Dispatch("SAPI.SpMemoryStream")
        stream.Format.Type = 22  # 22 kHz, 16 bits, mono
        speaker.AudioOutputStream = stream
        speaker.Speak(text, 16)  # 16: plain text, never read as markup
        return np.frombuffer(bytes(stream.GetData()), np.int16)
    finally:
        speaker = stream = voices = portuguese = None
        pythoncom.CoUninitialize()


class Dora:
    """The process that makes Dora's voice. It stays open, because loading takes a few seconds."""

    def __init__(self):
        self._lock, self._process = threading.Lock(), None

    def _open(self) -> subprocess.Popen:
        if self._process is None or self._process.poll() is not None:
            if not (DORA / "kokoro-v1.0.onnx").exists():
                raise OSError("Dora is not on this PC")
            self._process = subprocess.Popen(  # -S: without the island's own libraries
                [str(Path(sys.executable).with_name("python.exe")), "-I", "-S", "-X", "utf8",
                 str(Path(__file__).with_name("dora.py")), str(DORA)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
        return self._process

    def speak(self, text: str) -> Iterator[np.ndarray]:
        with self._lock:
            p, ended = self._open(), False
            try:
                p.stdin.write(json.dumps(text).encode() + b"\n")
                p.stdin.flush()
                while True:
                    head = p.stdout.read(4)
                    if len(head) < 4:
                        raise OSError("Dora stopped")
                    size = struct.unpack("<I", head)[0]
                    if size == 0:
                        ended = True
                        return
                    yield np.frombuffer(p.stdout.read(size), np.int16)
            finally:
                while not ended:  # interrupted: throw away the rest of this answer
                    head = p.stdout.read(4)
                    size = struct.unpack("<I", head)[0] if len(head) == 4 else 0
                    ended = size == 0
                    p.stdout.read(size) if size else None

    def close(self) -> None:
        if self._process and self._process.poll() is None:
            self._process.kill()


_dora = Dora()


def sounds(text: str, name: str) -> Iterator[tuple[int, np.ndarray]]:
    """Pieces of speech with their rate, each as soon as it is ready."""
    if name == "Dora":
        heard = False
        try:
            for sound in _dora.speak(text):
                heard = True
                yield DORA_RATE, sound
        except (OSError, ValueError):
            logging.exception("Dora")
        if heard:
            return
        name = SPARE
    yield RATE, synthesize(text, name)


def prepare() -> None:
    """Load the voice when the island opens, so the first answer comes at once."""
    try:
        for _ in sounds("Oi, tudo bem?", chosen() or SPARE):
            pass
    except Exception:
        logging.exception("speech voice")


def close() -> None:
    _dora.close()


class Speaker(QObject):
    level, done = Signal(float), Signal()  # done only when it was not stopped

    def __init__(self):
        super().__init__()
        self._stop = threading.Event()
        self._more: queue.Queue | None = None  # an answer still being written

    def say(self, text: str) -> bool:
        """False when there is nothing to say aloud."""
        self.stop()
        if not self.feed(text):
            return False
        self.end()
        return True

    def feed(self, text: str) -> bool:
        """The next sentence of an answer; the first one starts it. False when there is nothing to say aloud."""
        name, text = chosen(), speakable(text)
        if not name or not text:
            return False
        if self._more is None:
            self._stop, self._more = threading.Event(), queue.Queue()  # each answer has its own
            threading.Thread(target=self._run, args=(self._more, name, self._stop), daemon=True).start()
        self._more.put(text)
        return True

    def end(self) -> None:
        """No more sentences: done comes once all has been heard."""
        if self._more:
            self._more.put(None)
            self._more = None

    def stop(self) -> None:
        self._stop.set()
        self.end()

    @staticmethod
    def _sounds(texts: queue.Queue, name: str, stop: threading.Event) -> Iterator[tuple[int, np.ndarray]]:
        while (text := texts.get()) is not None and not stop.is_set():
            yield from sounds(text, name)

    def _run(self, texts: queue.Queue, name: str, stop: threading.Event) -> None:
        pieces = self._sounds(texts, name, stop)
        try:
            self._play(pieces, stop)
        except Exception:
            logging.exception("speech")  # the answer is still written on the island
        if not stop.is_set():
            self.done.emit()
        pieces.close()

    def _play(self, pieces: Iterator[tuple[int, np.ndarray]], stop: threading.Event) -> None:
        import sounddevice
        first = next(pieces, None)
        if first is None or stop.is_set():
            return
        rate = first[0]
        block = rate // 25  # 40 ms
        controls.name_sound()  # the device may have changed
        with sounddevice.OutputStream(samplerate=rate, channels=1, dtype="int16", blocksize=block) as out:
            while first is not None:
                sound = first[1]
                if first[0] != rate:  # the spare voice took over
                    sound = np.interp(np.arange(0, len(sound), first[0] / rate), np.arange(len(sound)), sound).astype(np.int16)
                for i in range(0, len(sound), block):
                    if stop.is_set():
                        out.abort()
                        return
                    part = sound[i:i + block]
                    self.level.emit(min(1.0, float(np.sqrt(np.mean((part / 32768.0) ** 2))) * 6))
                    out.write(part.copy())
                first = next(pieces, None)
