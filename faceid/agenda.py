"""The next appointments from a private calendar address (iCal), as Google Calendar and Outlook provide.

The address works like a password: it is kept encrypted for this Windows user and is never logged.
"""
from __future__ import annotations

import html
import logging
import re
import threading
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from dateutil import tz
from dateutil.rrule import rrulestr
from PySide6.QtCore import QThread, Signal

STORE = Path.home() / "DeskDive" / "voz" / "agenda.bin"
LIMIT = 20 << 20


@dataclass(frozen=True)
class Event:
    title: str
    start: datetime  # with time zone
    place: str = ""
    link: str = ""  # where its video call is


# Only the known video call sites: anybody can write any address in an invitation.
_CALL = re.compile(r"https://(?:meet\.google\.com/[a-z]{3}-[a-z]{4}-[a-z]{3}\b|teams\.(?:microsoft|live)\.com/(?:l/meetup-join|meet)/[^\s<>\"'\\;,]+"
                   r"|(?:[\w-]+\.)*zoom\.us/(?:j|my|w)/[^\s<>\"'\\;,]+)", re.I)
_SITES = {"meet.google.com": "Google Meet", "teams.": "Microsoft Teams", "zoom.us": "Zoom"}
STARTED = timedelta(minutes=15)  # an appointment is still shown this long after its start


def call_in(*texts: str) -> str:
    for text in texts:
        if found := _CALL.search(html.unescape(text)):
            return found[0].rstrip(").>")
    return ""


def where(e: Event) -> str:
    """The place, or the name of the site when it is only an address."""
    site = next((name for part, name in _SITES.items() if part in e.link), "")
    return site if not e.place or "://" in e.place else e.place


def save_address(address: str) -> None:
    import win32crypt
    address = re.sub(r"^webcal://", "https://", address.strip(), flags=re.I)
    if not re.match(r"https://[^\s/]+/\S+$", address):
        raise ValueError("not a calendar address")
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_bytes(win32crypt.CryptProtectData(address.encode(), "agenda", None, None, None, 0))


def load_address() -> str | None:
    import pywintypes
    import win32crypt
    try:
        return win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 0)[1].decode()
    except (OSError, pywintypes.error, ValueError):
        return None


def _zone(name: str):
    return tz.gettz(name) or _windows_zone(name) or tz.tzlocal()


def _windows_zone(name: str):
    try:
        return tz.tzwin(name)
    except (OSError, AttributeError):
        return None


def _when(params: str, value: str):
    """A datetime without zone plus its zone; None for all-day values."""
    if len(value) == 8:
        return None
    moment = datetime.strptime(value.rstrip("Z"), "%Y%m%dT%H%M%S")
    zone = re.search(r'TZID="?([^;:"]+)', params)
    return moment, tz.UTC if value.endswith("Z") else _zone(zone[1]) if zone else tz.tzlocal()


def _text(value: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: " " if m[1] in "nN" else m[1], value).strip()


def upcoming(ics: str, now: datetime, ahead: timedelta = timedelta(hours=24)) -> list[Event]:
    """Appointments with a time that start between now and now + ahead, repeated ones included."""
    ics = re.sub(r"\r?\n[ \t]", "", ics)
    entries, moved = [], set()
    for body in re.findall(r"BEGIN:VEVENT\r?\n(.*?)END:VEVENT", ics, re.S):
        body = re.sub(r"BEGIN:VALARM.*?END:VALARM", "", body, flags=re.S)
        fields: dict[str, list] = {}
        for line in body.splitlines():
            m = re.match(r'([A-Z-]+)((?:;(?:"[^"]*"|[^:"])*)?):(.*)', line)
            if m:
                fields.setdefault(m[1], []).append((m[2], m[3].strip()))
        entries.append(fields)
        if "RECURRENCE-ID" in fields and "UID" in fields:
            old = _when(*fields["RECURRENCE-ID"][0])
            if old:
                moved.add((fields["UID"][0][1], old[0].replace(tzinfo=old[1]).timestamp()))
    found = []
    for f in entries:
        try:
            when = _when(*f["DTSTART"][0])
            if not when or f.get("STATUS", [("", "")])[0][1] == "CANCELLED":
                continue
            start, zone = when
            starts = [start]
            if "RRULE" in f and "RECURRENCE-ID" not in f:
                def until(m):  # to the event's own clock
                    if len(m[1]) == 8:
                        return f"UNTIL={m[1]}T235959"
                    moment = datetime.strptime(m[1].rstrip("Z"), "%Y%m%dT%H%M%S")
                    if m[1].endswith("Z"):
                        moment = moment.replace(tzinfo=tz.UTC).astimezone(zone).replace(tzinfo=None)
                    return f"UNTIL={moment:%Y%m%dT%H%M%S}"
                rule = rrulestr(re.sub(r"UNTIL=([0-9TZ]+)", until, f["RRULE"][0][1]), dtstart=start)
                here = now.astimezone(zone).replace(tzinfo=None)
                starts = rule.between(here - timedelta(hours=2), here + ahead + timedelta(hours=2), inc=True)
            skipped = {w[0].replace(tzinfo=w[1]).timestamp() for params, values in f.get("EXDATE", [])
                       for v in values.split(",") if (w := _when(params, v))}
            uid = f.get("UID", [("", "")])[0][1]
            for s in starts:
                s = s.replace(tzinfo=zone)
                if s.timestamp() in skipped or ("RECURRENCE-ID" not in f and (uid, s.timestamp()) in moved):
                    continue
                if now <= s <= now + ahead:
                    found.append(Event(_text(f.get("SUMMARY", [("", "Compromisso")])[0][1]) or "Compromisso",
                                       s, _text(f.get("LOCATION", [("", "")])[0][1]),
                                       call_in(*(_text(f[k][0][1]) for k in ("X-GOOGLE-CONFERENCE", "X-MICROSOFT-SKYPETEAMSMEETINGURL",
                                                                             "LOCATION", "URL", "DESCRIPTION") if k in f))))
        except (ValueError, KeyError):
            continue  # one unreadable entry must not hide the others
    return sorted(set(found), key=lambda e: (e.start, e.title))


def day_name(start: datetime, now: datetime) -> str:
    start, today = start.astimezone(), now.astimezone().date()
    return f"{start:%H:%M}" if start.date() == today else f"amanhã às {start:%H:%M}"


class Agenda(QThread):
    loaded = Signal(object)  # list of events, or None when the calendar could not be read

    def __init__(self):
        super().__init__()
        self._stop, self._wake = threading.Event(), threading.Event()

    def refresh(self) -> None:
        self._wake.set()

    def run(self) -> None:
        while not self._stop.is_set():
            self._wake.clear()
            address = load_address()
            if address:
                try:
                    with urllib.request.urlopen(address, timeout=20) as answer:
                        text = answer.read(LIMIT).decode("utf-8", "replace")
                    if "BEGIN:VCALENDAR" not in text[:2000]:
                        raise ValueError
                    self.loaded.emit(upcoming(text, datetime.now(tz.tzlocal()) - STARTED, timedelta(hours=24) + STARTED))
                except (OSError, ValueError) as e:
                    logging.warning("calendar not read: %s", type(e).__name__)  # never the address
                    self.loaded.emit(None)
            self._wake.wait(600)

    def stop(self) -> None:
        self._stop.set()
        self._wake.set()
