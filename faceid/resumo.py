"""The day in a few lines: appointments, and the messages that arrived."""
from __future__ import annotations

import ctypes
import logging
from datetime import date, datetime

from face_hello import config

from . import gmail

TOLD, OFF = config.DATA_DIR / "resumo.dia", config.DATA_DIR / "sem_resumo"


def idle_seconds() -> float:
    class Info(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint), ("time", ctypes.c_uint)]
    info = Info(ctypes.sizeof(Info))
    if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000


def is_time(now: datetime, idle: float) -> bool:
    """Once each morning, when the person is at the PC."""
    if not 5 <= now.hour < 12 or idle > 60 or OFF.exists():
        return False
    try:
        return TOLD.read_text() != now.date().isoformat()
    except OSError:
        return True


def told(day: date) -> None:
    try:
        TOLD.write_text(day.isoformat())
    except OSError:
        logging.warning("the day of the summary could not be kept")


def gather(events, messages, read_mail=True) -> tuple[str, str]:
    """(what Claude receives, the same without Claude). The first is empty when there is nothing to sum up."""
    today = datetime.now().astimezone().date()
    rows = [f"{e.start.astimezone():%H:%M} {e.title}" for e in events if e.start.astimezone().date() == today]
    mails = []
    if read_mail and (account := gmail.load_account()):
        try:
            mails = gmail.recent(account)
        except Exception as e:
            logging.warning("summary without mail: %s", type(e).__name__)
    plain = ["Hoje: " + "; ".join(rows) if rows else "Nada mais na agenda de hoje."]
    if messages:
        plain.append("Mensagens de: " + ", ".join(dict.fromkeys(who for who, _ in messages)))
    if mails:
        plain.append("E-mails de: " + ", ".join(dict.fromkeys(m.who for m in mails)))
    if not messages and not mails:
        return "", "\n".join([*plain, "Nenhuma mensagem nova."])
    full = ["AGENDA DE HOJE", *(rows or ["(nada)"]), "", "MENSAGENS DO WHATSAPP", *(f"{who}: {text[:300]}" for who, text in messages),
            "", "E-MAILS NÃO LIDOS", *(f"{m.who}: {m.subject}. {m.text[:300]}" for m in mails)]
    return "\n".join(full), "\n".join(plain)
