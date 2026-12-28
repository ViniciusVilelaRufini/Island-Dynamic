"""Spotify with an invented account: nothing goes to the internet, no browser opens and nothing plays."""
import io
import json
import threading
import time
import urllib.error
import urllib.request
from email.message import Message
from urllib.parse import parse_qs, urlsplit

import pytest

pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication

from faceid import spotify

NUMBER = "0123456789abcdef" * 2


@pytest.fixture
def service(tmp_path, monkeypatch):
    QApplication.instance() or QApplication([])
    monkeypatch.setattr(spotify, "STORE", tmp_path / "spotify.bin")
    monkeypatch.setattr(spotify.os, "startfile", lambda _: pytest.fail("opened something"))
    made = spotify.Spotify()
    made._stop.wait = lambda _: False
    made.asked = []

    def answer(method, path, body=None, again=True):
        made.asked.append((method, path, body))
        found = made.answers[path.split("?")[0]]
        if isinstance(found, list):
            found = found.pop(0)
        if isinstance(found, int):
            raise spotify._Status(found)
        return found
    made._api = answer
    return made


def song(n):
    return {"uri": f"spotify:track:{n}", "name": f"Música {n}", "duration_ms": 61000, "artists": [{"name": "Alguém"}, {"name": "Outro"}],
            "album": {"images": [{"url": "https://i.scdn.co/big"}, {"url": "https://i.scdn.co/small"}]}}


def test_what_is_shown():
    assert spotify.tune(song(1)) == spotify.Item("spotify:track:1", "Música 1", "Alguém, Outro", "https://i.scdn.co/small", 61)
    assert spotify.tune({"uri": "e", "name": "Episódio", "show": {"name": "Podcast"}}).about == "Podcast"
    assert spotify.playlist({"uri": "p", "name": "X", "images": None, "items": {"total": 1}}).about == "1 música"
    assert not spotify.cover_allowed("https://scdn.co.exemplo.com/a") and not spotify.cover_allowed("file:///c:/a")
    assert spotify.valid_id(f" {NUMBER.upper()} ") == NUMBER and spotify.valid_id("abc") is None


def test_playlists_and_next_songs(service):
    lists, coming = [], []
    service.playlists.connect(lists.append)
    service.coming.connect(lambda songs, context: coming.append((songs, context)))
    service.answers = {"/me/playlists": [{"items": [{"uri": "a", "name": "A"}, None], "next": "x"}, {"items": [{"uri": "b", "name": "B"}], "next": None}],
                       "/me/player": {"context": None}, "/me/player/queue": {"queue": [song(1)]}}
    service._playlists()
    service._queue()
    assert [i.uri for i in lists[0]] == ["a", "b"] and coming[0][0][0].name == "Música 1" and coming[0][1] == ""
    assert service._wanted == ["https://i.scdn.co/small"]


def test_jumping_to_a_song(service):
    service._next, service._context = [spotify.tune(song(n)) for n in range(3)], "spotify:playlist:x"
    service.answers = {"/me/player/devices": {"devices": [{"id": "d", "is_active": True}]}, "/me/player/play": [404, {}],
                       "/me/player": {}, "/me/player/queue": {}}
    service._jump(1, "spotify:track:1")
    put = [body for method, _, body in service.asked if method == "PUT"]
    assert put == [{"context_uri": "spotify:playlist:x", "offset": {"uri": "spotify:track:1"}}, {"uris": ["spotify:track:1", "spotify:track:2"]}]


def test_the_list_changed_under_the_click(service):
    service._next = [spotify.tune(song(5))]
    service.answers = {"/me/player": {}, "/me/player/queue": {}}
    service._jump(0, "spotify:track:4")
    assert all(method == "GET" for method, *_ in service.asked)


def test_opens_the_player_when_nothing_can_play(service, monkeypatch):
    opened = []
    monkeypatch.setattr(spotify.os, "startfile", opened.append)
    service.answers = {"/me/player/devices": [{"devices": []}, {"devices": []}, {"devices": [{"id": "d 1", "type": "Computer"}]}],
                       "/me/player/play": {}, "/me/player": {}, "/me/player/queue": {}}
    service._play({"context_uri": "p"})
    assert opened == ["spotify:"] and ("PUT", "/me/player/play?device_id=d+1", {"context_uri": "p"}) in service.asked


def test_without_premium(service):
    service.answers = {"/me/player/devices": {"devices": [{"id": "d", "is_active": True}]}, "/me/player/play": 403}
    with pytest.raises(spotify.Refused, match="Premium"):
        service._play({})


def test_connecting(service, monkeypatch):
    got, sent = [], []
    service.connected.connect(lambda ok, text: got.append(ok))

    def browser(address):
        asked = {k: v[0] for k, v in parse_qs(urlsplit(address).query).items()}
        assert asked["code_challenge_method"] == "S256" and asked["redirect_uri"].startswith("http://127.0.0.1:")

        def come_back():
            for state, status in (("errado", 404), (asked["state"], 200)):
                try:
                    with real(f"{asked['redirect_uri']}?code=segredo&state={state}", timeout=5) as page:
                        assert page.status == status
                except urllib.error.HTTPError as e:
                    assert e.code == status
        threading.Thread(target=come_back, daemon=True).start()
    real = urllib.request.urlopen
    monkeypatch.setattr(spotify.os, "startfile", browser)
    monkeypatch.setattr(spotify, "_post", lambda fields: sent.append(fields) or {"access_token": "a", "refresh_token": "r"})
    service._connect(NUMBER, 0)
    assert got == [True] and sent[0]["code"] == "segredo" and 43 <= len(sent[0]["code_verifier"]) <= 128
    assert service.known() and b"refresh" not in spotify.STORE.read_bytes()


@pytest.mark.parametrize("code, still", [(400, False), (503, True)])
def test_renewing(service, monkeypatch, code, still):
    spotify.save({"id": NUMBER, "access": "velho", "refresh": "r", "expires": 0})

    def refuse(_):
        raise urllib.error.HTTPError("", code, "", Message(), io.BytesIO())
    monkeypatch.setattr(spotify, "_post", refuse)
    with pytest.raises((spotify.Refused, spotify._Status)):
        service._access()
    assert service.known() is still
    if still:
        monkeypatch.setattr(spotify, "_post", lambda _: {"access_token": "novo"})  # the old refresh token stays
        assert service._access() == "novo" and spotify.load()["refresh"] == "r"


def test_waits_when_asked_to(service, monkeypatch):
    calls, headers = [], Message()
    headers["Retry-After"] = "60"

    def busy(*_, **__):
        calls.append(1)
        raise urllib.error.HTTPError("", 429, "", headers, io.BytesIO())
    spotify.save({"id": NUMBER, "access": "a", "refresh": "r", "expires": time.time() + 3000})
    monkeypatch.setattr(spotify.urllib.request, "urlopen", busy)
    for _ in range(2):
        with pytest.raises(spotify.Refused, match="esperar"):
            spotify.Spotify._api(service, "GET", "/me/player")
    assert len(calls) == 1
