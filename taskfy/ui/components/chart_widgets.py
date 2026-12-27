from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from taskfy.ui import motion
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import plain_tip

Row = tuple[str, float, str]


class _BarChart(QWidget):
    """Bars in one colour: length is the only thing they encode. Hovering shows the exact value."""

    def __init__(self, description: str, parent=None):
        super().__init__(parent)
        self.rows: list[Row] = []
        self._areas: list[QRectF] = []
        self._hovered = -1
        self._grown = 1.0
        self.setAccessibleName(description)
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_rows(self, rows: list[Row]) -> None:
        """Rows are (label, value, text shown for the value)."""
        if rows != self.rows and motion.on():
            motion.tween(self, 420, self._grow)
        self.rows = rows
        self.setAccessibleDescription("; ".join(f"{name}: {text}" for name, _value, text in rows))
        self.setFixedHeight(self._height())
        self.update()

    def _grow(self, value: float) -> None:
        self._grown = value
        self.update()

    def _height(self) -> int:
        raise NotImplementedError

    def _draw(self, painter: QPainter) -> None:
        raise NotImplementedError

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._areas = []
        if any(value for _name, value, _text in self.rows):
            self._draw(painter)
        else:
            painter.setPen(QColor(theme.color("muted")))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Ainda sem dados")

    def _bar_color(self, index: int) -> QColor:
        color = QColor(theme.color("primary"))
        return color.lighter(115) if index == self._hovered else color

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        position = event.position()
        self._hover(next((i for i, area in enumerate(self._areas) if area.contains(position)), -1))
        if self._hovered >= 0:
            name, _value, text = self.rows[self._hovered]
            QToolTip.showText(event.globalPosition().toPoint(), plain_tip(f"{name}: {text}"), self)
        else:
            QToolTip.hideText()

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.Leave:
            self._hover(-1)
        return super().event(event)

    def _hover(self, index: int) -> None:
        if index != self._hovered:
            self._hovered = index
            self.update()


class BarList(_BarChart):
    """Horizontal bars, for comparing named things."""

    ROW = 26

    def _height(self) -> int:
        return max(3, len(self.rows)) * self.ROW

    def _draw(self, painter: QPainter) -> None:
        metrics = self.fontMetrics()
        names = min(int(self.width() * 0.38), max(metrics.horizontalAdvance(row[0]) for row in self.rows) + 12)
        values = max(metrics.horizontalAdvance(row[2]) for row in self.rows) + 10
        space = max(20, self.width() - names - values)
        largest = max(value for _name, value, _text in self.rows)
        for index, (name, value, text) in enumerate(self.rows):
            top = index * self.ROW
            self._areas.append(QRectF(0, top, self.width(), self.ROW))
            painter.setPen(QColor(theme.color("text")))
            elided = metrics.elidedText(name, Qt.TextElideMode.ElideRight, names - 10)
            painter.drawText(QRectF(0, top, names, self.ROW), Qt.AlignmentFlag.AlignVCenter, elided)
            width = space * value / largest * self._grown
            if value:
                bar = QRectF(names, top + 6, max(3.0, width), self.ROW - 12)
                painter.fillPath(_rounded_end(bar, right=True), self._bar_color(index))
            painter.setPen(QColor(theme.color("muted")))
            painter.drawText(
                QRectF(names + width + 7, top, values, self.ROW), Qt.AlignmentFlag.AlignVCenter, text
            )


