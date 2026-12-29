"""The tray, the latest copies, appointments with a link, the PC, copies of files and the capture. Nothing real is touched:
an invisible screen with its own clipboard, invented files and no Claude."""
import base64
import json
from datetime import datetime, timedelta

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDragLeaveEvent, QDropEvent, QImage, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from faceid import agenda, bandeja, captura, copias, desktop, downloads, extras, monitor, texto
from faceid.desktop import COPIES, IDLE, MEET, MENU, MORE, MUSIC, NOTICE, PC, TRAY
from test_desktop_island import FakeWriter, rig  # noqa: F401


@pytest.fixture
def files(tmp_path):
    made = [tmp_path / n for n in ("a.txt", "b.txt", "c.txt")]
    for f in made:
        f.write_text("x")
    return [str(f) for f in made]


_HELD = []  # Qt's events only point to it


def dragged(paths):
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(p) if "://" not in p else QUrl(p) for p in paths])
    _HELD.append(mime)
    return mime


# ---- tray ----
def test_files_are_dropped_kept_and_taken_again(rig, files):
    mime = dragged(files[:2])
    enter = QDragEnterEvent(QPoint(396, 16), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(rig, enter)
    assert enter.isAccepted() and enter.dropAction() == Qt.CopyAction and rig.state == TRAY and rig.tray.waiting
    drop = QDropEvent(QPointF(396, 60), Qt.CopyAction | Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
    QApplication.sendEvent(rig, drop)
    assert drop.dropAction() == Qt.CopyAction, "a move would delete the original"
    assert rig.tray.paths == files[:2] and not rig.tray.waiting and rig._close_menu.isActive()
    assert bandeja.load() == files[:2]
    rig._show_page()
    taken = []
    rig.tray._take = lambda source, paths, picture: taken.append(paths)
    for n in (0, 1):
        at = rig.tray.box(n).center().toPoint()
        QTest.mousePress(rig.tray, Qt.LeftButton, pos=at)
        QTest.mouseMove(rig.tray, at + QPoint(30, 5))
        move = desktop.QPointF(at + QPoint(40, 5))
        from PySide6.QtGui import QMouseEvent
        from PySide6.QtCore import QEvent
        QApplication.sendEvent(rig.tray, QMouseEvent(QEvent.MouseMove, move, rig.tray.mapToGlobal(move), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    assert taken[0] == files[:2] and files[:1] in taken
    rig.go(IDLE)
    assert rig._dots["tray"].target[-1] == 100, "a round button shows that something is there"


def test_a_page_dragged_from_the_browser_is_not_a_file(rig):
    enter = QDragEnterEvent(QPoint(396, 16), Qt.CopyAction, dragged(["https://example.com/a.png"]), Qt.LeftButton, Qt.NoModifier)
    enter.ignore()
    QApplication.sendEvent(rig, enter)
    assert not enter.isAccepted() and rig.state == IDLE


def test_leaving_without_dropping_closes_the_tray(rig, files):
    QApplication.sendEvent(rig, QDragEnterEvent(QPoint(396, 16), Qt.CopyAction, dragged(files), Qt.LeftButton, Qt.NoModifier))
    QApplication.sendEvent(rig, QDragLeaveEvent())
    assert not rig.tray.waiting and rig._close_menu.isActive() and not rig.tray.paths


def test_tray_forgets_what_is_gone_and_can_be_emptied(rig, files, tmp_path):
    rig.tray.add(files + files)
    assert rig.tray.paths == files
    (tmp_path / "a.txt").unlink()
    rig.go(TRAY)
    assert rig.tray.paths == files[1:]
    QTest.mouseClick(rig.tray, Qt.LeftButton, pos=rig.tray._cross(1).toPoint())
    assert rig.tray.paths == files[2:]
    rig.tray.add(files[1:2])
    QTest.mouseClick(rig.tray, Qt.LeftButton, pos=rig.tray._cross(0).toPoint())
    assert rig.tray.paths == [] and (tmp_path / "b.txt").exists(), "the files themselves stay"


def test_a_broken_tray_file_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(bandeja, "STORE", tmp_path / "x.json")
    for text in ("{", "5", '["relativo.txt", 3, null]'):
        bandeja.STORE.write_text(text)
        assert bandeja.load() == []


# ---- copies ----
@pytest.fixture
def copies():
    app = QApplication.instance() or QApplication([])
    c = copias.Copies(is_secret=lambda: c.hide)
    c.hide = False
    c.use(True)
    yield c
    c.use(False)
    app.clipboard().clear()


def test_copies_are_kept_without_repeating(copies, files):
    board = QApplication.clipboard()
    for text in ("um", "dois", "um"):
        board.setText(text)
        QTest.qWait(120)
    assert [c.text for c in copies.kept] == ["um", "dois"]
    board.setMimeData(dragged(files[:2]))
    QTest.qWait(120)
    assert copies.kept[0].title == "a.txt, b.txt" and copies.kept[0].about == "2 arquivos"
    picture = QImage(300, 200, QImage.Format_RGB32)
    picture.fill(Qt.red)
    board.setImage(picture)
    QTest.qWait(120)
    assert copies.kept[0].about == "300 × 200" and copies.pictures[copies.kept[0].key].width() == 96
    assert copies.use_again(copies.kept[-1].key).text == "dois" and board.text() == "dois"


def test_secrets_and_the_island_itself_are_not_kept(copies):
    copies.hide = True
    QApplication.clipboard().setText("senha")
    QTest.qWait(120)
    copies.hide, copies.quiet = False, True
    QApplication.clipboard().setText("texto selecionado")
    QTest.qWait(120)
    assert copies.kept == []


def test_history_has_limits_and_turning_it_off_forgets(copies):
    for n in range(40):
        copies.add(copias.Copy(text=str(n)))
    for n in range(5):
        image = QImage(20 + n, 20, QImage.Format_RGB32)
        image.fill(QColor("blue"))
        copies.add(copias.Copy(image=image))
    assert len(copies.kept) == copias.MOST and sum(c.image is not None for c in copies.kept) == copias.MOST_IMAGES
    copies.use(False)
    QApplication.clipboard().setText("depois")
    QTest.qWait(120)
    assert not copies.kept and not copies.pictures


def test_page_of_copies(rig):
    rig.use_copies(True)
    rig.copies.add(copias.Copy(text="https://example.com"))
    rig.go(COPIES)
    assert rig.copies_list.rows[0][1:3] == ("https://example.com", "Link")
    rig.copies_list.chosen.emit(rig.copies_list.rows[0][0])
    assert rig.state == NOTICE and QApplication.clipboard().text() == "https://example.com"
    rig.use_copies(False)
    assert copias.OFF.exists() and not rig.copies.on


# ---- appointments ----
def calendar(*lines):
    now = datetime(2026, 12, 28, 8, 0, tzinfo=agenda.tz.UTC)
    return agenda.upcoming("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nSUMMARY:Reunião\r\nDTSTART:20261228T090000Z\r\n" + "\r\n".join(lines)
                           + "\r\nEND:VEVENT\r\nEND:VCALENDAR", now)[0]


@pytest.mark.parametrize("line, link, place", [
    ("X-GOOGLE-CONFERENCE:https://meet.google.com/abc-defg-hij", "https://meet.google.com/abc-defg-hij", "Google Meet"),
    ("DESCRIPTION:Entre em <a href=\"https://us02web.zoom.us/j/123?pwd=a&amp;b=1\">aqui</a>", "https://us02web.zoom.us/j/123?pwd=a&b=1", "Zoom"),
    ("LOCATION:https://teams.microsoft.com/l/meetup-join/19%3ameeting_x/0?context=%7b%7d", "https://teams.microsoft.com/l/meetup-join/19%3ameeting_x/0?context=%7b%7d", "Microsoft Teams"),
    ("DESCRIPTION:https://meet.google.com.example.com/abc-defg-hij https://evil.example/zoom.us/j/1", "", ""),
    ("DESCRIPTION:https://evilzoom.us/j/1 http://zoom.us/j/1", "", ""),
    ("LOCATION:Sala 3", "", "Sala 3")])
def test_links_only_from_known_sites(line, link, place):
    e = calendar(line)
    assert (e.link, agenda.where(e)) == (link, place)


def event(minutes, title="Reunião", link="https://meet.google.com/abc-defg-hij"):
    return agenda.Event(title, datetime.now().astimezone() + timedelta(minutes=minutes), "", link)


def test_countdown_in_the_small_capsule_and_joining(rig, monkeypatch):
    opened = []
    monkeypatch.setattr(extras.webbrowser, "open", opened.append)
    rig.events_loaded([event(5)])
    rig._told.add((rig._events[0], 600))
    rig._tick()
    assert rig.state == MUSIC and rig._live_text() in ("5:00", "4:59")
    monkeypatch.setattr(agenda, "load_address", lambda: "x")
    rig._agenda = object()
    rig.show_agenda()
    assert rig.state == MEET and not rig.join_btn.isHidden()
    rig.join_btn.click()
    assert opened == ["https://meet.google.com/abc-defg-hij"]
    rig._enter_call("https://example.com/")
    assert len(opened) == 1
    rig.events_loaded([event(200, link="")])
    rig._tick()
    assert rig.state == IDLE and rig._live_text() == ""
    rig.show_agenda()
    assert rig.join_btn.isHidden()


@pytest.mark.parametrize("seconds, words", [(-200, "Começou há 3 min"), (-5, "Começa agora"), (40, "Começa em 1 min"), (720, "Começa em 12 min"),
                                            (3600, "Começa em 1 h"), (5400, "Começa em 1 h 30")])
def test_time_left(seconds, words):
    assert extras.left_until(seconds) == words


# ---- PC ----
def test_devices_are_joined_by_the_real_thing():
    assert monitor.merge([(b"1", "Fone", True, None), (b"1", "", None, 80), (b"2", "Mouse velho", False, 20), (b"3", "Teclado", True, None)]) == \
        (("Fone", 80), ("Teclado", None))


def test_busy():
    assert monitor.busy((0, 0), (25, 100)) == 75 and monitor.busy((5, 5), (5, 5)) == 0


def test_the_pc_is_only_asked_while_its_page_is_open(rig):
    class Watched:
        on = None

        def watch(self, on): self.on = on
    rig._monitor = Watched()
    rig.go(PC)
    assert rig._monitor.on
    rig.gauges.show_reading(monitor.Reading(95, (8, 16), (1, 4), (12, False), (("Fone", 15),)))
    assert [(r[0], r[3]) for r in rig.gauges.rings()][0] == ("Processador", "#ff453a") and rig.gauges.rings()[3][3] == "#ff453a"
    rig.gauges.grab()
    rig.go(IDLE)
    assert rig._monitor.on is False


# ---- copies of files ----
def test_how_far_a_copy_is(rig):
    assert downloads.copying(["45% concluído", "Pausado - 55% concluído", "Calculando"]) == pytest.approx(0.5)
    assert downloads.copying([]) is None and downloads.copying(["Cancelando"]) is None
    rig.copy_changed(0.45)
    assert rig.state == MUSIC and rig._live_text() == "45%"
    rig.grab()
    rig.copy_changed(None)
    assert rig.state == IDLE


# ---- capture ----
def test_choosing_a_part_of_the_screen(rig, monkeypatch):
    whole = QPixmap(1200, 600)
    whole.fill(Qt.blue)
    monkeypatch.setattr(captura, "picture_of_screen", lambda: (QRect(0, 0, 1200, 600), whole))
    rig.capture()
    assert not rig.isVisible()
    rig._yield_to_full_screen()
    assert not rig.isVisible(), "it must not come back into the picture"
    QTest.qWait(300)
    shot = rig._shot
    QTest.mousePress(shot, Qt.LeftButton, pos=QPoint(100, 100))
    from PySide6.QtCore import QEvent
    from PySide6.QtGui import QMouseEvent
    to = QPointF(400, 300)
    QApplication.sendEvent(shot, QMouseEvent(QEvent.MouseMove, to, to, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(shot, Qt.LeftButton, pos=QPoint(400, 300))
    shot.grab()
    assert shot._bar.isVisible() and shot.rect().contains(shot._bar.geometry()) and shot.part().width() == 300
    shot._choose(captura.READ)
    assert rig.isVisible() and rig._shot is None and rig.state == desktop.CHAT
    job = FakeWriter.made[-1]
    assert job.rules == captura.RULES[captura.READ] and job.picture.startswith(b"\x89PNG")
    job.done.emit(True, "Olá")
    assert QApplication.clipboard().text() == "Olá" and rig.chat.texts()[-1].startswith("Olá")


def test_no_text_does_not_replace_what_was_copied(rig):
    QApplication.clipboard().setText("antes")
    image = QImage(50, 50, QImage.Format_RGB32)
    image.fill(Qt.white)
    rig._captured(captura.READ, image)
    FakeWriter.made[-1].done.emit(True, captura.NO_TEXT)
    assert QApplication.clipboard().text() == "antes" and "Não encontrei" in rig.chat.texts()[-1]


def test_giving_up_on_the_capture_brings_the_island_back(rig, monkeypatch):
    picture = QPixmap(200, 200)
    picture.fill(Qt.blue)
    monkeypatch.setattr(captura, "picture_of_screen", lambda: (QRect(0, 0, 200, 200), picture))
    rig.capture()
    QTest.qWait(300)
    QTest.keyClick(rig._shot, Qt.Key_Escape)
    assert rig.isVisible() and rig._shot is None


def test_large_pictures_are_made_smaller():
    assert max(QImage.fromData(captura.png(QImage(4000, 1000, QImage.Format_RGB32))).size().toTuple()) == captura.LARGEST


def test_claude_receives_the_picture(monkeypatch, tmp_path):
    seen = {}

    class Process:
        returncode = 0

        def __init__(self, command, **_): seen["command"] = command

        def communicate(self, text, timeout):
            seen["sent"] = json.loads(text)
            return 'lixo\n{"type":"system"}\n{"type":"result","is_error":false,"result":" Olá "}\n', None
    monkeypatch.setattr(texto, "WORK", tmp_path)
    monkeypatch.setattr(texto, "claude_exe", lambda: "claude")
    monkeypatch.setattr(texto, "brain", lambda: "claude")
    monkeypatch.setattr(texto.subprocess, "Popen", Process)
    assert texto.write("regras", "oi", picture=b"png") == "Olá"
    content = seen["sent"]["message"]["content"]
    assert base64.b64decode(content[0]["source"]["data"]) == b"png" and content[1]["text"] == "oi"
    assert seen["command"][seen["command"].index("--tools") + 1] == ""


# ---- the other buttons ----
def test_every_button_is_in_the_menu_or_behind_the_dots(rig):
    rig.open_menu()
    rig._show_page()
    rig.more_btn.click()
    assert rig.state == MORE
    rig._show_page()
    for key, button in rig._buttons.items():
        page = rig.menu if key in rig._order else rig.more_page
        assert button.parent() is page and page.rect().contains(button.geometry()), key
    rig._buttons_changed(["tray", "talk"])
    assert rig.tray_btn.parent() is rig.menu and rig.timer_btn.parent() is rig.more_page
    rig.go(MORE)
    rig._show_page()
    assert rig.timer_btn.isVisible() and rig.rect().contains(rig.more_page.geometry())
    rig.go(MENU)
