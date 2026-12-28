"""New Gmail messages, and answers to them, with a Google app password.

The app password opens the whole mailbox: it is kept encrypted for this Windows user, sent only to Google and never logged.
Messages stay unread and are kept only in memory.
"""
from __future__ import annotations

import email
import email.policy
import html
import imaplib
import json
import logging
import re
import smtplib
import ssl
import threading
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from pathlib import Path
from urllib.parse import quote

from PySide6.QtCore import QThread, Signal

STORE = Path.home() / "DeskDive" / "voz" / "gmail.bin"
PASSWORDS = "https://myaccount.google.com/apppasswords"
EVERY, TIMEOUT = 45, 20  # seconds
MOST = 128 << 10  # of each message; attachments are not needed
_NOBODY = re.compile(r"(no|not|nao|não|do-?not|donot)[-_.]?(reply|responda|responder)|mailer-daemon|postmaster|notifications?@", re.I)


class GmailError(Exception):
    """Its text can be shown to the person."""


@dataclass(frozen=True)
class Mail:
    who: str
    address: str  # where an answer goes
    subject: str
    text: str
    number: str = ""  # Message-ID
    thread: str = ""
    automatic: bool = False  # nobody reads the answers

    @property
    def page(self) -> str:
        return "https://mail.google.com/mail/#search/" + quote("rfc822msgid:" + self.number.strip("<>"), safe="")


def save_account(address: str, password: str) -> None:
    import win32crypt
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_bytes(win32crypt.CryptProtectData(json.dumps([address, password]).encode(), "gmail", None, None, None, 0))


def load_account() -> tuple[str, str] | None:
    import pywintypes
    import win32crypt
    try:
        address, password = json.loads(win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 0)[1])
        return address, password
    except (OSError, pywintypes.error, ValueError, TypeError):
        return None


def forget_account() -> None:
    STORE.unlink(missing_ok=True)


def clean_account(address: str, password: str) -> tuple[str, str]:
    address, password = address.strip(), re.sub(r"\s", "", password)
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", address):
        raise GmailError("Esse endereço de e-mail não parece certo")
    if not re.fullmatch(r"[a-zA-Z]{16}", password):  # so the normal password is never even tried
        raise GmailError("A senha de app tem 16 letras. Não use a senha normal do Gmail")
    return address, password.lower()


def enter(address: str, password: str) -> imaplib.IMAP4:
    """An open connection to the inbox, which it cannot change."""
    try:
        box = imaplib.IMAP4_SSL("imap.gmail.com", ssl_context=ssl.create_default_context(), timeout=TIMEOUT)
    except OSError:
        raise GmailError("Não consegui falar com o Gmail. Veja a internet") from None
    try:
        box.login(address, password)
    except imaplib.IMAP4.abort:
        raise GmailError("Não consegui falar com o Gmail. Veja a internet") from None
    except imaplib.IMAP4.error:
        box.shutdown()
        raise Refused("O Gmail não aceitou. Crie outra senha de app e tente de novo") from None
    if box.select("INBOX", readonly=True)[0] != "OK":
        raise GmailError("Não consegui abrir a caixa de entrada")
    return box


class Refused(GmailError):
    pass


