"""Pictures of who wrote, from an invented notification store. Nothing is downloaded."""
import sqlite3

import pytest

pytest.importorskip("PySide6")
from faceid import fotos


@pytest.mark.parametrize("address, ok", [
    ("https://pps.whatsapp.net/v/a.jpg?x=1", True), ("https://static.whatsapp.net/x.webp", False), ("http://pps.whatsapp.net/a", False),
    ("https://whatsapp.net.exemplo.com/a", False), ("https://evilwhatsapp.net/a", False), ("file:///c:/x.png", False), ("", False)])
def test_only_whatsapps_servers(address, ok):
    assert fotos.allowed(address) is ok


def test_the_right_person(tmp_path):
    store = tmp_path / "base com espaço.db"
    base = sqlite3.connect(store)
    base.execute("create table NotificationHandler (RecordId, PrimaryId)")
    base.execute("create table Notification (HandlerId, Type, Payload, ArrivalTime)")
    base.executemany("insert into NotificationHandler values (?, ?)", [(1, "x.WhatsAppDesktop!App"), (2, "Outro!App")])
    toast = ('<toast><visual><binding template="ToastGeneric"><text>{}</text><text>oi</text>'
             '<image placement="appLogoOverride" src="https://{}/a.jpg"/></binding></visual></toast>')
    base.executemany("insert into Notification values (?, 'toast', ?, ?)", [
        (1, toast.format("Ana", "pps.whatsapp.net").encode(), 1), (1, toast.format("Beto", "static.whatsapp.net"), 2),
        (1, "<quebrado", 3), (2, toast.format("Caio", "pps.whatsapp.net"), 4)])
    base.commit()
    base.close()
    assert fotos.address_of("Ana", store) == "https://pps.whatsapp.net/a.jpg"
    assert fotos.address_of("Beto", store) == ""
    assert fotos.address_of("Caio", store) is None  # another program's
