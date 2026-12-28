"""Gmail with an invented server: nothing leaves this PC and no account is read."""
import imaplib
import smtplib

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from faceid import gmail

KEY = "abcd efgh ijkl mnop"
RAW = """From: =?utf-8?q?Jo=C3=A3o_Exemplo?= <joao@exemplo.com>
Reply-To: equipe@exemplo.com
Subject: =?utf-8?q?Reuni=C3=A3o?=
Message-ID: <a/1@exemplo.com>
References: <0@exemplo.com>
Content-Type: text/html; charset=utf-8

<style>p{color:red}</style><p>Pode ser &agrave;s 10?</p><p>Obrigado</p>
"""


@pytest.fixture(autouse=True)
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(gmail, "STORE", tmp_path / "gmail.bin")
    return gmail.STORE


def test_reading():
    m = gmail.read(RAW.encode())
    assert (m.who, m.address, m.subject, m.automatic) == ("João Exemplo", "equipe@exemplo.com", "Reunião", False)
    assert m.text == "Pode ser às 10?\nObrigado"
    assert m.page.endswith("#search/rfc822msgid%3Aa%2F1%40exemplo.com") and m.thread == "<0@exemplo.com> <a/1@exemplo.com>"
    quoted = b"From: a@b.co\nContent-Type: text/plain; charset=nope\n\noi\n\nEm seg., 3 de mar. de 2026, Ana escreveu:\n> antes"
    assert gmail.read(quoted).text == "oi"


@pytest.mark.parametrize("header", ["From: x <no-reply@exemplo.com>", "From: x <naoresponda@exemplo.com>",
                                    "From: x <a@exemplo.com>\nAuto-Submitted: auto-generated", "Subject: nobody"])
def test_nobody_reads_the_answers(header):
    assert gmail.read(f"{header}\n\ncódigo 123".encode()).automatic


def test_account_is_encrypted_and_the_normal_password_is_refused(store):
    gmail.save_account(*gmail.clean_account(" ana@exemplo.com ", KEY))
    assert gmail.load_account() == ("ana@exemplo.com", "abcdefghijklmnop")
    assert b"abcdefgh" not in store.read_bytes() and b"ana@" not in store.read_bytes()
    for address, password in (("ana", KEY), ("ana@exemplo.com", "minhasenha123")):
        with pytest.raises(gmail.GmailError):
            gmail.clean_account(address, password)


def test_the_answer_goes_to_the_same_conversation(monkeypatch):
    sent = []

    class Post:
        def __init__(self, *_, **__): pass
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def login(self, *account): sent.append(account)
        def send_message(self, m): sent.append(m)
    monkeypatch.setattr(smtplib, "SMTP_SSL", Post)
    gmail.answer(("ana@exemplo.com", "x"), gmail.read(RAW.encode()), "Às 10 está ótimo")
    m = sent[1]
    assert (m["To"], m["Subject"], m["In-Reply-To"]) == ("equipe@exemplo.com", "Re: Reunião", "<a/1@exemplo.com>")
    assert m.get_content().strip() == "Às 10 está ótimo"


class Box:
    def __init__(self, *_, **__):
        self.found, self.closed, self.asked = [b"7"], False, []

    def login(self, _, password):
        if password != "abcdefghijklmnop":
            raise imaplib.IMAP4.error("no")

    def select(self, _, readonly):
        assert readonly
        return "OK", []

    def response(self, _): return "UIDVALIDITY", [b"1"]
    def noop(self): self.found = [b"7 8"]
    def shutdown(self): self.closed = True

    def uid(self, what, *args):
        self.asked.append((what, *args))
        return ("OK", self.found) if what == "SEARCH" else ("OK", [(b"8", RAW.encode()), b")"])


def test_only_new_messages_are_told(monkeypatch, store):
    app = QApplication.instance() or QApplication([])
    box, got, said = Box(), [], []
    monkeypatch.setattr(imaplib, "IMAP4_SSL", lambda *_, **__: box)
    monkeypatch.setattr(gmail, "EVERY", 0.02)
    g = gmail.Gmail()
    g.arrived.connect(got.append, Qt.DirectConnection)
    g.connected.connect(lambda ok, text: said.append(ok), Qt.DirectConnection)
    g.start()
    g.connect_with("ana@exemplo.com", "z" * 16)
    for _ in range(100):
        if said:
            break
        g.msleep(10)
    assert said == [False] and not store.exists()
    g.connect_with("ana@exemplo.com", KEY)
    g.msleep(300)
    g.stop()
    assert g.wait(3000)
    app.processEvents()
    assert said == [False, True] and store.exists() and box.closed
    assert [m.subject for m in got] == ["Reunião"]
    assert all("PEEK" in a[2] for a in box.asked if a[0] == "FETCH")
