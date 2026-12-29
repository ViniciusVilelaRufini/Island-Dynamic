"""The desktop island with fake Windows calls: never locks the PC, plays music or changes the volume."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtGui import QMouseEvent
from PySide6.QtCore import QObject, QPoint, Qt, Signal, QEvent, QPointF
from PySide6.QtTest import QTest
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from faceid import desktop
from faceid.desktop import ANSWER, BUSY, FAILED, IDLE, LISTENING, MENU, MUSIC, NOTICE, SCANNING, SUCCESS, TIMER, TRACK, WAITING, WORKING


class FakeVolume:
    level, muted, broken = 0.4, False, False

    def __setattr__(self, name, value):
        if self.broken:
            raise OSError("device removed")
        super().__setattr__(name, value)

    def close(self):
        pass


class FakeWorker(QObject):
    message, camera_on, finished_job, finished = Signal(str), Signal(), Signal(bool, str), Signal()

    def __init__(self):
        super().__init__()
        self.jobs, self.cancelled, self.gone = [], 0, False

    def start(self): pass
    def submit(self, job): self.jobs.append(job)
    def cancel(self): self.cancelled += 1
    def isFinished(self): return self.gone
    def isRunning(self): return False


class FakeIdeas(QObject):
    found = Signal(list)
    made = []

    def __init__(self, who, messages, mail=False):
        super().__init__()
        self.who, self.messages, self.cancelled = who, messages, False
        FakeIdeas.made.append(self)

    def start(self): pass
    def cancel(self): self.cancelled = True
    def isRunning(self): return False
    def wait(self, _): pass


class FakePhoto(QObject):
    found = Signal(str, QImage)
    made = []

    def __init__(self, who):
        super().__init__()
        self.who = who
        FakePhoto.made.append(self)

    def start(self): pass
    def isRunning(self): return False
    def wait(self, _): pass


class FakeWriter(QObject):
    done = Signal(bool, str)
    made = []

    def __init__(self, rules, text, picture=None):
        super().__init__()
        self.rules, self.text, self.picture = rules, text, picture
        FakeWriter.made.append(self)

    def start(self): pass
    def cancel(self): pass
    def isRunning(self): return False


class FakeVoice(QObject):
    level, heard, working, finished_job = Signal(float), Signal(str), Signal(str), Signal(bool, str)
    ready, finished, timer, saying, focus = Signal(), Signal(), Signal(int), Signal(str), Signal(int)
    running = cancelled = paused = spoken = False

    def __init__(self, text=None):
        super().__init__()
        self.text = text

    def start(self): self.running = True
    def isRunning(self): return self.running
    def cancel(self): self.cancelled = True
    def finish_speaking(self): self.spoken = True
    def wait(self, _): pass


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "POSITION", tmp_path / "posicao.json")
    monkeypatch.setattr(desktop.temas, "STORE", tmp_path / "tema.txt")
    monkeypatch.setattr(desktop.botoes, "STORE", tmp_path / "botoes.json")
    monkeypatch.setattr(desktop.extras.copias, "OFF", tmp_path / "sem_copias")
    monkeypatch.setattr("faceid.bandeja.STORE", tmp_path / "bandeja.json")
    for name in ("TOLD", "OFF"):
        monkeypatch.setattr(desktop.atualizar, name, tmp_path / f"versao_{name}")
        monkeypatch.setattr(desktop.resumo, name, tmp_path / name)
    monkeypatch.setattr(desktop.plugins, "FOLDER", tmp_path / "plugins")
    monkeypatch.setattr(desktop.plugins, "ALLOWED", tmp_path / "permitidos.json")
    app = QApplication.instance() or QApplication([])
    calls = []
    volume = FakeVolume()
    monkeypatch.setattr(desktop.winsound, "PlaySound", lambda *a: calls.append("sound"))
    monkeypatch.setattr(desktop.controls, "lock_pc", lambda: calls.append("lock") or True)
    monkeypatch.setattr(desktop.controls, "press_media_key", calls.append)
    monkeypatch.setattr(desktop.controls, "Volume", lambda: volume)
    monkeypatch.setattr(desktop.controls, "full_screen_app_running", lambda: False)
    workers = []
    island = desktop.DesktopIsland(lambda: workers.append(FakeWorker()) or workers[-1], FakeVoice, make_ideas=FakeIdeas, make_chat=FakeVoice, make_writer=FakeWriter, make_photo=FakePhoto)
    island.show()
    island.calls, island.vol, island.workers = calls, volume, workers
    yield island
    island.close()
    app.processEvents()


def click_close(island):
    c = island._close_at()
    QTest.mouseClick(island, Qt.LeftButton, pos=QPoint(int(island.width() / 2 + c.x()), int(desktop.TOP + c.y())))


def end(island, ok=False, text="Cancelado"):
    """What a real request does last: result first, then the thread is gone."""
    v = island._voice
    v.running = False
    v.finished_job.emit(ok, text)
    v.finished.emit()


def click(island):
    QTest.mouseClick(island, Qt.LeftButton, pos=QPoint(island.width() // 2, 16))


def test_click_opens_menu_showing_the_volume_without_changing_it(rig):
    click(rig)
    assert rig.state == MENU and rig.slider.value() == 40 and rig.vol.level == 0.4


def test_menu_actions(rig):
    click(rig)
    for b in (rig.previous_btn, rig.play_btn, rig.next_btn):
        b.click()
    c = desktop.controls
    assert rig.calls == [c.PREVIOUS, c.PLAY_PAUSE, c.NEXT] and rig.state == MENU
    rig.lock_btn.click()
    assert rig.calls[-1] == "lock" and rig.state == IDLE


def test_volume_and_mute(rig):
    click(rig)
    rig.mute_btn.click()
    assert rig.vol.muted
    rig.slider.setValue(70)
    assert rig.vol.level == 0.7 and not rig.vol.muted


def test_audio_device_removed_while_open(rig):
    click(rig)
    type(rig.vol).broken = True
    try:
        rig.slider.setValue(10)
    finally:
        type(rig.vol).broken = False
    assert not rig.slider.isEnabled() and rig.state == MENU


@pytest.mark.parametrize("ok,state", [(True, SUCCESS), (False, FAILED)])
def test_face_test(rig, ok, state):
    click(rig)
    rig.test_face()
    worker = rig.workers[0]
    assert rig.state == WAITING and worker.jobs == ["unlock"]
    worker.camera_on.emit()
    assert rig.state == SCANNING
    click(rig)
    assert worker.cancelled == 1
    worker.finished_job.emit(ok, "fim")
    assert rig.state == state
    rig.test_face()
    assert len(rig.workers) == 1 and worker.jobs == ["unlock"] * 2


def test_worker_that_dies_does_not_leave_the_island_stuck(rig):
    rig.test_face()
    rig.workers[0].gone = True
    rig.workers[0].finished.emit()
    assert rig.state == FAILED
    rig.test_face()
    assert len(rig.workers) == 2


def test_talking(rig):
    click(rig)
    rig.talk_btn.click()
    voice = rig._voice
    assert rig.state == LISTENING and voice.running and "microfone" in rig._text
    voice.ready.emit()
    assert rig._text == "Pode falar"
    voice.level.emit(1.0)
    assert len(rig._levels) == 23 and rig._levels == rig._levels[::-1] and max(rig._levels) == 0.5
    click(rig)
    assert voice.spoken and not voice.cancelled
    voice.heard.emit("abra o bloco de notas")
    voice.working.emit("Olhando a tela…")
    assert rig.state == WORKING and rig._text == "Olhando a tela…"
    rig.grab()
    rig.go(BUSY)
    rig.grab()
    click_close(rig)
    assert voice.cancelled and not rig._again
    end(rig, True, "palavra " * 400)
    assert rig.state == ANSWER and rig._spring.target[1] <= 250 and rig._text.endswith("…")
    rig.grab()
    click_close(rig)
    assert rig.state == IDLE


@pytest.mark.parametrize("state", [WORKING, BUSY])
def test_speaking_again_while_it_works(rig, state):
    rig.talk()
    first = rig._voice
    first.heard.emit("abra o youtube")
    rig.go(state)
    click(rig)
    assert first.cancelled and rig._voice is first
    end(rig)
    assert rig._voice is not first and rig.state == LISTENING and rig._voice.text is None


def test_one_click_answers_a_question(rig):
    rig.talk()
    first = rig._voice
    end(rig, True, "Qual canal?")
    assert rig._voice is first and rig._hint == "Clique para responder"  # the microphone waits for the click
    click(rig)
    assert rig._voice is not first and rig.state == LISTENING


def test_a_pause_continues_only_after_a_click(rig):
    rig.talk()
    first = rig._voice
    first.paused = True
    end(rig, False, "x")
    assert rig.state == ANSWER and "continuar" in rig._hint and rig._voice is first
    click(rig)
    assert rig._voice is not first and rig._voice.text == desktop.voice.CONTINUE and rig.state == WORKING


def test_the_capsule_never_jumps_when_interrupted():
    s = desktop.Spring((116.0, 30.0, 15.0))
    s.target, last = (344.0, 246.0, 40.0), s.value
    for i in range(400):
        if i == 20:
            s.target = (268.0, 38.0, 19.0)
        s.step(0.006)
        assert abs(s.value[0] - last[0]) < 14
        last = s.value
    assert s.settled and s.value == s.target


def song(title="Acima do Sol", playing=True):
    return desktop.Song(title, "Skank", playing, 10, 200, 0)


def cover(color):
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QImage, QMouseEvent
    image = QImage(60, 60, QImage.Format_RGB32)
    image.fill(color)
    b = QBuffer()
    b.open(QBuffer.WriteOnly)
    image.save(b, "PNG")
    return bytes(b.data())


def test_a_new_song_shows_its_name_then_rests_small(rig):
    rig.play_changed(song(), cover(Qt.red))
    assert rig.state == TRACK and rig._accent.red() > 200 > 100 > rig._accent.green()
    rig.grab()
    rig._collapse.timeout.emit()
    assert rig.state == MUSIC
    rig.play_changed(song(), None)  # only the position changed
    assert rig.state == MUSIC and rig._art is not None
    rig.play_changed(song("Garota Nacional"), None)
    assert rig.state == TRACK and rig._art is None


def test_menu_with_a_song(rig):
    rig.play_changed(song(), cover(Qt.blue))
    click(rig)
    assert rig.state == MENU and rig._spring.target[1] == 240 and rig.play_btn.text() == desktop._ICONS["pause"]
    assert rig.play_btn.isVisibleTo(rig.menu) and rig.play_btn.y() < rig.talk_btn.y()
    rig.grab()
    rig.play_changed(None, None)
    assert rig._spring.target[1] == 152 and not rig.play_btn.isVisibleTo(rig.menu)
    rig.go(IDLE)
    assert rig.state == IDLE


def test_paused_music_leaves_after_a_while(rig):
    rig.play_changed(song(playing=False), None)
    assert rig.state == IDLE  # something paused long ago does not appear by itself
    rig.play_changed(song(), None)
    assert rig.state == MUSIC
    rig.play_changed(song(playing=False), None)
    assert rig.state == MUSIC and rig._forget_song.isActive()
    rig._forget_song.stop()
    rig._rest()
    assert rig.state == IDLE


def test_a_new_song_does_not_interrupt_a_request(rig):
    rig.talk()
    rig.play_changed(song(), None)
    assert rig.state == LISTENING
    end(rig, True, "Feito.")
    click_close(rig)
    assert rig.state == MUSIC


def test_position_moves_only_while_playing(monkeypatch):
    from faceid import media
    monkeypatch.setattr(media.time, "time", lambda: 105.0)
    assert media.Song("a", "b", True, 10, 200, 100).now() == 15
    assert media.Song("a", "b", False, 10, 200, 100).now() == 10
    assert media.Song("a", "b", True, 199, 200, 100).now() == 200
    assert media.parse('{"title":"","playing":false}') == (None, None)


def test_timer_from_the_menu_to_the_end(rig, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(desktop.time, "time", lambda: now[0])
    click(rig)
    rig.timer_btn.click()
    assert rig.state == TIMER and rig._timer_rows[0].isVisibleTo(rig.timer_page)
    rig.start_timer(300)
    assert rig.state == MUSIC and rig._live_text() == "5:00"
    now[0] += 60
    rig.go(TIMER)
    rig.pause_btn.click()
    now[0] += 500
    assert rig._live_text() == "4:00" and rig.pause_btn.text() == "Continuar"
    rig.grab()
    rig.pause_btn.click()
    rig.go(IDLE)
    now[0] += 241
    rig._tick()
    assert rig.state == NOTICE and rig._notice.title == "Tempo esgotado" and rig.calls == ["sound"]
    rig.grab()
    click(rig)
    assert rig.state == IDLE and not rig._second.isActive()


def test_cancelled_timer(rig):
    rig.start_timer(60)
    rig.go(TIMER)
    rig.cancel_btn.click()
    assert rig.state == IDLE and not rig._live()


def test_notices_wait_their_turn_and_open_their_program(rig, monkeypatch):
    opened = []
    monkeypatch.setattr(desktop.os, "startfile", opened.append)
    rig.talk()
    rig.message_came("WA!App", "Ana", "bom dia " * 40)
    rig.message_came("WA!App", "Balu", "oi")
    assert rig.state == LISTENING  # never over a request
    end(rig, True, "Feito.")
    click_close(rig)
    assert rig.state == NOTICE and rig._notice.title == "Ana"
    rig.grab()
    rig._collapse.timeout.emit()
    assert rig._notice.title == "Balu"
    click(rig)
    assert rig.state == desktop.REPLY and not opened
    rig.whats_btn.click()
    assert opened == ["shell:AppsFolder\\WA!App"] and rig.state == IDLE


def test_download(rig):
    rig.download_changed((132 * 2**20, 1e6))
    assert rig.state == MUSIC and rig._live_text() == "132 MB"
    rig.grab()
    rig.download_changed(None)
    rig.download_done(r"C:\nowhere\film.mp4")
    assert rig.state == NOTICE and rig._notice.title == "film.mp4"


def test_timer_shares_the_capsule_with_the_song(rig):
    rig.play_changed(song(), cover(Qt.red))
    rig.go(IDLE)
    assert rig._bars_at.target[-1] == 100
    rig.start_timer(60)
    assert rig.state == MUSIC and rig._art_at.target[-1] == 100 and rig._bars_at.target[-1] == 0


def test_appointments_are_announced_once(rig):
    from datetime import datetime, timedelta
    soon = datetime.now().astimezone() + timedelta(minutes=9, seconds=30)
    rig.events_loaded([desktop.agenda.Event("Dentista", soon, "Centro")])
    rig._tick()
    rig._tick()
    assert rig.state == NOTICE and "Centro" in rig._notice.text and not rig._queue
    rig.events_loaded(None)
    assert rig._events


class FakeSpeaker(QObject):
    level, done = Signal(float), Signal()

    def __init__(self):
        super().__init__()
        self.said, self.stopped = [], 0

    def say(self, text):
        self.said.append(text)
        return True

    def feed(self, text):
        self.said.append(text)
        return True

    def end(self): self.ended = True
    def stop(self): self.stopped += 1


@pytest.fixture
def talking(rig):
    rig._speaker = FakeSpeaker()
    rig._speaker.level.connect(rig._hear)
    rig._speaker.done.connect(rig._spoke)
    return rig


def test_answer_is_spoken_and_stays_until_the_end(talking):
    talking.talk()
    end(talking, True, "Abri o YouTube.")
    assert talking._speaker.said == ["Abri o YouTube."] and talking._speaking and not talking._collapse.isActive()
    talking._speaker.level.emit(0.8)
    talking.grab()
    talking._speaker.done.emit()
    assert not talking._speaking and talking._collapse.isActive() and talking.state == ANSWER


def test_talking_again_or_closing_silences_it(talking):
    talking.talk()
    end(talking, True, "Feito.")
    before = talking._speaker.stopped
    click_close(talking)
    assert talking._speaker.stopped > before and not talking._speaking and talking.state == IDLE
    talking._speaker.done.emit()  # late
    assert talking.state == IDLE


def test_cancelled_request_is_not_spoken(talking):
    talking.talk()
    end(talking, False, "Cancelado")
    assert talking._speaker.said == [] and talking._collapse.isActive()


def test_chat_button_beside_the_island_opens_the_chat(rig):
    rig.go(IDLE)
    for spring in (rig._spring, rig._dot_at):
        spring.value = spring.target
    centre, size = rig._dot()
    spot = QPoint(int(rig.width() / 2 + centre.x()), int(desktop.TOP + centre.y()))
    QTest.mouseMove(rig, spot)
    rig.grab()
    QTest.mouseClick(rig, Qt.LeftButton, pos=spot)
    assert rig.state == desktop.CHAT and rig._dot_at.target[-1] == 0
    rig.go(IDLE)
    assert rig.state == IDLE and rig._dot_at.target[-1] == 100


def test_chat_button_hides_with_the_menu(rig):
    click(rig)
    assert rig.state == MENU and rig._dot_at.target[-1] == 0 and not rig._is_dot(desktop.QPointF(rig.width() / 2 + 80, 19))


def video_cover():
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QImage
    image = QImage(320, 180, QImage.Format_RGB32)
    image.fill(Qt.green)
    b = QBuffer()
    b.open(QBuffer.WriteOnly)
    image.save(b, "PNG")
    return bytes(b.data())


def test_video_picture_fills_the_side_of_the_menu(rig):
    rig.play_changed(song("Vídeo"), None)
    click(rig)
    assert rig._spring.target[1] == 240
    rig.play_changed(song("Vídeo"), video_cover())  # the picture often comes a moment later
    assert rig._spring.target[1] == 240 and rig._art_at.target[2:4] == (352.0, 240.0)
    rig.grab()
    rig.play_changed(song("Música"), cover(Qt.red))
    assert rig._spring.target[1] == 240 and rig._art_at.target[2] == 200
    rig.grab()


def test_buttons_sink_and_spring_back(rig):
    click(rig)
    rig._show_page()
    b = rig.mute_btn
    QTest.qWait(500)
    QTest.mousePress(b, Qt.LeftButton)
    QTest.qWait(120)
    assert b._scale < 0.95
    QTest.mouseRelease(b, Qt.LeftButton)
    QTest.qWait(700)
    assert rig.vol.muted and abs(b._scale - 1) < 0.01


def test_the_island_gives_way_under_a_press(rig):
    QTest.mousePress(rig, Qt.LeftButton, pos=QPoint(rig.width() // 2, 16))
    assert rig._spring.target[0] < desktop._SIZES[IDLE][0]
    QTest.mouseRelease(rig, Qt.LeftButton, pos=QPoint(rig.width() // 2, 16))
    assert rig.state == MENU


def test_every_screen_lies_down_and_fits_the_window(rig):
    rig.talk()
    end(rig, True, "Uma resposta bem comprida. " * 30)
    for w, h, _ in [*desktop._SIZES.values(), *desktop._HOVER.values()]:
        assert w <= rig.width() - 20 and h + desktop.TOP <= rig.height() - 8
    rig.play_changed(song(), None)
    assert all(rig.menu.rect().contains(b.geometry()) for b in rig.menu.findChildren(desktop.TouchButton) if b.isVisibleTo(rig.menu))


class FakeDiscord:
    ready = True

    def __init__(self): self.orders = []
    def known(self): return self.ready
    def set_muted(self, on): self.orders.append(("mute", on))
    def set_deaf(self, on): self.orders.append(("deaf", on))
    def leave(self): self.orders.append("leave")


def call(n=3, muted=False):
    from faceid.discord import Person
    return desktop.Call("Sala", tuple(Person(str(i), f"Pessoa {i}", "", i == 1, False, i == 0) for i in range(n)), muted)


def test_discord_call_beside_the_island(rig):
    rig._discord = FakeDiscord()
    rig.go(IDLE)
    assert rig._dots["call"].target[-1] == 0
    rig.call_changed(call())
    for spring in (rig._spring, *rig._dots.values()):
        spring.value = spring.target
    rig.grab()
    centre, _ = rig._dot("call")
    assert centre.x() < 0
    QTest.mouseClick(rig, Qt.LeftButton, pos=QPoint(int(rig.width() / 2 + centre.x()), int(desktop.TOP + centre.y())))
    assert rig.state == desktop.CALL and rig.quiet_btn.fill is None
    rig.grab()
    rig.quiet_btn.click()
    rig.call_changed(call(9, muted=True))
    assert rig.quiet_btn.fill is not None
    rig.grab()
    rig.quiet_btn.click()
    rig.deaf_btn.click()
    rig.leave_btn.click()
    assert rig._discord.orders == [("mute", True), ("mute", False), ("deaf", True), "leave"]
    rig.call_changed(None)
    assert rig.state == IDLE and rig._dots["call"].target[-1] == 0


def test_discord_button_without_a_call_or_a_connection(rig, monkeypatch):
    rig._discord = FakeDiscord()
    click(rig)
    rig.discord_btn.click()
    assert rig.state == NOTICE and "Nenhuma chamada" in rig._notice.title
    asked = []
    monkeypatch.setattr(rig, "ask_discord", lambda: asked.append(1))
    rig._discord.ready = False
    rig.show_call()
    assert asked == [1]


class FakeJob(QObject):
    step, finished_job, finished = Signal(str), Signal(bool, str), Signal()

    def __init__(self, project, text):
        super().__init__()
        self.project, self.text, self.cancelled = project, text, False

    def start(self): pass
    def cancel(self): self.cancelled = True
    def isRunning(self): return False


class FakeAgent:
    make_job, make_dictation = FakeJob, FakeVoice

    def __init__(self, folder): self.folder, self.opened = folder, []
    def projects(self): return [self.folder / "loja", self.folder / "site"]
    def open_editor(self, project=None): self.opened.append(project)


def test_antigravity_request_is_shown_before_it_is_sent(rig, monkeypatch, tmp_path):
    shown, answers = [], [("", False), ("Arrume o botão", True)]

    def dialog(_parent, _title, _label, text, _flags):
        shown.append(text)
        return answers.pop(0)
    monkeypatch.setattr(desktop.QInputDialog, "getMultiLineText", dialog)
    rig._agent = FakeAgent(tmp_path)
    click(rig)
    rig.agent_btn.click()
    assert rig.state == desktop.AGENT and rig._project.name == "loja"
    rig._project_btns[1].click()
    rig.dictate_btn.click()
    assert rig.state == LISTENING
    rig._voice.running = False
    rig._voice.finished_job.emit(True, "arrume o botao")
    QTest.qWait(20)
    assert shown == ["arrume o botao"] and rig._job is None  # refused in the window: nothing sent
    rig.ask_agent()
    job = rig._job
    assert (job.project.name, job.text) == ("site", "Arrume o botão") and rig._dots["agent"].target[2]
    rig.show_agent()
    job.step.emit("Editando arquivos…")
    rig.grab()
    assert rig.stop_btn.isVisibleTo(rig.agent_page) and not rig.write_btn.isVisibleTo(rig.agent_page)
    rig.stop_btn.click()
    QTest.qWait(30)
    assert job.cancelled
    rig.go(IDLE)
    job.finished_job.emit(True, "Botão arrumado.")
    job.finished.emit()
    assert rig.state == NOTICE and rig._job is None and not rig._dots["agent"].target[2]
    click(rig)
    assert rig.state == ANSWER and rig._text == "Botão arrumado."
    click(rig)
    assert rig.state == desktop.AGENT
    rig.open_btn.click()
    assert rig._agent.opened[-1].name == "site" and rig.state == IDLE


def test_claude_code_beside_the_island(rig, tmp_path):
    rig._agent = FakeAgent(tmp_path)
    one = lambda status, step="": desktop.Session("1", "loja", "Carrinho", status, step)
    rig.claude_changed((one("busy", "Editando app.py"),))
    assert rig._dots["agent"].target[2]
    rig.show_agent()
    rig.grab()
    rig.claude_changed((one("waiting"),))
    rig.grab()
    rig.go(IDLE)
    rig.claude_waits(one("waiting"))
    assert rig.state == NOTICE and "precisa" in rig._notice.title
    rig.claude_changed(())
    rig.show_agent()
    rig.grab()
    rig.go(IDLE)
    assert not rig._dots["agent"].target[2]


def capsule_on_screen(island):
    """The capsule with its round buttons, in screen coordinates."""
    w, h, _ = island._spring.value
    x, y = island._spot()
    left, right = x - w / 2, x + w / 2
    for name, spring in island._dots.items():
        if spring.value[2] > 1:
            centre, size = island._dot(name)
            left, right = min(left, x + centre.x() - size / 2), max(right, x + centre.x() + size / 2)
    return left, y, right, y + h


def settle(island):
    for spring in (island._spring, *island._dots.values()):
        spring.value = spring.target
    island._stay_inside()


def drag(island, dx, dy):
    start = QPoint(island.width() // 2, desktop.TOP + 12)
    QTest.mousePress(island, Qt.LeftButton, pos=start)
    begun = island.mapToGlobal(start)
    for part in (0.3, 0.7, 1.0):  # the window moves along, so the place inside it is worked out again
        there = begun + QPoint(int(dx * part), int(dy * part))
        inside = QPointF(island.mapFromGlobal(there))
        island.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, inside, QPointF(there), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(island, Qt.LeftButton, pos=island.mapFromGlobal(there))


def test_dragging_moves_it_without_a_click_and_is_remembered(rig):
    rig.go(IDLE)
    settle(rig)
    before = rig._spot()
    drag(rig, -150, 120)
    settle(rig)
    after = rig._spot()
    assert rig.state == IDLE  # the menu did not open
    assert abs(after[0] - before[0] + 150) <= 2 and abs(after[1] - before[1] - 120) <= 2
    assert desktop.DesktopIsland._load_place()[0] == rig._home
    drag(rig, 140, -115)  # close to the middle and the top: it lands exactly there
    assert (rig._home.x(), rig._home.y()) == (0.5, 0.0)
    click(rig)
    assert rig.state == MENU


@pytest.mark.parametrize("name, x, y", desktop._PLACES)
def test_it_opens_inside_the_screen_from_every_corner(rig, name, x, y):
    rig.play_changed(song(), None)
    rig.call_changed(call())
    rig._home = QPointF(x, y)
    area = rig._area()
    for state in (IDLE, MENU, desktop.CALL, desktop.AGENT, desktop.TIMER, NOTICE, LISTENING, WORKING):
        if state == NOTICE:
            rig._notice = desktop.Notice("a", "b")
        rig.go(state)
        settle(rig)
        left, top, right, bottom = capsule_on_screen(rig)
        assert left >= area.x() and right <= area.x() + area.width(), state
        assert top >= area.y() and bottom <= area.y() + area.height(), state


def test_a_broken_or_missing_place_goes_back_to_the_top(rig):
    for text in ("", "{", '{"x": 9, "y": 0}', '{"x": "a", "y": 0}'):
        desktop.POSITION.write_text(text, "utf-8")
        assert rig._load_place()[0] == QPointF(0.5, 0.0)


def test_moving_from_the_menu_slides_there(rig):
    rig.go(IDLE)
    rig.move_to(1.0, 1.0)
    QTest.qWait(550)
    assert (rig._home.x(), rig._home.y()) == (1.0, 1.0) and rig._load_place()[0] == rig._home


def test_an_answer_already_being_read_goes_on(rig):
    rig._speaker = speaker = FakeSpeaker()
    rig.talk()
    rig._voice.heard.emit("oi")
    rig._voice.saying.emit("Primeira frase.")
    rig._voice.saying.emit("Segunda.")
    before = speaker.stopped
    end(rig, True, "Primeira frase. Segunda.")
    assert rig.state == ANSWER and speaker.said == ["Primeira frase.", "Segunda."] and speaker.stopped == before and speaker.ended
    rig.go(IDLE)
    assert speaker.stopped > before


def test_interrupting_stops_the_reading(rig):
    rig._speaker = speaker = FakeSpeaker()
    rig.talk()
    rig._voice.heard.emit("oi")
    rig._voice.saying.emit("Primeira frase.")
    before = speaker.stopped
    click(rig)
    assert speaker.stopped > before
    rig._voice.saying.emit("Segunda.")
    assert speaker.said == ["Primeira frase."]


def test_every_session_can_be_opened(rig):
    agents = (desktop_agent("Conferir os testes", "Lendo a.py"),)
    many = tuple(desktop.Session(str(n), "loja", f"Conversa {n}", "busy", "Pensando…", recent=("Lendo b.py",),
                                 agents=agents if n == 1 else ()) for n in range(5))
    rig.claude_changed(many)
    rig.show_agent()  # without Antigravity it shows only the sessions
    rig.grab()
    assert rig.state == desktop.AGENT and "1 agente" in rig._agent_lines()[1][2]
    line = lambda n: QPointF(rig.width() / 2, desktop.TOP + rig._list_top() + 4 + desktop._LINE * (n + 0.5))
    assert rig._press_line(line(1)) and rig._looking == "1"
    assert [x[0] for x in rig._agent_lines()] == ["back", "agent", "step"]
    rig.grab()
    assert rig._press_line(line(0)) and rig._looking is None
    rig._first = 99
    rig._fit_agent()
    assert rig._first == 2 and rig._press_line(line(2)) and rig._looking == "4"
    rig.claude_changed(many[:1])
    assert rig._looking is None


def desktop_agent(name, step):
    from faceid.claude_code import Agent
    return Agent(name, step)


def test_shortcut_only_when_alone():
    from faceid.atalho import Shortcut
    down, heard, masked = set(), [], []
    keys = Shortcut(lambda k: k in down, lambda: masked.append(1))
    keys.pressed.connect(lambda: heard.append(1))

    def press(*steps):
        for step in steps:
            down.clear()
            down.update(step)
            keys.look()
    press({0x11}, {0x11, 0x5B}, {0x11, 0x5B}, {0x11}, set())
    assert heard == [1] and masked == [1]
    press({0x11, 0x5B}, {0x11, 0x5B, 0x25}, {0x11, 0x5B}, set())  # Ctrl+Windows+left changes the desktop
    press({0x5B}, set(), {0x11}, set())
    assert heard == [1]


def test_shortcut_talks_and_then_finishes(talking):
    talking.shortcut()
    assert talking._voice is not None
    talking.go(LISTENING)
    talking.shortcut()
    assert talking.state == LISTENING or talking.state in (BUSY, WORKING)


def test_opening_it_again_shows_the_island(rig, monkeypatch, tmp_path):
    monkeypatch.setattr(desktop, "SHOW", tmp_path / "mostrar")
    rig.go(IDLE)
    rig._look_for_call()
    assert rig.state == IDLE
    desktop.SHOW.touch()
    rig._look_for_call()
    assert rig.state == MENU and not desktop.SHOW.exists()


def test_answering_a_message(rig, monkeypatch):
    FakeIdeas.made.clear()
    rig.message_came("WA!App", "Ana", "oi")
    assert not FakeIdeas.made  # nobody else sees the message until it is opened
    rig.message_came("WA!App", "Ana", "que horas? " * 60)
    rig._collapse.timeout.emit()
    click(rig)
    ideas = FakeIdeas.made[-1]
    assert rig.state == desktop.REPLY and len(ideas.messages) == 2
    rig.grab()
    ideas.found.emit(["Que horas é melhor?", "Já te aviso " * 9])
    rig._show_page()
    assert [b.isHidden() for b in rig._idea_btns] == [False, False, True]
    voice = rig._voice
    rig._idea_btns[0].click()
    assert rig._voice is voice and not rig.send_btn.isHidden()  # choosing does not send
    rig.grab()
    rig.back_btn.click()
    assert rig.send_btn.isHidden()
    monkeypatch.setattr(desktop.QInputDialog, "getMultiLineText", lambda *a: ("Às oito", True))
    rig.type_btn.click()
    assert rig.state == desktop.REPLY and rig._letter.draft == "Às oito"
    rig._show_page()
    rig.send_btn.click()
    assert rig.state == WORKING and '"Ana"' in rig._voice.text and '"Às oito"' in rig._voice.text


def test_dictated_reply_waits_for_the_person(rig, monkeypatch):
    monkeypatch.setattr(desktop, "Dictation", FakeVoice)
    rig.open_letter(desktop.Letter("WA!App", "Ana", "oi"))
    rig.say_btn.click()
    said = rig._voice
    assert rig.state == LISTENING and said.text is None
    end(rig, True, "tudo bem")
    assert rig.state == desktop.REPLY and rig._letter.draft == "tudo bem" and rig._voice is said


def test_late_suggestions_for_another_message_are_not_shown(rig):
    FakeIdeas.made.clear()
    rig.open_letter(desktop.Letter("WA!App", "Ana", "oi"))
    rig.open_letter(desktop.Letter("WA!App", "Pedro", "oi"))
    FakeIdeas.made[0].found.emit(["para a Ana"])
    assert FakeIdeas.made[0].cancelled and rig._letter.who == "Pedro" and rig._letter.ideas is None


def test_suggestions_have_no_tools_and_bad_answers_are_ignored(monkeypatch):
    from faceid import respostas, texto
    monkeypatch.setattr(texto, "claude_exe", lambda: "claude.exe")
    args = texto.command(respostas.RULES)
    assert args[args.index("--tools") + 1] == "" and "--strict-mcp-config" in args and "--mcp-config" not in args
    assert respostas.parse('```json\n["a", " b\\n c ", 3, "a", "d", "e"]\n```') == ["a", "b c", "d"]
    assert respostas.parse("não sei") == respostas.parse("[quebrado") == respostas.parse("[1, }]") == []


def test_written_conversation(rig):
    rig.open_chat()
    rig._show_page()
    rig.chat.line.setText("  Abra o site  ")
    rig.chat.send()
    job = rig._voice
    job.running = True
    assert job.text == "Abra o site" and rig.chat.texts() == ["Abra o site", "Pensando…"] and not rig.chat.line.text()
    rig.chat.line.setText("mais uma")
    rig.chat.send()
    assert rig._voice is job and rig.chat.line.text() == "mais uma"  # one at a time, and nothing typed is lost
    job.saying.emit("Um momento.")
    assert rig.chat.texts()[-1] == "Um momento."
    job.working.emit("Agindo no PC…")
    assert rig.state == BUSY  # out of the way
    job.running = False
    job.finished_job.emit(True, "Abri o site. " * 60)
    assert rig.state == desktop.CHAT and rig.chat.texts()[-1].startswith("Abri o site.")
    rig.grab()


def test_answer_after_the_chat_was_closed_is_a_notice(rig):
    rig.open_chat()
    rig._ask_chat("Quanto é dois mais dois?")
    rig.chat_close.click() if rig.chat.isEnabled() else rig.go(IDLE)
    rig._voice.finished_job.emit(True, "Quatro.")
    assert rig.state == NOTICE and rig._notice.text == "Quatro."
    click(rig)
    assert rig.state == desktop.CHAT


def test_spoken_requests_are_in_the_chat_but_dictated_replies_are_not(rig, monkeypatch):
    rig.talk()
    rig._voice.heard.emit("que dia é hoje")
    end(rig, True, "Segunda.")
    assert rig.chat.texts() == ["que dia é hoje", "Segunda."]
    monkeypatch.setattr(desktop, "Dictation", FakeVoice)
    rig.open_letter(desktop.Letter("WA!App", "Ana", "oi"))
    rig._dictate_reply()
    rig._voice.heard.emit("segredo")
    end(rig, True, "segredo")
    rig._send_reply()
    end(rig, True, "Enviei.")
    assert len(rig.chat.texts()) == 2


def test_the_keyboard_is_only_taken_by_the_chat(rig, monkeypatch):
    back = []
    monkeypatch.setattr(desktop.controls, "window_in_front", lambda: 77)
    monkeypatch.setattr(desktop.controls, "bring_back", back.append)
    away = lambda: bool(rig.windowHandle().flags() & desktop.Qt.WindowDoesNotAcceptFocus)
    assert away()
    rig.open_chat()
    assert not away()
    rig.go(IDLE)
    assert away() and set(back) <= {77}


class FakeAnswer(QObject):
    done = Signal(bool, str)
    made = []

    def __init__(self, mail, text):
        super().__init__()
        self.mail, self.text = mail, text
        FakeAnswer.made.append(self)

    def start(self): pass
    def isRunning(self): return False
    def wait(self, _): pass


def test_answering_an_email(rig):
    from faceid.gmail import Mail
    FakeIdeas.made.clear()
    FakeAnswer.made.clear()
    rig._make_answer = FakeAnswer
    rig.mail_came(Mail("Ana", "ana@exemplo.com", "Reunião", "Pode ser às 10?", "<1@x>"))
    assert rig.state == NOTICE and not FakeIdeas.made
    click(rig)
    FakeIdeas.made[-1].found.emit(["Pode sim!"])
    rig._show_page()
    rig._idea_btns[0].click()
    rig.grab()
    assert not FakeAnswer.made
    rig.send_btn.click()
    job = FakeAnswer.made[-1]
    assert (job.mail.address, job.text, rig.state) == ("ana@exemplo.com", "Pode sim!", IDLE)
    job.done.emit(False, "Sem internet")
    click(rig)
    assert rig.state == desktop.REPLY and rig._letter.draft == "Pode sim!"  # nothing written is lost


def test_automatic_emails_are_not_shown_to_claude(rig):
    from faceid.gmail import Mail
    FakeIdeas.made.clear()
    rig.mail_came(Mail("Banco", "no-reply@exemplo.com", "Seu código", "123", automatic=True))
    click(rig)
    assert rig.state == desktop.REPLY and not FakeIdeas.made and rig.say_btn.isHidden() and not rig.whats_btn.isHidden()
    rig.grab()


def test_focus_keeps_notices_for_later(rig):
    rig.start_focus(1500)
    rig.message_came("WA!App", "Ana", "oi")
    assert rig.state == MUSIC and not rig._queue and rig._timer_on()
    rig.grab()
    rig._ends_at = 0
    rig._tick()
    assert rig.state == NOTICE and rig._notice.title == "O tempo de foco terminou" and "1 aviso guardado" in rig._notice.text
    click(rig)
    assert rig.state == NOTICE and rig._notice.title == "Ana" and not rig._focus
    rig.start_focus(1500)
    rig.cancel_timer()
    assert not rig._focus


def test_the_morning_summary_comes_once(rig, monkeypatch):
    monkeypatch.setattr(desktop.resumo, "idle_seconds", lambda: 1)
    monkeypatch.setattr(desktop.resumo, "is_time", lambda now, idle: not desktop.resumo.TOLD.exists())
    rig._good_morning()
    assert rig.state == NOTICE and rig._notice.title == "Bom dia"
    FakeWriter.made.clear()
    click(rig)
    assert rig.state == desktop.CHAT and len(FakeWriter.made) == 1
    FakeWriter.made[0].done.emit(True, "Dia livre")
    assert rig.chat.texts()[-1] == "Dia livre"
    rig.go(IDLE)
    rig._good_morning()
    assert rig.state == IDLE


def test_colours_stay_dark(rig):
    rig._set_theme(QColor("#ffffff"))
    assert rig._skin.lightnessF() <= 0.21 and desktop.temas.load().name() == rig._skin.name()
    rig._set_theme(QColor("#000000"))
    assert rig._skin.name() == "#000000"


def test_a_plugin_runs_only_after_it_is_allowed_and_again_when_it_changes(rig, monkeypatch):
    asked, answers = [], [desktop.QMessageBox.No, desktop.QMessageBox.Yes, desktop.QMessageBox.No]
    monkeypatch.setattr(desktop.QMessageBox, "warning", lambda *a: asked.append(1) or answers.pop(0))
    folder = desktop.plugins.folder()
    assert {p.name for p in desktop.plugins.found()} == {"Cara ou coroa", "Curiosidade do dia"}
    path = folder / "meu.py"
    path.write_text('"""Meu"""\ndef executar(ilha):\n    ilha.avisar("Olá", "teste")\n', encoding="utf-8")
    get = lambda: next(p for p in desktop.plugins.found() if p.file == "meu.py")

    def run():
        before = len(rig._writers)
        rig.run_plugin(get())
        for job in rig._writers[-1:]:
            job.wait(3000)
        QApplication.processEvents()
    rig._writers = []
    run()
    assert asked == [1] and not rig._writers and rig.state == IDLE
    run()
    assert rig.state == NOTICE and rig._notice.title == "Olá"
    rig.go(IDLE)
    run()
    assert len(asked) == 2
    path.write_text('"""Meu"""\ndef executar(ilha):\n    pass\n', encoding="utf-8")
    rig._writers = []
    run()
    assert len(asked) == 3 and not rig._writers
    path.write_text("def (", encoding="utf-8")
    assert get().name == "meu (com erro)"


def test_whatsapp_conversations(rig):
    rig._make_ideas = FakeIdeas
    FakePhoto.made.clear()
    for who, text in (("Ana", "oi"), ("Beto", "e aí"), ("Ana", "vamos?")):
        rig.message_came("WA!App", who, text)
    assert rig._unread == {"Beto": 1, "Ana": 2} and {j.who for j in FakePhoto.made} == {"Ana", "Beto"}
    picture = QImage(96, 96, QImage.Format_RGB32)
    picture.fill(QColor("red"))
    FakePhoto.made[0].found.emit("Ana", picture)
    rig._queue.clear()
    rig.go(IDLE)
    assert rig._dots["people"].target[2] == 100
    rig.grab()
    rig.open_chats()
    rig._show_page()
    assert rig._with == "Ana" and rig.talk_page.texts() == ["oi", "vamos?"] and "Ana" not in rig._unread
    assert [row[0] for row in rig.people.rows] == ["Ana", "Beto"]
    rig.grab()
    rig.message_came("WA!App", "Ana", "responde")
    assert rig.talk_page.texts()[-1] == "responde" and "Ana" not in rig._unread
    rig.talk_page.line.setText("para a Ana")
    rig.people.chosen.emit("Beto")
    assert rig._with == "Beto" and not rig.talk_page.line.text()  # not sent to somebody else


@pytest.mark.parametrize("answer, kept", [("Enviada para o Beto.", True), ("Não enviada: não achei a conversa.", False)])
def test_sending_from_a_conversation(rig, answer, kept):
    rig.message_came("WA!App", "Beto", "e aí")
    rig._queue.clear()
    rig.open_chats("Beto")
    rig.talk_page.line.setText("tudo certo")
    rig.talk_page.send()
    assert rig.state == WORKING and '"Beto"' in rig._voice.text and '"tudo certo"' in rig._voice.text
    end(rig, True, answer)
    assert (rig._talks["Beto"][-1][:2] == (True, "tudo certo")) is kept
    assert bool(rig._letter.draft) is not kept


def test_every_page_can_be_drawn(rig, monkeypatch):
    """An error while drawing closes the whole island, and Qt does not raise it."""
    import sys
    wrong = []
    monkeypatch.setattr(sys, "unraisablehook", wrong.append)
    monkeypatch.setattr(sys, "excepthook", lambda *a: wrong.append(a))
    rig._letter = desktop.Letter("WA!App", "Ana", "oi", ideas=["Oi!"])
    rig._talks["Ana"] = [(False, "oi", 0.0)]
    for state, page in rig._pages.items():
        rig.go(state)
        rig._show_page()
        for button in page.findChildren(desktop.TouchButton):
            button.grab()
        rig.grab()
    assert not wrong


class FakeSpotify(QObject):
    playlists, coming, cover = Signal(list), Signal(list, str), Signal(str, QImage)
    connected, trouble = Signal(bool, str), Signal(str)

    def __init__(self):
        super().__init__()
        self.did = []

    def known(self): return True
    def refresh(self, lists=True): self.did.append(("refresh", lists))
    def play(self, uri): self.did.append(("play", uri))
    def play_next(self, n, uri): self.did.append(("next", n, uri))
    def start(self): pass
    def stop(self): pass
    def wait(self, _): pass


def test_spotify_page(rig):
    from faceid.spotify import Item
    fake = rig._spotify = FakeSpotify()
    rig.open_spotify()
    assert rig.state == desktop.TUNES and fake.did == [("refresh", True)]
    rig._show_page()
    rig._playlists_came([Item("p:1", "Foco", "12 músicas", "https://i.scdn.co/a"), Item("p:2", "Treino")])
    rig._next_came([Item("t:1", "Um", "Alguém", "", 61), Item("t:1", "Um", "Alguém", "", 61)], "p:2")
    rig._cover_came("https://i.scdn.co/a", QImage(96, 96, QImage.Format_RGB32))
    assert rig.lists.now == "p:2" and rig.coming.rows[0][4] == "1:01"
    rig.grab()
    QTest.mouseClick(rig.lists, Qt.LeftButton, pos=QPoint(30, 20))
    QTest.mouseClick(rig.coming, Qt.LeftButton, pos=QPoint(30, 60))
    assert fake.did[1:] == [("play", "p:1"), ("next", 1, "t:1")]
    rig._spotify_trouble("Sem internet")
    assert rig.state == NOTICE and rig._notice.text == "Sem internet"


def test_spotify_asks_to_connect_first(rig, monkeypatch):
    fake, asked = FakeSpotify(), []
    fake.known = lambda: False
    rig._spotify = fake
    monkeypatch.setattr(rig, "ask_spotify", lambda: asked.append(1))
    rig.open_spotify()
    assert asked and rig.state != desktop.TUNES and not fake.did


def drag_button(widget, start, end):
    QTest.mousePress(widget, Qt.LeftButton, pos=start.toPoint())
    for n in range(1, 6):
        at = start + (end - start) * (n / 5)
        widget.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, at, at, Qt.NoButton, Qt.LeftButton, Qt.NoModifier))
    QTest.mouseRelease(widget, Qt.LeftButton, pos=end.toPoint())


def test_editing_the_buttons(rig):
    from faceid import botoes
    rig.settings("botoes")
    e = rig._settings.editor
    press = lambda key: QTest.mouseClick(e, Qt.LeftButton, pos=e.places()[key].toPoint())
    press("chat")
    assert "Cabem" in e.hint and "chat" not in rig._order  # full
    press("discord")
    press("chat")
    press(botoes.TALK)
    assert rig._order == ["timer", "agenda", "spotify", "talk", "agent", "lock", "chat"]
    drag_button(e, e.places()["chat"], e.places()["timer"])
    assert rig._order[0] == "chat"
    drag_button(e, e.places()["lock"], QPointF(300, 330))
    drag_button(e, e.places()["talk"], QPointF(300, 330))  # it can move, not leave
    assert "lock" not in rig._order and "talk" in rig._order
    order, _ = botoes.load(rig._buttons)
    assert order == rig._order
    rig.open_menu()
    assert not rig.lock_btn.isVisibleTo(rig.menu) and rig.chat_btn.isVisibleTo(rig.menu)
    row = [rig._buttons[k].geometry() for k in rig._order]
    assert all(a.right() < b.left() + 1 for a, b in zip(row, row[1:])) and row[-1].right() <= 728
    rig._buttons_changed(list(botoes.DEFAULT), True)
    assert e.order == rig._order
    assert rig._order == list(botoes.DEFAULT)


def test_own_shortcuts(rig, monkeypatch):
    from faceid import botoes
    opened = []
    monkeypatch.setattr(botoes, "open_target", opened.append)
    rig._buttons_changed([k for k in rig._order if k != "discord"])
    rig._add_link("Um site de nome comprido", "https://exemplo.com")
    assert rig._order[-1] == "link1" and botoes.load(rig._buttons)[1] == {"link1": ("Um site de nome comprido", "https://exemplo.com")}
    rig.open_menu()
    rig.grab()
    rig.settings("botoes")
    rig._buttons["link1"].click()
    assert opened == ["https://exemplo.com"]
    rig._buttons_changed([k for k in rig._order if k != "link1"], True)
    e = rig._settings.editor
    QTest.mouseClick(e, Qt.LeftButton, pos=(e.places()["link1"] + QPointF(-18, -17)).toPoint())
    assert "link1" not in rig._buttons and "link1" not in rig._order and not botoes.load(rig._buttons)[1]


def test_what_a_shortcut_may_open_and_a_broken_file(rig):
    from faceid import botoes
    assert botoes.site("youtube.com") == "https://youtube.com" and botoes.site("isto nao") is None and botoes.site("file:///c:/a.b") is None
    assert botoes.target(r"C:\x\a.exe") and not botoes.target(r"C:\x\a.bat") and not botoes.target("a.exe") and not botoes.target("ms-settings:x")
    for text in ("quebrado", "[]", '{"order": 3, "links": {}}', '{"order": ["timer"], "links": {"a": ["x", "calc:"]}}'):
        botoes.STORE.write_text(text)
        order, links = botoes.load(rig._buttons)
        assert "talk" in order and not links


def test_settings_window(rig, monkeypatch, tmp_path):
    from faceid import ajustes
    wrong = []
    monkeypatch.setattr(desktop.sys, "unraisablehook", wrong.append)
    monkeypatch.setattr(desktop.sys, "excepthook", lambda *a: wrong.append(a))
    monkeypatch.setattr(desktop, "NO_SHORTCUT", tmp_path / "sem_atalho")
    monkeypatch.setattr(ajustes.speech, "CHOICE", tmp_path / "fala.txt")
    monkeypatch.setattr(ajustes.Accounts, "check", lambda self: None)
    monkeypatch.setattr(desktop.controls, "window_in_front", lambda: 77)
    QTest.mouseClick(rig, Qt.RightButton, pos=QPoint(rig.width() // 2, 16))
    s = rig._settings
    assert s.isVisible() and s.window_before == 77
    app = QApplication.instance()
    for key, *_ in ajustes.PAGES:
        s.side.chosen.emit(key)
        app.processEvents()
        s.grab()
        assert s.side.now == key and s._stack.currentWidget() is s._shown[key]
    assert not wrong and s.editor.width() == s.accounts.width() == ajustes.INSIDE

    s.open_page("aparencia")
    app.processEvents()
    colors, places = s._shown["aparencia"].findChild(ajustes.Colors), s._shown["aparencia"].findChild(ajustes.Places)
    QTest.mouseClick(places, Qt.LeftButton, pos=places.spot(5).center().toPoint())
    assert (rig._home.x(), rig._home.y()) == (1.0, 1.0)
    QTest.mouseClick(colors, Qt.LeftButton, pos=colors.spot(2).toPoint())
    assert rig._skin.name() == desktop.temas.readable(QColor(desktop.temas.THEMES["Azul-noite"])).name()

    s.open_page("voz")
    monkeypatch.setattr(rig, "keys", type("K", (), {"start": lambda s: rig.calls.append("on"), "stop": lambda s: rig.calls.append("off")})())
    switch = s._shown["voz"].findChild(ajustes.Switch)
    switch.click()
    switch.click()
    assert rig.calls[-2:] == ["off", "on"]
    rows = s._shown["voz"].findChildren(ajustes.Row)
    next(r for r in rows if r.title == "Sem voz")._action()
    app.processEvents()
    assert ajustes.speech.chosen() is None
    assert [r.title for r in s._shown["voz"].findChildren(ajustes.Row) if r.mark] == ["Sem voz"]

    s.open_page("foco")
    next(b for b in s._shown["foco"].findChildren(desktop.TouchButton) if b.text() == "50 min").click()
    assert rig._focus and not s.isVisible()


def test_selected_text_goes_back_to_the_program(rig, monkeypatch):
    from faceid import ajustes
    back, used = [], []
    monkeypatch.setattr(ajustes.controls, "bring_back", back.append)
    monkeypatch.setattr(rig, "use_text", lambda action, window: used.append((action, window)))
    rig.settings("acoes", 55)
    rig._settings._use_text("Resumir")
    QTest.qWait(260)
    assert back == [55] and used == [("Resumir", 55)] and not rig._settings.isVisible()
