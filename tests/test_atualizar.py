"""Updating, with an invented page and file: nothing is downloaded from the internet and no installer is opened."""
import hashlib
import io
import time

import pytest

pytest.importorskip("PySide6")
from PySide6.QtTest import QTest

from faceid import atualizar, desktop
from faceid.atualizar import Release, Updates
from test_desktop_island import rig  # noqa: F401

ADDRESS = f"https://github.com/{atualizar.PROJECT}/releases/download/v9.0/{atualizar.FILE}"
BODY = b"MZ" + bytes(300_000)


def published(tag="v9.0", address=ADDRESS, digest="sha256:" + hashlib.sha256(BODY).hexdigest()):
    return {"tag_name": tag, "assets": [{"name": "outro.txt"}, {"name": atualizar.FILE, "digest": digest, "browser_download_url": address}]}


@pytest.mark.parametrize("tag, than, new", [("v1.3", "1.2.1", True), ("v1.10", "1.9", True), ("v1.3", "1.3", False), ("v1.3.0", "1.3", False),
                                            ("v1.2", "1.3", False), ("teste", "1.3", False), ("", "1.3", False)])
def test_which_version_is_newer(tag, than, new):
    assert bool(atualizar.newer(published(tag), than)) is new


@pytest.mark.parametrize("wrong", [{"address": "https://github.com/outro/projeto/releases/download/v9/Instalar-Ilha.exe"},
                                   {"address": ADDRESS.replace("https", "http")}, {"digest": None}, {"digest": "sha256:abc"}])
def test_only_this_project_and_with_a_fingerprint(wrong):
    with pytest.raises(ValueError):
        atualizar.newer(published(**wrong))


class Answer(io.BytesIO):
    def __init__(self, body):
        super().__init__(body)
        self.headers = {"Content-Length": str(len(body))}


def test_download_is_checked(monkeypatch, tmp_path):
    release, parts = atualizar.newer(published()), []
    monkeypatch.setattr(atualizar, "_open", lambda *_: Answer(BODY))
    assert atualizar.download(release, tmp_path, parts.append).read_bytes() == BODY and parts[-1] == 1 and parts == sorted(parts)
    monkeypatch.setattr(atualizar, "_open", lambda *_: Answer(BODY + b"x"))
    with pytest.raises(OSError):
        atualizar.download(release, tmp_path)
    assert not list(tmp_path.iterdir()), "a changed file must not stay there"
    monkeypatch.setattr(atualizar, "_open", lambda *_: Answer(BODY))
    with pytest.raises(OSError):
        atualizar.download(release, tmp_path, stopped=lambda: True)
    assert not list(tmp_path.iterdir())


def until(right):
    end = time.monotonic() + 5
    while not right() and time.monotonic() < end:
        QTest.qWait(20)
    assert right()


def test_the_button_from_looking_to_opening(rig, monkeypatch, tmp_path):
    opened = []
    release = Release("9.0", ADDRESS, hashlib.sha256(BODY).hexdigest())
    monkeypatch.setattr(atualizar, "look", lambda: release)
    monkeypatch.setattr(atualizar, "_open", lambda *_: Answer(BODY))
    monkeypatch.setattr(atualizar, "start", opened.append)
    monkeypatch.setattr(atualizar.tempfile, "mkdtemp", lambda prefix: str(tmp_path))
    rig.updates = updates = Updates(first=60)
    updates.start()
    try:
        rig.settings("sobre")
        window = rig._settings
        button = lambda: next((b.text() for b in window._stack.currentWidget().findChildren(desktop.TouchButton)), "")
        assert button() == "Procurar"
        updates.ask()
        until(lambda: updates.state == "new" and button() == "Atualizar")
        assert not opened, "only after a click"
        window._stack.currentWidget().grab()
        updates.update()
        until(lambda: opened)
        until(lambda: "instalador" in window._update_row.about)
        assert opened == [tmp_path / atualizar.FILE]
    finally:
        updates.stop()
        assert updates.wait(3000)
        window.close()


def test_no_internet_is_said_and_can_be_tried_again(rig, monkeypatch):
    def fails():
        raise OSError
    monkeypatch.setattr(atualizar, "look", fails)
    updates = Updates(first=60)
    updates.start()
    try:
        updates.ask()
        until(lambda: updates.state == "failed")
        monkeypatch.setattr(atualizar, "look", lambda: None)
        updates.ask()
        until(lambda: updates.state == "latest")
    finally:
        updates.stop()
        assert updates.wait(3000)


def test_the_notice_comes_once_and_can_be_turned_off(rig, monkeypatch):
    rig.update_found("9.0")
    assert rig.state == desktop.NOTICE and "9.0" in rig._notice.title
    rig.go(desktop.IDLE)
    rig.update_found("9.0")
    assert rig.state == desktop.IDLE
    atualizar.OFF.touch()
    looks = []
    monkeypatch.setattr(atualizar, "look", lambda: looks.append(1))
    updates = Updates(first=0.01)
    updates.start()
    QTest.qWait(150)
    assert not looks
    updates.ask()
    until(lambda: looks)
    updates.stop()
    assert updates.wait(3000)
