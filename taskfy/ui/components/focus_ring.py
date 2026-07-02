from __future__ import annotations

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from taskfy.core.time_utils import format_countdown


class FocusRing(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._progress = 0.0
        self.elapsed_seconds = 0
        self.estimated_minutes = 25
        self.state = "idle"
        self.animation = QPropertyAnimation(self, b"progress", self)
        self.animation.setDuration(280)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setMinimumSize(320, 320)

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(360, 360)

    def get_progress(self) -> float:
        return self._progress

    def set_progress(self, value: float) -> None:
        self._progress = max(0.0, min(1.0, float(value)))
        self.update()

    progress = Property(float, get_progress, set_progress)

    def set_values(self, elapsed_seconds: int, estimated_minutes: int | None, state: str) -> None:
        self.elapsed_seconds = max(0, int(elapsed_seconds))
        self.estimated_minutes = int(estimated_minutes or 25)
        self.state = state
        target_seconds = max(1, self.estimated_minutes * 60)
        target_progress = min(1.0, self.elapsed_seconds / target_seconds)
        self.animation.stop()
        self.animation.setStartValue(self.progress)
        self.animation.setEndValue(target_progress)
        self.animation.start()
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        side = min(self.width(), self.height()) - 34
        rect = QRectF(
            (self.width() - side) / 2,
            (self.height() - side) / 2,
            side,
            side,
        )
        target_seconds = max(1, self.estimated_minutes * 60)
        over_time = self.elapsed_seconds > target_seconds
        arc_color = QColor("#FF5C7A" if over_time else "#55D48B")

        painter.setPen(QPen(QColor("#050407"), 10))
        painter.setBrush(QColor("#FFF2D8"))
        painter.drawEllipse(rect)

        track_rect = rect.adjusted(19, 19, -19, -19)
        painter.setPen(QPen(QColor("#050407"), 18, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(track_rect, 90 * 16, -360 * 16)
        painter.setPen(QPen(arc_color, 18, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        painter.drawArc(track_rect, 90 * 16, int(-360 * 16 * self.progress))

        painter.setPen(QColor("#050407"))
        time_font = QFont(self.font())
        time_font.setPointSize(40)
        time_font.setBold(True)
        painter.setFont(time_font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, format_countdown(self.elapsed_seconds, self.estimated_minutes))

        state_font = QFont(self.font())
        state_font.setPointSize(12)
        state_font.setBold(True)
        painter.setFont(state_font)
        label = {
            "running": "EM FOCO",
            "paused": "PAUSADO",
            "stopped": "PARADO",
            "completed": "CONCLUIDO",
            "idle": "PRONTO",
        }.get(self.state, self.state.upper())
        painter.drawText(rect.adjusted(0, side * 0.28, 0, 0), Qt.AlignmentFlag.AlignCenter, label)
