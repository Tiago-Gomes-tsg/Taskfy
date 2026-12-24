"""The background of the window. In the hologram theme it is a cave of characters, drawn once for each size."""

from __future__ import annotations

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QWidget

from taskfy.ui.themes import theme

LINE = 14
STRENGTH = 0.13  # Faint, because text can be over it.

_kept: dict[str, object] = {"for": None, "picture": None}


def cave(columns: int, rows: int):
    """Rocks that hang from the ceiling and a floor that goes away, as lights from 0 to 1."""
    import numpy as np

    x = np.arange(columns)
    # Few waves of different sizes, so that the ceiling looks natural and is always the same one.
    rock = 0.5 + 0.5 * np.sin(x * 0.071 + 1.3) * np.sin(x * 0.023 + 0.4)
    points = np.abs(np.sin(x * 0.29 + 2 * np.sin(x * 0.05))) ** 5
    middle = np.abs(x - columns / 2) / (columns / 2)
    deep = rows * (0.05 + (0.12 + 0.20 * middle) * rock + 0.16 * points * (0.3 + 0.7 * middle))
    y = np.arange(rows)[:, None]
    light = np.where(y < deep, 0.25 + 0.5 * y / np.maximum(deep, 1), 0.0)
    light = np.where((y < deep) & (y >= deep - 1), 0.95, light)
    horizon = rows * 0.74
    away = (y - horizon) / (rows - horizon)
    floor = away > 0.02
    near = np.where(floor, away, 1.0)
    along = np.abs(((x - columns / 2) / columns / near * 5 + 0.5) % 1 - 0.5) < 0.05 / near
    across = np.abs(((0.9 / near) + 0.5) % 1 - 0.5) < 0.09 / near
    # The titles of the pages are at the top.
    light = light * np.clip(0.35 + 0.65 * (y - 3) / 6, 0.35, 1)
    return np.where(floor & (along | across), 0.25 + 0.5 * near, light).astype(np.float32)


def backdrop(widget: QWidget) -> QImage | None:
    """The cave for the window of a widget, or nothing in the other themes."""
    if not theme.is_hologram():
        return None
    size, ratio = widget.size(), widget.devicePixelRatioF()
    wanted = (size.width(), size.height(), ratio, theme.color("primary"))
    if _kept["for"] != wanted:
        from taskfy.ui.holo import ascii

        cell = ascii.cell_of(round(LINE * ratio))
        columns, rows = int(size.width() * ratio) // cell[0] + 1, int(size.height() * ratio) // cell[1] + 1
        light = cave(columns, rows)
        # Already mixed with the background: painting it is then a plain copy.
        drawn = ascii.compose(light, ascii.rgb(theme.color("primary")), cell, haze=0.04)
        picture = QImage(drawn.size(), QImage.Format.Format_RGB32)
        picture.fill(QColor(theme.color("bg")))
        painter = QPainter(picture)
        painter.setOpacity(STRENGTH)
        painter.drawImage(0, 0, drawn)
        painter.end()
        picture.setDevicePixelRatio(ratio)
        _kept.update({"for": wanted, "picture": picture})
    return _kept["picture"]


def paint_backdrop(painter: QPainter, shell: QWidget, area: QRect, offset=None) -> None:
    """Paint the part of the background that is in `area` of the shell. `offset` is where that part goes."""
    place = area.topLeft() if offset is None else offset
    if picture := backdrop(shell):
        ratio = picture.devicePixelRatio()
        source = QRect(
            round(area.x() * ratio), round(area.y() * ratio), round(area.width() * ratio), round(area.height() * ratio)
        )
        painter.drawImage(QRect(place, area.size()), picture, source)
    else:
        painter.fillRect(QRect(place, area.size()), QColor(theme.color("bg")))


class Shell(QWidget):
    """Everything of the window is inside this."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Shell")

    def paintEvent(self, event) -> None:  # noqa: N802
        paint_backdrop(QPainter(self), self, event.rect())
