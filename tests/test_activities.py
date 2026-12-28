"""Downloads, calendar and timer phrases: no network, no real folder, no real calendar."""
from datetime import datetime

import pytest
from dateutil import tz

pytest.importorskip("PySide6")
from faceid import agenda, voice
from faceid.downloads import Watcher, size_text

SP = tz.gettz("America/Sao_Paulo")


def test_download_from_start_to_end():
    w = Watcher()
    assert w.look({"old.pdf": 5}, 1) == (None, [])
    assert w.look({"old.pdf": 5, "x.crdownload": 100}, 2)[0][0] == 100
    now, done = w.look({"old.pdf": 5, "x.crdownload": 1100}, 3)
    assert now[0] == 1100 and now[1] > 0 and not done
    assert w.look({"old.pdf": 5, "film.mp4": 2000}, 4) == (None, ["film.mp4"])
    assert w.look({"old.pdf": 5, "film.mp4": 2000}, 5) == (None, [])


def test_cancelled_download_and_copied_file_are_not_finished_downloads():
    w = Watcher()
    w.look({}, 1)
    w.look({"a.crdownload": 10}, 2)
    assert w.look({}, 3) == (None, [])
    assert w.look({"copied.txt": 9}, 4) == (None, [])


def test_two_downloads_at_once():
    w = Watcher()
    w.look({}, 1)
    w.look({"a.crdownload": 10, "b.crdownload": 10}, 2)
    assert w.look({"a.zip": 10, "b.crdownload": 20}, 3)[1] == ["a.zip"]
    assert w.look({"a.zip": 10, "b.zip": 30}, 4)[1] == ["b.zip"]


def test_sizes():
    assert [size_text(x) for x in (2048, 5.25 * 2**20, 132 * 2**20, 1.5 * 2**30)] == ["2 KB", "5,2 MB", "132 MB", "1,5 GB"]


def event(*lines):
    return "BEGIN:VEVENT\r\n" + "\r\n".join(lines) + "\r\nEND:VEVENT\r\n"


def titles(*events, now=datetime(2026, 12, 28, 8, 0, tzinfo=SP)):
    return [(e.title, e.start.astimezone(SP).strftime("%d %H:%M"))
            for e in agenda.upcoming("BEGIN:VCALENDAR\r\n" + "".join(events) + "END:VCALENDAR", now)]


def test_calendar_times_and_text():
    assert titles(
        event("SUMMARY:Dentista\\, centro", "DTSTART:20261228T150000Z"),
        event("SUMMARY:Reuni", " ão", "DTSTART;TZID=America/Sao_Paulo:20261228T093000"),
        event("SUMMARY:Outlook", 'DTSTART;TZID="E. South America Standard Time":20261228T100000'),
        event("SUMMARY:Feriado", "DTSTART;VALUE=DATE:20261228"),
        event("SUMMARY:Passado", "DTSTART:20261228T090000Z"),
        event("SUMMARY:Cancelado", "STATUS:CANCELLED", "DTSTART:20261228T160000Z"),
        event("SUMMARY:Quebrado", "DTSTART:xx"),
    ) == [("Reunião", "28 09:30"), ("Outlook", "28 10:00"), ("Dentista, centro", "28 12:00")]


def test_repeated_events_moved_skipped_and_ended():
    weekly = ("DTSTART;TZID=America/Sao_Paulo:20261207T090000", )
    assert titles(event("UID:a", "SUMMARY:Aula", *weekly, "RRULE:FREQ=WEEKLY")) == [("Aula", "28 09:00")]
    assert titles(event("UID:a", "SUMMARY:Aula", *weekly, "RRULE:FREQ=WEEKLY;UNTIL=20261221T120000Z")) == []
    assert titles(event("UID:a", "SUMMARY:Aula", *weekly, "RRULE:FREQ=WEEKLY",
                        "EXDATE;TZID=America/Sao_Paulo:20261228T090000")) == []
    assert titles(event("UID:a", "SUMMARY:Aula", *weekly, "RRULE:FREQ=WEEKLY"),
                  event("UID:a", "SUMMARY:Aula nova", "RECURRENCE-ID;TZID=America/Sao_Paulo:20261228T090000",
                        "DTSTART;TZID=America/Sao_Paulo:20261228T110000")) == [("Aula nova", "28 11:00")]


def test_address_is_encrypted_and_checked(monkeypatch, tmp_path):
    monkeypatch.setattr(agenda, "STORE", tmp_path / "a.bin")
    assert agenda.load_address() is None
    agenda.save_address(" webcal://calendar.example.com/private-abc/basic.ics ")
    assert b"private-abc" not in agenda.STORE.read_bytes()
    assert agenda.load_address() == "https://calendar.example.com/private-abc/basic.ics"
    for bad in ("http://x.com/a", "file:///c:/a", "senha"):
        with pytest.raises(ValueError):
            agenda.save_address(bad)


@pytest.mark.parametrize("text,seconds", [
    ("Coloque um timer de 10 minutos.", 600), ("Timer de uma hora e 30 minutos", 5400),
    ("temporizador de vinte segundos", 20), ("Cronômetro de meia hora", 1800), ("timer de uma hora e meia", 5400),
    ("Abra o YouTube e pesquise timer de 10 minutos", None), ("cancele o timer", None), ("espere 10 minutos", None),
])
def test_timer_phrases(text, seconds):
    assert voice.timer_request(text) == seconds
