"""The colour of the island."""
from __future__ import annotations

from PySide6.QtGui import QColor

from face_hello import config

STORE = config.DATA_DIR / "tema.txt"
THEMES = {"Preto": "#000000", "Grafite": "#1f2023", "Azul-noite": "#0b1a33", "Floresta": "#0c2a20", "Vinho": "#2e0d1b", "Roxo": "#1f1136"}


def readable(color: QColor) -> QColor:
    """The same hue, dark enough for white text."""
    h, s, light, _ = color.getHslF()
    if light <= 0.2:
        return QColor(color.name())
    return QColor.fromHslF(max(0.0, h), s, min(light, 0.2))


def load() -> QColor:
    try:
        color = QColor(STORE.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        color = QColor()
    return readable(color) if color.isValid() else QColor("#000000")


def save(color: QColor) -> QColor:
    color = readable(color)
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(color.name(), encoding="ascii")
    return color
