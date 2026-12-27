"""What only the page of the schedule draws: the week, the last days of a streak and the form of a commitment."""

from __future__ import annotations

from datetime import time

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from taskfy.core.planner import DAY, KINDS, clock, days_of
from taskfy.ui.components.form_dialog import WEEKDAYS, Field
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import plain_tip

YES_NO = (("Não", 0), ("Sim", 1))
STATES = {
    "done": "feito", "due": "falta hoje", "free": "não é dia", "saved": "falta perdoada", "missed": "não fez",
}  # fmt: skip


def readable(color: str) -> str:
    """Black or white, the one that can be read over the colour."""
    red, green, blue = QColor(color).red(), QColor(color).green(), QColor(color).blue()
    return "#181218" if red * 0.299 + green * 0.587 + blue * 0.114 > 140 else "#FFFFFF"


class WeekGrid(QWidget):
    """The whole week in one picture. Each piece is (weekday, start, end, title, colour, id), with id 0 for the routine."""

    block_clicked = Signal(int)
    time_clicked = Signal(int, int)

    LEFT = 46
    TOP = 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self.pieces: list[tuple] = []
        self.first = 6 * 60
        self.setMouseTracking(True)
        self.setAccessibleName("Semana de estudo")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(620)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(420, 620)

    def show_pieces(self, pieces: list[tuple]) -> None:
        self.pieces = pieces
        starts = [start for _day, start, _end, _title, _color, block in pieces if block]
        self.first = min([6 * 60, *(start // 60 * 60 for start in starts)])
        self.update()

    def _y(self, minute: float) -> float:
        room = self.height() - self.TOP - 6
        return self.TOP + (minute - self.first) * room / (DAY - self.first)

    def _box(self, piece: tuple) -> QRectF:
        day, start, end = piece[:3]
        wide = (self.width() - self.LEFT) / 7
        top, bottom = self._y(max(start, self.first)), self._y(max(end, self.first))
        return QRectF(self.LEFT + day * wide + 2, top, wide - 4, bottom - top)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        muted, line = QColor(theme.color("muted")), QColor(theme.color("line"))
        wide = (self.width() - self.LEFT) / 7
        font = painter.font()
        font.setPointSizeF(8.5)
        painter.setFont(font)
        for day, (short, _name) in enumerate(WEEKDAYS):
            painter.setPen(muted)
            painter.drawText(QRectF(self.LEFT + day * wide, 0, wide, self.TOP - 4), Qt.AlignmentFlag.AlignCenter, short)
        for minute in range(self.first, DAY, 120):
            y = self._y(minute)
            painter.setPen(muted)
            painter.drawText(QRectF(0, y - 8, self.LEFT - 8, 16), Qt.AlignmentFlag.AlignRight, clock(minute))
            painter.setPen(QPen(line, 1))
            painter.drawLine(QPointF(self.LEFT, y), QPointF(self.width(), y))
        for piece in sorted(self.pieces, key=lambda item: bool(item[5])):
            self._draw(painter, piece)

    def _draw(self, painter: QPainter, piece: tuple) -> None:
        _day, start, _end, title, color, block = piece
        box = self._box(piece)
        if box.height() < 1:
            return
        painter.setPen(QPen(QColor(theme.color("bg")), 1))
        painter.setBrush(QColor(color if block else theme.color("surface_2")))
        painter.drawRoundedRect(box, 5, 5)
        painter.setPen(QColor(readable(color) if block else theme.color("muted")))
        inside = box.adjusted(5, 1, -3, -1)
        text = painter.fontMetrics().elidedText(title, Qt.TextElideMode.ElideRight, int(inside.width()))
        height = painter.fontMetrics().height()
        if inside.height() >= height * 2 and block:
            painter.drawText(inside, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, f"{text}\n{clock(start)}")
        elif inside.height() >= height - 5:
            painter.drawText(inside, Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft, text)

    def _at(self, place: QPointF) -> tuple | None:
        found = [piece for piece in self.pieces if self._box(piece).contains(place)]
        return max(found, key=lambda piece: bool(piece[5]), default=None)

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            if piece := self._at(QPointF(event.pos())):
                text = f"{piece[3]}, {clock(piece[1])} às {clock(piece[2])}"
                QToolTip.showText(event.globalPos(), plain_tip(text), self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        piece = self._at(event.position())
        hand = event.position().x() > self.LEFT and (piece is None or piece[5])
        self.setCursor(Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        place = event.position()
        if event.button() != Qt.MouseButton.LeftButton or place.x() <= self.LEFT or place.y() <= self.TOP:
            return
        if piece := self._at(place):
            if piece[5]:
                self.block_clicked.emit(piece[5])
            return
        day = min(6, int((place.x() - self.LEFT) * 7 / (self.width() - self.LEFT)))
        minute = self.first + (place.y() - self.TOP) * (DAY - self.first) / (self.height() - self.TOP - 6)
        self.time_clicked.emit(day, max(0, min(DAY - 30, round(minute / 15) * 15)))


class LastDays(QWidget):
    """The last days of a streak, from the oldest to today. What is not a day of it is only a dot."""

    SIDE = 20

    def __init__(self, days: list[dict], parent=None):
        super().__init__(parent)
        self.days = days
        self.setFixedSize(self.SIDE * len(days), self.SIDE)
        done = sum(day["state"] == "done" for day in days)
        self.setAccessibleName(f"{done} dias feitos nos últimos {len(days)}")
        tip = "\n".join(f"{day['date'][8:]}/{day['date'][5:7]}: {STATES[day['state']]}" for day in days)
        self.setToolTip(plain_tip(tip))

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for index, day in enumerate(self.days):
            box = QRectF(index * self.SIDE + 2, 2, self.SIDE - 5, self.SIDE - 5)
            state = day["state"]
            if state == "done":
                icon("flame", "secondary").paint(painter, box.toRect().adjusted(-1, -1, 1, 1))
            elif state == "free":
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.color("disabled")))
                painter.drawEllipse(box.center(), 2, 2)
            else:
                role = {"missed": "danger", "saved": "secondary", "due": "primary"}[state]
                painter.setPen(QPen(QColor(theme.color(role)), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(box.center(), 5, 5)


def item_fields(kind: str, item=None) -> list[Field]:
    """What is asked about a commitment. Without `item`, with the usual values of its kind."""
    usual = KINDS.get(kind, KINDS["other"])

    def now(name: str):
        return getattr(item, name) if item else usual.get({"weekdays": "days"}.get(name, name), 0)

    fields = []
    if kind != "sleep":
        title = item.title if item else "" if kind == "other" else usual["name"]
        fields.append(Field("title", "Nome", title, limit=60, hint="Ex.: aula de violão"))
    fields += [
        Field("weekdays", "Dias", days_of(now("weekdays")), "days"),
        Field("starts", usual.get("starts_name", "Começa às"), time_of(now("starts")), "time"),
        Field("ends", usual.get("ends_name", "Termina às"), time_of(now("ends")), "time"),
        Field("ready", usual.get("ready_name", "Se arrumar antes (min)"), now("ready"), "number", 240),
    ]
    if usual["travel"] or (item and (item.going or item.coming)):
        fields.append(Field("going", "Tempo de ida (min)", now("going"), "number", 240))
    if usual["travel"] or kind == "sleep" or now("coming"):
        name = usual.get("coming_name", "Tempo de volta (min)")
        fields.append(Field("coming", name, now("coming"), "number", 240))
    if usual["light"]:
        light = item.light if item else 0
        fields.append(Field("light", "Revisar uns cartões aqui", light, "choice", options=YES_NO))
    if usual["travel"]:
        light = item.travel_light if item else 0
        fields.append(Field("travel_light", "Revisar cartões na ida", light, "choice", options=YES_NO))
    return fields


def time_of(minutes: int) -> time:
    return time(minutes // 60 % 24, minutes % 60)