class DayBars(_BarChart):
    """Vertical bars, one per day. The largest day carries its value."""

    LABEL = 20

    def _height(self) -> int:
        return 150

    def _draw(self, painter: QPainter) -> None:
        slot = self.width() / len(self.rows)
        floor = self.height() - self.LABEL
        largest = max(value for _name, value, _text in self.rows)
        peak = next(index for index, row in enumerate(self.rows) if row[1] == largest)
        painter.setPen(QColor(theme.color("line")))
        painter.drawLine(QPointF(0, floor + 0.5), QPointF(self.width(), floor + 0.5))
        widest = max(self.fontMetrics().horizontalAdvance(row[0]) for row in self.rows) + 12
        every = max(1, -(-widest // max(1, int(slot))))
        for index, (name, value, text) in enumerate(self.rows):
            left = index * slot
            self._areas.append(QRectF(left, 0, slot, self.height()))
            width = min(26.0, slot - 4)
            height = (floor - 22) * value / largest * self._grown
            if value:
                bar = QRectF(left + (slot - width) / 2, floor - max(3.0, height), width, max(3.0, height))
                painter.fillPath(_rounded_end(bar, right=False), self._bar_color(index))
            if index == peak:
                painter.setPen(QColor(theme.color("text")))
                box = QRectF(left + slot / 2 - 40, floor - height - 20, 80, 18)
                box.moveLeft(min(max(0.0, box.left()), self.width() - 80))
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)
            # Counting from the end keeps the label of the last day, which is today.
            if (len(self.rows) - 1 - index) % every == 0:
                painter.setPen(QColor(theme.color("muted")))
                box = QRectF(left + (slot - widest) / 2, floor + 3, widest, self.LABEL - 3)
                box.moveLeft(min(max(0.0, box.left()), self.width() - widest))
                painter.drawText(box, Qt.AlignmentFlag.AlignCenter, name)


class LineChart(_BarChart):
    """One line over time. It does not start at zero, so that small gains can be seen."""

    LABEL = 20

    def _height(self) -> int:
        return 190

    def _draw(self, painter: QPainter) -> None:
        values = [value for _name, value, _text in self.rows]
        low, high = min(values), max(values)
        top, floor, side = 24.0, self.height() - self.LABEL - 10.0, 26.0
        step = (self.width() - 2 * side) / max(1, len(values) - 1)
        points = [
            QPointF(
                side + index * step if len(values) > 1 else self.width() / 2,
                floor - (floor - top) * ((value - low) / (high - low) if high > low else 0.5),
            )
            for index, value in enumerate(values)
        ]
        painter.setPen(QColor(theme.color("line")))
        painter.drawLine(QPointF(0, floor + 9.5), QPointF(self.width(), floor + 9.5))
        painter.setPen(QPen(QColor(theme.color("primary")), 2))
        painter.drawPolyline(points)
        shown = {0, len(points) - 1, values.index(high)}
        every = max(1, -(-70 // max(1, int(step))))
        for index, (point, (name, _value, text)) in enumerate(zip(points, self.rows, strict=True)):
            self._areas.append(QRectF(point.x() - max(4.0, step / 2), 0, max(8.0, step), self.height()))
            size = 5 if index == self._hovered else 3.5
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._bar_color(index))
            painter.drawEllipse(point, size, size)
            if index in shown:
                self._text(painter, point.x(), point.y() - 23, text, "text")
            if (len(points) - 1 - index) % every == 0:
                self._text(painter, point.x(), floor + 12, name, "muted")

    def _text(self, painter: QPainter, center: float, top: float, text: str, color: str) -> None:
        width = self.fontMetrics().horizontalAdvance(text) + 6
        left = min(max(0.0, center - width / 2), self.width() - width)
        area = QRectF(left, top, width, 18)
        painter.fillRect(area, QColor(theme.color("surface")))  # The line may pass behind it.
        painter.setPen(QColor(theme.color(color)))
        painter.drawText(area, Qt.AlignmentFlag.AlignCenter, text)


def _rounded_end(bar: QRectF, *, right: bool, radius: float = 4) -> QPainterPath:
    """A bar that is square where it starts and rounded where its value ends."""
    path = QPainterPath()
    path.addRoundedRect(bar, radius, radius)
    start = QRectF(bar)
    if right:
        start.setWidth(bar.width() / 2)
    else:
        start.setTop(bar.center().y())
    square = QPainterPath()
    square.addRect(start)
    return path.united(square)
