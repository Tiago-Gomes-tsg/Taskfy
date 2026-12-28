"""What only the page of the schedule draws: the week, the last days of a streak and the form of a commitment."""

from __future__ import annotations

from datetime import time

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from taskfy.core.planner import DAY, KINDS, clock, days_of
from taskfy.core.services.schedule_service import FREE_NIGHT
from taskfy.core.time_utils import local_today
from taskfy.ui.components.form_dialog import WEEKDAYS, Field
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import plain_tip

YES_NO = (("Não", 0), ("Sim", 1))
WHEN = (("Hora certa", 0), ("Em algum momento entre as duas", 1))
STATES = {
    "done": "feito", "due": "falta hoje", "free": "não é dia", "saved": "falta perdoada", "missed": "não fez",
    "owed": "falta compensar", "made": "compensado em outro dia",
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
        self.dates: list = []
        self.setMouseTracking(True)
        self.setAccessibleName("Semana de estudo")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(620)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(420, 620)

    def show_pieces(self, pieces: list[tuple], dates: list | None = None) -> None:
        """With `dates`, it is one week of the calendar and each day has its number."""
        self.pieces, self.dates = pieces, dates or []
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
            short = f"{short} {self.dates[day].day}" if self.dates else short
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
                role = {"missed": "danger", "saved": "secondary", "made": "secondary", "due": "primary", "owed": "primary"}[state]
                painter.setPen(QPen(QColor(theme.color(role)), 1.6))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(box.center(), 5, 5)


def item_fields(kind: str, item=None) -> list[Field]:
    """What is asked about a commitment. Without `item`, with the usual values of its kind."""
    if item and kind == "sleep" and item.loose:
        return night_fields(item)
    usual = KINDS.get(kind, KINDS["other"])

    def now(name: str):
        return getattr(item, name) if item else usual.get({"weekdays": "days"}.get(name, name), 0)

    fields = []
    if kind != "sleep":
        title = item.title if item else "" if kind == "other" else usual["name"]
        fields.append(Field("title", "Nome", title, limit=60, hint="Ex.: aula de violão"))
    fields += [
        Field("weekdays", "Acorda em" if kind == "sleep" else "Dias", days_of(now("weekdays")), "days"),
        Field("starts", usual.get("starts_name", "Começa às"), time_of(now("starts")), "time"),
        Field("ends", usual.get("ends_name", "Termina às"), time_of(now("ends")), "time"),
    ]
    if kind != "sleep":
        fields.append(Field("loose", "Horário", item.loose if item else 0, "choice", options=WHEN))
    fields.append(Field("ready", usual.get("ready_name", "Se arrumar antes (min)"), now("ready"), "number", 240))
    if usual["travel"] or (item and (item.going or item.coming)):
        fields.append(Field("going", "Tempo de ida (min)", now("going"), "number", 240))
    if usual["travel"] or kind == "sleep" or now("coming"):
        name = usual.get("coming_name", "Tempo de volta (min)")
        fields.append(Field("coming", name, now("coming"), "number", 240))
    if kind != "sleep":
        fields.append(Field("spare", "Folga depois (min)", item.spare if item else 0, "number", 240, "Para hora extra ou atraso."))
    if usual["light"]:
        light = item.light if item else 0
        fields.append(Field("light", "Revisar uns cartões aqui", light, "choice", options=YES_NO))
    if usual["travel"]:
        light = item.travel_light if item else 0
        fields.append(Field("travel_light", "Revisar cartões na ida", light, "choice", options=YES_NO))
    return fields


def night_fields(item=None) -> list[Field]:
    """A night without a time to sleep or to wake up."""
    starts, ends = (item.starts, item.ends) if item else FREE_NIGHT
    return [
        Field("weekdays", "Noites", days_of(item.weekdays) if item else [], "days"),
        Field("starts", "Nessa noite, estudo só até", time_of(starts), "time"),
        Field("ends", "Na manhã seguinte, só depois das", time_of(ends), "time"),
        Field("", "", "Marque a noite em que você se deita. A hora de acordar vale na manhã seguinte, no lugar do sono de sempre.", "note"),
    ]


def off_fields(others: list, item=None) -> list[Field]:
    """A day off from something of the routine."""
    return [
        Field("title", "Nome", item.title if item else "Folga", limit=60),
        Field("cancels", "Folga de", item.cancels if item else others[0].mark, "choice",
              options=tuple((one.title, one.mark) for one in others)),
        Field("weekdays", "Dias", days_of(item.weekdays) if item else [], "days"),
        *_rhythm_fields(item),
    ]  # fmt: skip


def option_fields(item, others: list) -> list[Field]:
    """What few commitments need, apart from the usual form."""
    days = days_of(item.weekdays)
    fields = []
    if len(days) > 1 and item.kind != "sleep":
        options = [("Em todos os dias marcados", -1)]
        options += [(f"Em um só, quase sempre {WEEKDAYS[day][1].lower()}", day) for day in days]
        fields.append(Field("usual", "Acontece", item.usual, "choice", options=tuple(options)))
    fields += _rhythm_fields(item)
    options = (("De nada", ""), *((one.title, one.mark) for one in others))
    fields.append(Field("cancels", "No lugar de", item.cancels, "choice", options=options))
    if item.kind != "sleep":
        options = (("Pode ter estudo", 0), ("Sem estudo até o fim do dia", 1))
        fields.append(Field("closes", "Depois dele", item.closes, "choice", options=options))
    return fields


def _rhythm_fields(item=None) -> list[Field]:
    since = (item.since if item else "") or local_today().isoformat()
    return [
        Field("every", "A cada quantas semanas", item.every if item else 1, "number", 52),
        Field("since", "Uma data em que acontece", since, "date"),
        Field("", "", "Com 1, é toda semana e a data não importa.", "note"),
    ]


def time_of(minutes: int) -> time:
    return time(minutes // 60 % 24, minutes % 60)
