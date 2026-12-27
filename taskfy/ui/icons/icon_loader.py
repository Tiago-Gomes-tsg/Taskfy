from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QPoint, QRect, QRectF, QSize, Qt
from PySide6.QtGui import QIcon, QIconEngine, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from taskfy.app.config import project_root
from taskfy.ui.themes import theme

NAME = re.compile(r"[A-Za-z0-9_-]+")  # It may come from the data, so it cannot be a path.
SVG_DIR = project_root() / "taskfy" / "resources" / "svg"


def svg_path(name: str) -> Path:
    path = SVG_DIR / f"{name}.svg"
    return path if NAME.fullmatch(name) and path.exists() else SVG_DIR / "tasks.svg"


@lru_cache(maxsize=512)
def _render(name: str, color: str, width: int, height: int) -> QPixmap:
    source = svg_path(name).read_text(encoding="utf-8").replace("currentColor", color)
    pixmap = QPixmap(width, height)
    pixmap.fill(Qt.GlobalColor.transparent)
    side = min(width, height)
    painter = QPainter(pixmap)
    QSvgRenderer(QByteArray(source.encode())).render(
        painter, QRectF((width - side) / 2, (height - side) / 2, side, side)
    )
    painter.end()
    return pixmap


def app_pixmap(size: int) -> QPixmap:
    """The icon of Taskfy. The small sizes have a drawing of their own, without the outlines."""
    return _render("app_icon" if size > 24 else "app_icon_small", "", size, size)


def app_icon() -> QIcon:
    found = QIcon()
    for size in (16, 20, 24, 32, 40, 48, 64, 128, 256):
        found.addPixmap(app_pixmap(size))
    return found


class _ThemedIconEngine(QIconEngine):
    """Draws the icon in the colour of the current theme, so a theme change needs no new icons."""

    def __init__(self, name: str, role: str):
        super().__init__()
        self.name = name
        self.role = role

    def _color(self, mode: QIcon.Mode, state: QIcon.State) -> str:
        if mode == QIcon.Mode.Disabled:
            return theme.color("disabled")
        # A checked button is filled with the primary colour.
        return theme.color("on_primary" if state == QIcon.State.On else self.role)

    def paint(self, painter: QPainter, rect: QRect, mode: QIcon.Mode, state: QIcon.State) -> None:
        ratio = painter.device().devicePixelRatioF()
        size = rect.size() * ratio
        pixmap = QPixmap(_render(self.name, self._color(mode, state), size.width(), size.height()))
        pixmap.setDevicePixelRatio(ratio)
        painter.drawPixmap(rect.topLeft(), pixmap)

    def pixmap(self, size: QSize, mode: QIcon.Mode, state: QIcon.State) -> QPixmap:
        pixmap = QPixmap(size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        self.paint(painter, QRect(QPoint(0, 0), size), mode, state)
        painter.end()
        return pixmap

    def clone(self) -> QIconEngine:
        return _ThemedIconEngine(self.name, self.role)


def icon(name: str, role: str = "text") -> QIcon:
    """Icon tinted with a theme colour: 'text', 'muted', 'danger', or 'on_primary' for filled buttons."""
    return QIcon(_ThemedIconEngine(name, role))
