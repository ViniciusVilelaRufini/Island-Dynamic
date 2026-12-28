"""The picture of who sent a WhatsApp message. Windows keeps the notification with the picture's address, on WhatsApp's own
server. Only WhatsApp's notifications are read, and the pictures stay in memory."""
from __future__ import annotations

import logging
import os
import sqlite3
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QImage

STORE = Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Notifications\wpndatabase.db"))
_ASK = ("select n.Payload from Notification n join NotificationHandler h on h.RecordId = n.HandlerId "
        "where h.PrimaryId like '%WhatsApp%' and n.Type = 'toast' order by n.ArrivalTime desc limit 40")


def allowed(address: str) -> bool:
    """A person's picture on WhatsApp's servers; "static" only has the drawing for who has none."""
    parts = urlsplit(address)
    host = (parts.hostname or "").lower()
    return parts.scheme == "https" and host.endswith((".whatsapp.net", ".whatsapp.com")) and not host.startswith("static.")


def address_of(who: str, store: Path = STORE) -> str | None:
    """None when the notification is not there (yet); empty when it has no picture."""
    base = sqlite3.connect(f"{store.as_uri()}?mode=ro", uri=True, timeout=1)
    try:
        for (payload,) in base.execute(_ASK):
            try:
                toast = ET.fromstring(payload if isinstance(payload, str) else payload.decode("utf-8"))
            except (ET.ParseError, UnicodeDecodeError):
                continue
            if (toast.findtext(".//binding/text") or "").strip() == who.strip():
                found = [i.get("src", "") for i in toast.iter("image") if i.get("placement") == "appLogoOverride"]
                return next(filter(allowed, found), "")
    finally:
        base.close()
    return None


class _NoOtherPlace(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


class Photo(QThread):
    found = Signal(str, QImage)

    def __init__(self, who: str):
        super().__init__()
        self.who = who

    def run(self) -> None:
        try:
            address = None
            for _ in range(4):  # Windows writes it down a moment later
                if (address := address_of(self.who)) is not None:
                    break
                self.msleep(500)
            if not address:
                return
            with urllib.request.build_opener(_NoOtherPlace).open(address, timeout=8) as answer:
                image = QImage.fromData(answer.read(2 << 20))
            if not image.isNull():
                side = min(image.width(), image.height())
                image = image.copy((image.width() - side) // 2, (image.height() - side) // 2, side, side)
                self.found.emit(self.who, image.scaled(96, 96, Qt.IgnoreAspectRatio, Qt.SmoothTransformation))
        except (OSError, sqlite3.Error, ValueError) as e:
            logging.info("photo: %s", type(e).__name__)  # never whose
