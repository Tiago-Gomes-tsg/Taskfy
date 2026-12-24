from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from taskfy.core.time_utils import format_countdown
from taskfy.ui.fonts import safe_widget_font
from taskfy.ui.themes import theme

STATES = {"running": "em foco", "paused": "pausado", "idle": "pronto"}


class FocusRing(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.elapsed_seconds = 0
        self.estimated_minutes = 25
        self.state = "idle"
        self.setMinimumSize(240, 240)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(340, 340)

    def set_values(self, elapsed_seconds: int, estimated_minutes: int, state: str) -> None:
        self.elapsed_seconds = max(0, int(elapsed_seconds))
        self.estimated_minutes = max(1, int(estimated_minutes))
        self.state = state
        self.setAccessibleName(f"{format_countdown(elapsed_seconds, estimated_minutes)}, {STATES.get(state, state)}")
        self.update()

    def _paint_characters(self, painter: QPainter, rect: QRectF, progress: float, color: str) -> None:
        """The ring of the hologram theme. It is drawn once a second at most."""
        import numpy as np

        from taskfy.ui.holo import ascii

        ratio = self.devicePixelRatioF()
        cell = ascii.cell_of(round(9 * ratio))
        side = (rect.width() + 28) * ratio
        columns, rows = int(side / cell[0]), int(side / cell[1])
        x, y = np.meshgrid(
            (np.arange(columns) + 0.5) * cell[0] / side * 2 - 1, (np.arange(rows) + 0.5) * cell[1] / side * 2 - 1
        )
        around, turn = np.hypot(x, y), (np.arctan2(x, -y) / (2 * np.pi)) % 1
        band = np.clip(1.4 - np.abs(around - 0.86) / 0.07, 0, 1)
        done = turn < min(1.0, progress)
        marks = (np.abs((turn * 60 + 0.5) % 1 - 0.5) < 0.16) * (np.abs(around - 0.71) < 0.02)
        light = np.maximum(band * np.where(done, 0.95, 0.24), marks * 0.45)
        ink = np.where(done[:, :, None] & (band > 0)[:, :, None], ascii.rgb(theme.color(color)), ascii.rgb(theme.color("primary")))
        picture = ascii.compose(light, ink, cell)
        picture.setDevicePixelRatio(ratio)
        size = picture.deviceIndependentSize()
        painter.drawImage(round(rect.center().x() - size.width() / 2), round(rect.center().y() - size.height() / 2), picture)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = min(self.width(), self.height(), 400) - 30
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        progress = self.elapsed_seconds / (self.estimated_minutes * 60)
        arc = "danger" if progress > 1 else "secondary" if self.state == "paused" else "accent"
        if theme.is_hologram():
            self._paint_characters(painter, rect, progress, arc)
        else:
            self._paint_ring(painter, rect, progress, arc)
        painter.setPen(QColor(theme.color("text")))
        text = format_countdown(self.elapsed_seconds, self.estimated_minutes)
        font = safe_widget_font(self, max(20, int(side / (7 if len(text) < 7 else 9))), bold=True)
        if theme.is_hologram():
            font.setFamily("Consolas")
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.setPen(QColor(theme.color("muted")))
        painter.setFont(safe_widget_font(self, 11, bold=True))
        painter.drawText(
            rect.adjusted(0, side * 0.32, 0, 0), Qt.AlignmentFlag.AlignCenter, STATES.get(self.state, self.state)
        )

    def _paint_ring(self, painter: QPainter, rect: QRectF, progress: float, color: str) -> None:
        painter.setPen(QPen(QColor(theme.color("border")), 24))
        painter.drawEllipse(rect)
        painter.setPen(QPen(QColor(theme.color("surface_3")), 18))
        painter.drawEllipse(rect)
        if self.elapsed_seconds:
            painter.setPen(QPen(QColor(theme.color(color)), 18, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawArc(rect, 90 * 16, int(-360 * 16 * min(1.0, progress)))
