"""Taking the selected text with an invented clipboard, and the summary with invented messages."""
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEventLoop, QMimeData, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication

from faceid import resumo, texto, voice
from faceid.agenda import Event


class Board(QObject):
    dataChanged = Signal()

    def __init__(self, text):
        super().__init__()
        self.now = QMimeData()
        self.now.setText(text)

    def text(self): return self.now.text()
    def mimeData(self): return self.now

    def setMimeData(self, data):
        self.now = data
        self.dataChanged.emit()

    def clear(self): self.setMimeData(QMimeData())


def take(monkeypatch, program, new=None):
    app = QApplication.instance() or QApplication([])
    board, copied, got, loop = Board("antigo"), [], [], QEventLoop()
    monkeypatch.setattr(texto.QGuiApplication, "clipboard", lambda: board)

    def copy():
        copied.append(1)
        if new:
            data = QMimeData()
            data.setText(new)
            board.setMimeData(data)
    s = texto.Selection.__new__(texto.Selection)
    monkeypatch.setattr(texto, "press_copy", copy)
    s.__init__(1, lambda: QTimer.singleShot(5, copy), lambda _: program)
    s.taken.connect(lambda t: (got.append(t), loop.quit()))
    QTimer.singleShot(3000, loop.quit)
    loop.exec()
    return got, copied, board.text()


def test_selection_is_taken_and_the_clipboard_put_back(monkeypatch):
    assert take(monkeypatch, "chrome.exe", "novo") == (["novo"], [1], "antigo")


def test_nothing_selected(monkeypatch):
    assert take(monkeypatch, "chrome.exe") == ([""], [1], "antigo")


@pytest.mark.parametrize("program", ["powershell.exe", "code.exe", ""])
def test_ctrl_c_is_never_pressed_in_a_terminal(monkeypatch, program):
    assert take(monkeypatch, program) == (["antigo"], [], "antigo")


def test_summary(monkeypatch):
    monkeypatch.setattr(resumo.gmail, "load_account", lambda: None)
    now = datetime.now().astimezone()
    event = Event("Dentista", now.replace(hour=23, minute=59))
    full, plain = resumo.gather([event, Event("Outro dia", now + timedelta(days=2))], [("Ana", "me liga")])
    assert "23:59 Dentista" in full and "Ana: me liga" in full and "Outro dia" not in full and "Ana" in plain
    assert resumo.gather([], [])[0] == ""


def test_time_of_the_summary(monkeypatch, tmp_path):
    monkeypatch.setattr(resumo, "TOLD", tmp_path / "a")
    monkeypatch.setattr(resumo, "OFF", tmp_path / "b")
    eight = datetime(2026, 1, 5, 8)
    assert resumo.is_time(eight, 5) and not resumo.is_time(eight, 500) and not resumo.is_time(eight.replace(hour=15), 5)
    resumo.told(eight.date())
    assert not resumo.is_time(eight, 5) and resumo.is_time(eight + timedelta(days=1), 5)


@pytest.mark.parametrize("said, seconds", [
    ("Modo foco", 1500), ("Ative o modo foco de 50 minutos.", 3000), ("foco por uma hora", 3600), ("Pare o modo foco", 0),
    ("foco da câmera está ruim", None), ("qual é o foco do texto", None)])
def test_focus_requests(said, seconds):
    assert voice.focus_request(said) == seconds
