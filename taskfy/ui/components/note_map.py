"""The map of the notes: a point for each one and a line for each link."""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

from taskfy.core.memory import FOLDER
from taskfy.core.vault import Note
from taskfy.ui.themes import theme

MOST = 600  # Notes on the map. The most linked ones come first.


def arrange(count: int, pairs: list[tuple[int, int]], steps: int = 160) -> np.ndarray:
    """Places between -1 and 1: the points push each other away and the lines pull them together."""
    if not count:
        return np.zeros((0, 2))
    turn = np.arange(count) * 2.399963
    places = np.stack([np.cos(turn), np.sin(turn)], 1) * np.sqrt((np.arange(count) + 0.5) / count)[:, None]
    ends = np.array(pairs, dtype=int).reshape(-1, 2)
    near = 1 / np.sqrt(count)
    for step in range(steps):
        apart = places[:, None] - places[None]
        distance = np.maximum(np.hypot(apart[..., 0], apart[..., 1]), 1e-3)
        move = (apart * (near**2 / distance**2)[..., None]).sum(1)
        if len(ends):
            line = places[ends[:, 0]] - places[ends[:, 1]]
            pull = line * (np.hypot(line[:, 0], line[:, 1]) / near)[:, None]
            np.add.at(move, ends[:, 0], -pull)
            np.add.at(move, ends[:, 1], pull)
        move -= places * near  # Keeps the loose ones from drifting away.
        length = np.maximum(np.hypot(move[:, 0], move[:, 1]), 1e-9)
        most = 0.12 * (1 - step / steps) + 0.002
        places += move * (np.minimum(length, most) / length)[:, None]
    places -= places.mean(0)
    return places / max(1e-6, np.abs(places).max())


def prepare(notes: list[Note], pairs: list[tuple[int, int]]) -> tuple[list[Note], list[tuple[int, int]], np.ndarray, int]:
    """The notes to draw, their lines, their places, and how many were left out. Slow: meant for a thread."""
    links = np.zeros(len(notes), int)
    for one, other in pairs:
        links[one] += 1
        links[other] += 1
    chosen = sorted(range(len(notes)), key=lambda index: -links[index])[:MOST]
    order = {old: new for new, old in enumerate(chosen)}
    lines = [(order[one], order[other]) for one, other in pairs if one in order and other in order]
    return [notes[index] for index in chosen], lines, arrange(len(chosen), lines), len(notes) - len(chosen)


class NoteMap(QWidget):
    note_chosen = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self.setAccessibleName("Mapa das notas")
        self.notes: list[Note] = []
        self.pairs: list[tuple[int, int]] = []
        self._places = np.zeros((0, 2))
        self._sizes = np.zeros(0)
        self._near: dict[int, set[int]] = {}
        self._zoom, self._move = 1.0, QPointF()
        self._over: int | None = None
        self._pressed: QPointF | None = None
        self._dragged = False
        self.current = ""

    def show_notes(self, notes: list[Note], pairs: list[tuple[int, int]], places: np.ndarray) -> None:
        self.notes, self.pairs, self._places, self._over = notes, pairs, places, None
        self._near = {index: set() for index in range(len(notes))}
        for one, other in pairs:
            self._near[one].add(other)
            self._near[other].add(one)
        self._sizes = np.array([4 + 2.2 * np.sqrt(len(self._near[index])) for index in range(len(notes))])
        self.update()

    def _screen(self) -> np.ndarray:
        half = min(self.width(), self.height()) / 2 - 40
        center = np.array([self.width() / 2 + self._move.x(), self.height() / 2 + self._move.y()])
        return self._places * [max(half, (self.width() / 2 - 90)), half] * self._zoom + center

    def _at(self, point: QPointF) -> int | None:
        if not self.notes:
            return None
        away = self._screen() - [point.x(), point.y()]
        away = np.hypot(away[:, 0], away[:, 1]) - self._sizes
        best = int(away.argmin())
        return best if away[best] < 6 else None

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        places = [QPointF(float(x), float(y)) for x, y in self._screen()]
        bright = {self._over} | self._near.get(self._over, set()) if self._over is not None else None
        line, strong = QColor(theme.color("muted")), QColor(theme.color("primary"))
        line.setAlpha(90)
        for one, other in self.pairs:
            chosen = self._over in (one, other)
            painter.setPen(QPen(strong if chosen else line, 1.8 if chosen else 1))
            painter.drawLine(places[one], places[other])
        view = QRectF(self.rect())
        crowded = len(self.notes) > 60 and self._zoom < 1.8
        for index, note in enumerate(self.notes):
            place, size = places[index], float(self._sizes[index])
            if not view.adjusted(-60, -20, 60, 20).contains(place):
                continue
            faded = bright is not None and index not in bright
            color = QColor(theme.color("accent" if note.path.startswith(f"{FOLDER}/") else "primary"))
            color.setAlpha(70 if faded else 255)
            painter.setBrush(color)
            painter.setPen(QPen(QColor(theme.color("text")), 2) if note.path == self.current else Qt.PenStyle.NoPen)
            painter.drawEllipse(place, size, size)
            if (bright and index in bright) or (not faded and (not crowded or len(self._near[index]) > 5)):
                painter.setPen(QColor(theme.color("text")))
                name = painter.fontMetrics().elidedText(note.name, Qt.TextElideMode.ElideRight, 150)
                painter.drawText(QRectF(place.x() - 80, place.y() + size + 2, 160, 18), Qt.AlignmentFlag.AlignHCenter, name)

    def wheelEvent(self, event) -> None:  # noqa: N802
        zoom = min(8.0, max(0.4, self._zoom * 1.0015 ** event.angleDelta().y()))
        middle = QPointF(self.width() / 2, self.height() / 2)
        point = event.position() - middle
        self._move = point - (point - self._move) * (zoom / self._zoom)  # What is under the mouse stays there.
        self._zoom = zoom
        self.update()
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._pressed, self._dragged = event.position(), False

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        point = event.position()
        if self._pressed is not None:
            if self._dragged or (point - self._pressed).manhattanLength() > 5:
                self._dragged = True
                self._move += point - self._pressed
                self._pressed = point
                self.update()
            return
        over = self._at(point)
        if over != self._over:
            self._over = over
            self.setCursor(Qt.CursorShape.ArrowCursor if over is None else Qt.CursorShape.PointingHandCursor)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        clicked = None if self._dragged else self._at(event.position())
        self._pressed = None
        if clicked is not None:
            self.note_chosen.emit(self.notes[clicked].path)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self._over = None
        self.update()
