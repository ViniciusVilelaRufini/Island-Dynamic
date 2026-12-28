"""Speech without sound: nothing is played."""
import pytest

pytest.importorskip("PySide6")
from faceid import speech


def test_only_words_are_read_aloud():
    assert speech.speakable("**Pronto!** Abri 🎵 https://x.com/a?b=1 às 10:30, 50% ok?") == "Pronto! Abri às 10:30, 50% ok?"
    assert speech.speakable("🎉 https://x.com") == ""


def test_choice_is_remembered(monkeypatch, tmp_path):
    monkeypatch.setattr(speech, "CHOICE", tmp_path / "voz" / "fala.txt")
    assert speech.chosen() == "Dora"
    speech.choose("Daniel")
    assert speech.chosen() == "Daniel"
    speech.choose(None)
    assert speech.chosen() is None and speech.Speaker().say("oi") is False


def test_maria_speaks_when_dora_cannot(monkeypatch, tmp_path):
    monkeypatch.setattr(speech, "DORA", tmp_path)
    monkeypatch.setattr(speech, "_dora", speech.Dora())
    monkeypatch.setattr(speech, "synthesize", lambda text, name: name)
    assert list(speech.sounds("oi", "Dora")) == [(speech.RATE, "Maria")]


def test_short_sentences_are_joined():
    from faceid.dora import sentences
    assert sentences("Pronto! Abri o YouTube para você. Quer mais alguma coisa?") == [
        "Pronto! Abri o YouTube para você.", "Quer mais alguma coisa?"]
    assert sentences("Oi") == ["Oi"]


def test_a_long_first_sentence_starts_sooner():
    from faceid import dora
    parts = dora.sentences("O sol costuma nascer cedo no verão, por volta das cinco e meia da manhã. Quer mais?")
    assert parts[0] == "O sol costuma nascer cedo no verão," and "".join(parts).count("cinco") == 1


def test_sentences_are_read_in_order_and_stop_is_obeyed(monkeypatch):
    import threading
    said, ended = [], threading.Event()
    monkeypatch.setattr(speech, "chosen", lambda: "Dora")
    monkeypatch.setattr(speech, "sounds", lambda text, name: iter([(24000, text)]))
    monkeypatch.setattr(speech.Speaker, "_play", lambda self, pieces, stop: said.extend(s for _, s in pieces))
    speaker = speech.Speaker()
    from PySide6.QtCore import Qt
    speaker.done.connect(ended.set, Qt.DirectConnection)
    speaker.feed("Um."), speaker.feed("Dois."), speaker.end()
    assert ended.wait(3) and said == ["Um.", "Dois."]
    ended.clear()
    speaker.feed("Tres."), speaker.stop()
    assert not ended.wait(0.3)