def _plain(message) -> str:
    part = message.get_body(("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        text = re.sub(r"(?is)<(style|script|head)\b.*?(</\1>|$)", " ", text)
        text = html.unescape(re.sub(r"<[^>]*>", " ", re.sub(r"(?i)<(br|/p|/div)[^>]*>", "\n", text)))
    text = re.split(r"(?m)^\s*(?:Em .{5,200}escreveu:|On .{5,200}wrote:|-{3,} ?(?:Mensagem original|Original Message))", text)[0]
    rows = [" ".join(row.split()) for row in text.splitlines() if not row.lstrip().startswith(">")]
    return re.sub(r"\n{2,}", "\n", "\n".join(rows)).strip()[:4000]


def read(raw: bytes) -> Mail:
    m = email.message_from_bytes(raw, policy=email.policy.default)

    def field(name: str) -> str:
        try:
            return " ".join(str(m[name] or "").split())
        except Exception:  # some senders write headers that cannot be read
            return ""
    name, sender = parseaddr(field("From"))
    answer = parseaddr(field("Reply-To"))[1] or sender
    number = field("Message-ID")
    automatic = bool(_NOBODY.search(answer) or _NOBODY.search(sender)) or "@" not in answer \
        or field("Auto-Submitted").lower() not in ("", "no")
    return Mail(name or sender or "E-mail", answer, field("Subject") or "(sem assunto)", _plain(m), number,
                f"{field('References')} {number}".strip(), automatic)


def newer(box: imaplib.IMAP4, last: int) -> list[int]:
    """Numbers of the messages after the last one, only from the main tab."""
    box.noop()
    ok, found = box.uid("SEARCH", "UID", f"{last + 1}:*", "X-GM-RAW", '"category:primary"')
    if ok != "OK":
        raise imaplib.IMAP4.error("search")
    return sorted(n for n in map(int, (found[0] or b"").split()) if n > last)  # "n:*" always includes the latest


def fetch(box: imaplib.IMAP4, number: int) -> Mail | None:
    ok, parts = box.uid("FETCH", str(number), f"(BODY.PEEK[]<0.{MOST}>)")  # PEEK: it stays unread
    raw = next((p[1] for p in parts or [] if isinstance(p, tuple)), None)
    return read(raw) if ok == "OK" and raw else None


def answer(account: tuple[str, str], mail: Mail, text: str) -> None:
    m = EmailMessage()
    m["From"], m["To"] = account[0], mail.address
    m["Subject"] = mail.subject if re.match(r"re:", mail.subject, re.I) else "Re: " + mail.subject
    m["Date"], m["Message-ID"] = formatdate(localtime=True), make_msgid(domain="gmail.com")
    if mail.number:
        m["In-Reply-To"], m["References"] = mail.number, mail.thread
    m.set_content(text)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(), timeout=TIMEOUT) as post:
            post.login(*account)
            post.send_message(m)
    except smtplib.SMTPAuthenticationError:
        raise GmailError("O Gmail não aceitou a senha de app. Conecte de novo") from None
    except (OSError, smtplib.SMTPException):
        raise GmailError("Não tenho certeza se foi enviado. Veja os Enviados do Gmail antes de repetir") from None


class Answer(QThread):
    done = Signal(bool, str)

    def __init__(self, mail: Mail, text: str):
        super().__init__()
        self.mail, self.text = mail, text

    def run(self) -> None:
        try:
            account = load_account()
            if not account:
                raise GmailError("Conecte o Gmail de novo")
            answer(account, self.mail, self.text)
        except GmailError as e:
            self.done.emit(False, str(e))
        except Exception as e:
            logging.warning("mail not sent: %s", type(e).__name__)
            self.done.emit(False, "Não consegui enviar o e-mail")
        else:
            self.done.emit(True, "")


class Gmail(QThread):
    arrived = Signal(object)
    connected = Signal(bool, str)  # the answer to connect_with, or a password that stopped working

    def __init__(self):
        super().__init__()
        self._stop, self._wake = threading.Event(), threading.Event()
        self._new: tuple[str, str] | None = None
        self._inbox, self._last = None, 0

    def known(self) -> bool:
        return STORE.exists()

    def connect_with(self, address: str, password: str) -> None:
        """Tried first; only kept if Google accepts it."""
        self._new = clean_account(address, password)
        self._wake.set()

    def disconnect_account(self) -> None:
        forget_account()
        self._wake.set()

    def run(self) -> None:
        wait = EVERY
        while not self._stop.is_set():
            self._wake.clear()
            new, self._new = self._new, None
            account = new or load_account()
            if not account:
                self._wake.wait()
                continue
            try:
                box = enter(*account)
                if new:
                    save_account(*new)
                    self.connected.emit(True, "Gmail conectado")
                wait = EVERY
                self._watch(box, account[0])
            except Refused as e:
                self.connected.emit(False, str(e))
                if not new or not load_account():
                    self._wake.wait()  # trying again and again could lock the account
                continue
            except GmailError as e:
                if new:
                    self.connected.emit(False, str(e))
            except (OSError, imaplib.IMAP4.error, ValueError) as e:
                logging.info("mail: connection lost: %s", type(e).__name__)
            except Exception:
                logging.exception("mail")
            if not self._stop.is_set() and not self._new:
                self._wake.wait(wait)
                wait = min(wait * 2, 900)

    def _watch(self, box: imaplib.IMAP4, account: str) -> None:
        """Until another account is chosen or the connection is lost. Only tells of what arrives from now on."""
        try:
            inbox = account, (box.response("UIDVALIDITY")[1] or [None])[0]
            if self._inbox != inbox:
                self._inbox, self._last = inbox, int((box.uid("SEARCH", "UID", "*")[1] or [b""])[0] or 0)
            last = self._last  # after the PC slept, what came meanwhile is still told
            while not self._wake.wait(EVERY):
                numbers = newer(box, last)
                for n in numbers[-3:]:
                    last = n
                    if mail := fetch(box, n):
                        self.arrived.emit(mail)
                last = self._last = max([last, *numbers])
        finally:
            try:
                box.shutdown()
            except OSError:
                pass

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()


def recent(account: tuple[str, str], most: int = 10) -> list[Mail]:
    """Unread messages of the last day written by somebody. They stay unread."""
    box = enter(*account)
    try:
        ok, found = box.uid("SEARCH", "X-GM-RAW", '"category:primary is:unread newer_than:1d"')
        mails = [fetch(box, int(n)) for n in (found[0] or b"").split()[-most:]] if ok == "OK" else []
        return [m for m in mails if m and not m.automatic]
    finally:
        box.shutdown()
