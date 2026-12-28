"""The map of the notes: a point for each one and a line for each link, on a plane or on a globe that turns.

celular/src/mapa.js draws the same map on the phone.
"""

from __future__ import annotations

import json
import math
import time
from contextlib import suppress
from typing import NamedTuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from taskfy.core.memory import FOLDER
from taskfy.core.vault import Note
from taskfy.ui import motion
from taskfy.ui.attention import watched
from taskfy.ui.themes import theme

MOST = 600  # Notes on the map. The most linked ones come first.
FRAME_MS = 40
TURN = 0.10  # How far the globe turns alone in a second, in radians.
REST_S = 6.0  # After somebody touches it, the globe waits this long before turning again.
FAR = 4.0  # How far from the middle of the plane a point can be taken.
HIGH = 1.8  # The same for the globe, where its radius is 1.
EYE = 3.2  # Where the person sees the globe from.
TILT = 0.35
NAMES = 150  # Names tried in one picture. More than this never fit.


class Drawing(NamedTuple):
    notes: list[Note]
    pairs: list[tuple[int, int]]
    flat: np.ndarray
    globe: np.ndarray
    left_out: int


def arrange(count: int, pairs: list[tuple[int, int]], steps: int = 160, *, globe: bool = False) -> np.ndarray:
    """Places between -1 and 1, or on a ball: the points push each other away and the lines pull them together."""
    if not count:
        return np.zeros((0, 3 if globe else 2))
    turn, part = np.arange(count) * 2.399963, (np.arange(count) + 0.5) / count
    if globe:
        height = 1 - 2 * part
        around = np.sqrt(1 - height**2)
        places = np.stack([np.cos(turn) * around, height, np.sin(turn) * around], 1)
    else:
        places = np.stack([np.cos(turn), np.sin(turn)], 1) * np.sqrt(part)[:, None]
    ends = np.array(pairs, dtype=int).reshape(-1, 2)
    near, hold = (2 if globe else 1) / np.sqrt(count), 0.3 if globe else 0.5  # Loose groups leave room for the names.
    for step in range(steps):
        square = (places**2).sum(1)
        push = near**2 / np.maximum(square[:, None] + square[None] - 2 * places @ places.T, 1e-6)
        move = places * push.sum(1)[:, None] - push @ places
        if len(ends):
            line = places[ends[:, 0]] - places[ends[:, 1]]
            pull = line * (np.linalg.norm(line, axis=1) / near * hold)[:, None]
            np.add.at(move, ends[:, 0], -pull)
            np.add.at(move, ends[:, 1], pull)
        if not globe:
            move -= places * near * 12  # Keeps the loose ones from drifting away.
        length = np.maximum(np.linalg.norm(move, axis=1), 1e-9)
        most = 0.12 * (1 - step / steps) + 0.002
        places = places + move * (np.minimum(length, most) / length)[:, None]
        if globe:
            places -= places.mean(0) / 2  # All around the ball, not on one side.
            places /= np.maximum(np.linalg.norm(places, axis=1), 1e-6)[:, None]
    if globe:
        return places
    places -= (places.max(0) + places.min(0)) / 2
    return places / np.maximum(1e-6, np.abs(places).max(0))  # Uses all the width and all the height.


def prepare(notes: list[Note], pairs: list[tuple[int, int]]) -> Drawing:
    """What to draw. Slow: meant for a thread."""
    links = np.zeros(len(notes), int)
    for one, other in pairs:
        links[one] += 1
        links[other] += 1
    chosen = sorted(range(len(notes)), key=lambda index: -links[index])[:MOST]
    order = {old: new for new, old in enumerate(chosen)}
    lines = [(order[one], order[other]) for one, other in pairs if one in order and other in order]
    places = (arrange(len(chosen), lines, globe=globe) for globe in (False, True))
    return Drawing([notes[index] for index in chosen], lines, *places, len(notes) - len(chosen))


def turned(yaw: float, pitch: float) -> np.ndarray:
    """The matrix of the globe. The first row points right, the second down and the third to the person."""
    a, b, c, d = math.cos(yaw), math.sin(yaw), math.cos(pitch), math.sin(pitch)
    return np.array([[a, 0, b], [b * d, c, -a * d], [-b * c, d, a * c]])


def place_names(
    wanted: list[tuple[int, float, float, float, float]], points: np.ndarray, sides: dict[int, int], height: float, room: tuple[int, int],
    always: set[int] = frozenset(),
) -> dict[int, tuple[float, float]]:
    """Where each name goes, around its point, so that none covers another name or a point. Those that do not fit are left out,
    but the ones in `always` may cover a point.

    `wanted` has the index, x, y, size of the point and width of the name, the most important first. `points` has x, y and size.
    `sides` keeps the side of each name, so that it does not jump while the globe turns.
    """
    placed, boxes, count = {}, np.zeros((len(wanted), 4)), 0
    for index, x, y, size, width in wanted:
        gap, near = size + 3, size * 0.7 + 1
        inside = min(max(x - width / 2, 2), max(2, room[0] - width - 2))
        corners = (
            (inside, y + gap), (inside, y - gap - height), (x + gap, y - height / 2), (x - gap - width, y - height / 2),
            (x + near, y + near), (x - near - width, y + near), (x + near, y - near - height), (x - near - width, y - near - height),
        )  # fmt: skip
        best = None
        for side in sorted(range(8), key=lambda side: side != sides.get(index, 0)):
            left, top = corners[side]
            others = boxes[:count]
            if ((left < others[:, 2]) & (others[:, 0] < left + width) & (top < others[:, 3]) & (others[:, 1] < top + height)).any():
                continue
            across = np.clip(points[:, 0], left, left + width) - points[:, 0]
            down = np.clip(points[:, 1], top, top + height) - points[:, 1]
            covered = int((np.hypot(across, down) < points[:, 2]).sum())
            covered += 3 * (left < 2 or top < 2 or left + width > room[0] - 2 or top + height > room[1] - 2)  # Cut by the edge.
            if best is None or covered < best[0]:
                best = covered, side
            if not covered:
                break
        if best and (not best[0] or index in always):
            sides[index] = best[1]
            left, top = corners[best[1]]
            boxes[count] = left, top, left + width, top + height
            count += 1
            placed[index] = left, top
    return placed


def mixed(one: str, other: str, part: float) -> QColor:
    a, b = QColor(theme.color(one)), QColor(theme.color(other))
    return QColor(*(round(x + (y - x) * part) for x, y in zip(a.getRgb()[:3], b.getRgb()[:3], strict=True)))


def ground(least: int) -> QColor:
    """The surface of the theme, lighter in the dark ones until it has this much light, from 0 to 255."""
    color = mixed("surface_3", "surface_3", 0)
    for part in range(1, 13):
        if theme.is_light() or 0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue() >= least:
            break
        color = mixed("surface_3", "text", part * 0.03)
    return color


class NoteMap(QWidget):
    note_chosen = Signal(str)
    arranged = Signal()  # The person moved a point, or chose the plane or the globe.

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setMinimumHeight(200)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Mapa das notas")
        self.notes: list[Note] = []
        self.pairs: list[tuple[int, int]] = []
        self.current = ""
        self.deep = False
        self.moved: dict[str, dict[str, list[float]]] = {"flat": {}, "globe": {}}
        self._tidy = {"flat": np.zeros((0, 2)), "globe": np.zeros((0, 3))}
        self._places = dict(self._tidy)
        self._sizes = np.zeros(0)
        self._near: dict[int, set[int]] = {}
        self._sides: dict[int, int] = {}
        self._zoom, self._move, self._free = 1.0, np.zeros(2), False
        self._yaw, self._pitch, self._reach = 0.5, TILT, 1.0
        self._over: int | None = None
        self._pressed: QPointF | None = None
        self._held: int | None = None
        self._dragged = False
        self._still_until = 0.0
        self._clock = time.monotonic()
        self._animation = None
        self._timer = QTimer(self)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)

    # What is shown

    def show_notes(self, drawing: Drawing) -> None:
        self._stop()
        self.notes, self.pairs = drawing.notes, drawing.pairs
        self._over = self._held = self._pressed = None
        self._sides = {}
        self._tidy = {"flat": drawing.flat, "globe": drawing.globe}
        self._near = {index: set() for index in range(len(self.notes))}
        for one, other in self.pairs:
            self._near[one].add(other)
            self._near[other].add(one)
        self._sizes = np.array([min(22, 5 + 2.2 * math.sqrt(len(self._near[index]))) for index in range(len(self.notes))])
        for kind, tidy in self._tidy.items():
            places = tidy.copy()
            for index, note in enumerate(self.notes):
                if (place := self.moved[kind].get(note.path)) is not None:
                    places[index] = place
            self._places[kind] = places
        self.update()

    def state(self) -> str:
        return json.dumps({"deep": self.deep, "moved": self.moved}, ensure_ascii=False)

    def restore(self, text: str) -> None:
        """What `state` gave. Anything strange in it is ignored."""
        with suppress(ValueError, LookupError, AttributeError, TypeError):
            data = json.loads(text)
            for kind, size in (("flat", 2), ("globe", 3)):
                self.moved[kind] = {
                    str(path): [float(item) for item in place]
                    for path, place in data["moved"][kind].items()
                    if len(place) == size and all(abs(float(item)) <= FAR for item in place)
                }
            self.deep = data["deep"] is True
        self._run()

    def use_globe(self, deep: bool) -> None:
        if deep != self.deep:
            self._stop()
            self.deep, self._over, self._sides = deep, None, {}
            self.arranged.emit()
        self._run()
        self.update()

    def center(self) -> None:
        """Bring all the points back to the view."""
        self._stop()
        self._touch()
        if self.deep:
            start, end = (self._pitch, self._reach), (TILT, self._fit())
        else:
            start, end = (self._zoom, self._move), self._fit()

        def step(part: float) -> None:
            first, second = (a + (b - a) * part for a, b in zip(start, end, strict=True))
            if self.deep:
                self._pitch, self._reach = first, second
            else:
                self._zoom, self._move = first, second
            self.update()

        def done() -> None:
            self._free = False

        self._animate(step, done)

    def organize(self) -> None:
        """Undo what was dragged, and show everything."""
        self._stop()
        self._touch()
        kind = self._kind
        self.moved[kind] = {}
        start, end = self._places[kind], self._tidy[kind].copy()

        def step(part: float) -> None:
            self._places[kind] = start + (end - start) * part
            self.update()

        self._animate(step, self.center)
        self.arranged.emit()

    @property
    def _kind(self) -> str:
        return "globe" if self.deep else "flat"

    def _animate(self, step, done) -> None:
        if not motion.on() or not self.isVisible():
            step(1.0)
            done()
            return

        def finished() -> None:
            self._animation = None
            done()

        self._animation = motion.tween(self, 350, step, finished)

    def _stop(self) -> None:
        """End an animation where it goes to, so that nothing stays half way."""
        while self._animation:
            animation, self._animation = self._animation, None
            animation.setCurrentTime(animation.duration())

    # Where the points are

    def _scale(self) -> np.ndarray:
        half = max(40, min(self.width(), self.height()) / 2 - 40)
        return np.array([max(half, self.width() / 2 - 90), half])

    def _radius(self) -> float:
        return max(40, min(self.width(), self.height()) / 2 - 30) * self._reach

    def _middle(self) -> np.ndarray:
        return np.array([self.width() / 2, self.height() / 2])

    def _fit(self):
        """The zoom and the place of the plane, or how close the globe is, that show every point."""
        if self.deep:
            farthest = np.linalg.norm(self._places["globe"], axis=1).max(initial=1.0)
            return math.sqrt(EYE**2 - farthest**2) / EYE / float(farthest) * (1.05 if farthest <= 1 else 1)
        spots = self._places["flat"] * self._scale()
        if not len(spots):
            return 1.0, np.zeros(2)
        low, high = spots.min(0), spots.max(0)
        room = np.maximum(self._middle() * 2 - [170, 80], 60)
        zoom = float(np.clip((room / np.maximum(high - low, 1)).min(), 0.1, 1.6))
        return zoom, -(low + high) / 2 * zoom

    def _screen(self) -> np.ndarray:
        """x, y and nearness of each point. On the plane all are equally near."""
        if not self.deep:
            if not self._free and not self._animation and self._held is None:
                self._zoom, self._move = self._fit()
            spots = self._places["flat"] * self._scale() * self._zoom + self._middle() + self._move
            return np.column_stack([spots, np.ones(len(spots))])
        return self._project(self._places["globe"])

    def _project(self, places: np.ndarray) -> np.ndarray:
        seen = places @ turned(self._yaw, self._pitch).T
        depth = EYE / np.maximum(EYE - seen[:, 2], 0.6)
        return np.column_stack([seen[:, :2] * self._radius() * depth[:, None] + self._middle(), seen[:, 2]])

    def _keep_near(self) -> None:
        """However far the plane is dragged, one point stays in the view, so nobody gets lost."""
        spots = self._screen()[:, :2]
        if len(spots):
            edge = np.minimum(50, self._middle() / 2)
            back = np.clip(spots, edge, self._middle() * 2 - edge) - spots
            self._move = self._move + back[int(np.linalg.norm(back, axis=1).argmin())]

    def _at(self, point: QPointF) -> int | None:
        if not self.notes:
            return None
        seen = self._screen()
        away = np.hypot(seen[:, 0] - point.x(), seen[:, 1] - point.y()) - self._sizes - (seen[:, 2] * 3 if self.deep else 0)
        best = int(away.argmin())
        return best if away[best] < 6 else None

    # The globe turns alone

    def _run(self) -> None:
        self._clock = time.monotonic()
        if self.deep and self.isVisible() and motion.on():
            self._timer.start()
        else:
            self._timer.stop()

    def _touch(self) -> None:
        self._still_until = time.monotonic() + REST_S

    def _tick(self) -> None:
        now = time.monotonic()
        passed, self._clock = min(0.2, now - self._clock), now
        if now < self._still_until or self._pressed is not None or self._over is not None or self._animation or not watched(self):
            return
        self._yaw = (self._yaw + TURN * passed) % math.tau
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._run()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()
        self._pressed = self._held = self._over = None

    # Drawing

    def paintEvent(self, _event) -> None:  # noqa: N802
        start = time.perf_counter()
        self._paint()
        # A map with hundreds of notes turns in bigger steps instead of taking all of the processor.
        self._timer.setInterval(max(FRAME_MS, min(400, int((time.perf_counter() - start) * 3000))))

    def _paint(self) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._paint_ground(painter)
        if not self.notes:
            return
        seen = self._screen()
        bright = {self._over} | self._near.get(self._over, set()) if self._over is not None else None
        self._paint_lines(painter, seen)
        text = QColor(theme.color("text"))
        sizes = self._sizes * (0.8 + 0.2 * seen[:, 2]) if self.deep else self._sizes
        for index in np.argsort(seen[:, 2], kind="stable"):
            note, place, size = self.notes[index], QPointF(*seen[index, :2]), float(max(2.5, sizes[index]))
            color = QColor(theme.color("accent" if note.path.startswith(f"{FOLDER}/") else "primary"))
            color.setAlphaF(self._strength(seen[index, 2], bright is not None and index not in bright))
            painter.setBrush(color)
            edge = QColor(text)
            edge.setAlphaF(1.0 if note.path == self.current else color.alphaF() * 0.45)
            painter.setPen(QPen(edge, 2.6 if note.path == self.current else 1))
            painter.drawEllipse(place, size, size)
        self._paint_names(painter, seen, sizes, bright)

    def _strength(self, near: float, faded: bool) -> float:
        strength = 0.35 + 0.65 * min(1.0, max(0.0, (near + 1) / 1.4)) if self.deep else 1.0
        return strength * (0.3 if faded else 1.0)

    def _paint_ground(self, painter: QPainter) -> None:
        """Lighter than the page, so that the map stands out without tiring the eyes."""
        middle = QPointF(*self._middle())
        light = QRadialGradient(middle, max(self.width(), self.height()) * 0.62)
        light.setColorAt(0, ground(82))
        light.setColorAt(1, ground(62))
        painter.setBrush(light)
        painter.setPen(QPen(QColor(theme.color("line")), 1))
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 12, 12)
        grid = QColor(theme.color("text"))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if self.deep:
            self._paint_globe(painter, middle, grid)
            return
        grid.setAlpha(38)
        painter.setPen(QPen(grid, 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        gap = 42 * self._zoom
        while gap < 30:
            gap *= 2
        while gap > 70:
            gap /= 2
        left, top = ((self._middle() + self._move) % gap).tolist()
        painter.drawPoints([
            QPointF(left + column * gap, top + line * gap)
            for column in range(int(self.width() / gap) + 1) for line in range(int(self.height() / gap) + 1)
        ])  # fmt: skip

    def _paint_globe(self, painter: QPainter, middle: QPointF, grid: QColor) -> None:
        radius = self._radius() * EYE / math.sqrt(EYE**2 - 1)  # The edge of a ball seen from near.
        ball = QRadialGradient(middle - QPointF(radius * 0.35, radius * 0.4), radius * 1.5)
        glow = QColor(theme.color("primary"))
        for place, alpha in ((0, 46), (0.7, 20), (1, 8)):
            glow.setAlpha(alpha)
            ball.setColorAt(place, glow)
        painter.setBrush(ball)
        glow.setAlpha(120)
        painter.setPen(QPen(glow, 1.2))
        painter.drawEllipse(middle, radius, radius)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        turn = np.linspace(0, math.tau, 49)
        rings = [
            np.column_stack([np.cos(turn) * math.cos(up), np.full(49, math.sin(up)), np.sin(turn) * math.cos(up)])
            for up in np.radians((-60, -30, 0, 30, 60))
        ]
        rings += [
            np.column_stack([np.cos(turn) * math.cos(side), np.sin(turn), np.cos(turn) * math.sin(side)])
            for side in np.radians(range(0, 180, 30))
        ]
        paths = {False: QPainterPath(), True: QPainterPath()}  # The far side and the near one.
        for ring in rings:
            seen, last = self._project(ring).tolist(), None
            for (x, y, near), (to_x, to_y, _far) in zip(seen, seen[1:], strict=False):
                side = near > 0
                if side != last:
                    paths[side].moveTo(x, y)
                paths[side].lineTo(to_x, to_y)
                last = side
        for side, path in paths.items():
            grid.setAlpha(44 if side else 16)
            painter.setPen(QPen(grid, 1))
            painter.drawPath(path)

    def _paint_lines(self, painter: QPainter, seen: np.ndarray) -> None:
        if not self.pairs:
            return
        ends = np.array(self.pairs)
        bends = None
        if self.deep:  # The lines follow the ball instead of crossing it.
            places = self._places["globe"]
            half = (places[ends[:, 0]] + places[ends[:, 1]]) / 2
            length = np.linalg.norm(half, axis=1)
            height = np.linalg.norm(places, axis=1)
            wanted = (height[ends[:, 0]] + height[ends[:, 1]]) / 2 * 1.04
            out = half * (wanted / np.maximum(length, 0.25))[:, None]
            bends = self._project(2 * out - half)
        line, strong = mixed("text", "muted", 0.4), QColor(theme.color("primary"))
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, len(self.pairs) <= 300)
        spots = [QPointF(x, y) for x, y, _near in seen.tolist()]
        nearness = np.minimum(seen[ends[:, 0], 2], seen[ends[:, 1], 2]).tolist()
        for number in np.argsort(nearness, kind="stable").tolist():
            one, other = self.pairs[number]
            chosen = self._over in (one, other)
            color = strong if chosen else line
            color.setAlphaF(0.95 if chosen else 0.5 * self._strength(nearness[number], self._over is not None))
            painter.setPen(QPen(color, 2.2 if chosen else 1.2))
            if bends is None:
                painter.drawLine(spots[one], spots[other])
            else:
                path = QPainterPath(spots[one])
                path.quadTo(QPointF(*bends[number, :2]), spots[other])
                painter.drawPath(path)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    def _paint_names(self, painter: QPainter, seen: np.ndarray, sizes: np.ndarray, bright: set[int] | None) -> None:
        metrics = painter.fontMetrics()

        def rank(index: int) -> tuple:
            return (
                index != self._over, not (bright and index in bright), self.notes[index].path != self.current,
                -len(self._near[index]) - (4 * seen[index, 2] if self.deep else 0),
            )  # fmt: skip

        view = QRectF(self.rect()).adjusted(-60, -20, 60, 20)
        shown = [
            index for index in range(len(self.notes))
            if view.contains(QPointF(*seen[index, :2])) and (index in bright if bright else seen[index, 2] > -0.1)
        ]  # fmt: skip
        names, wanted = {}, []
        current = {index for index in shown if self.notes[index].path == self.current}
        for index in sorted(shown, key=rank)[: NAMES if len(self.notes) <= 150 else NAMES // 3]:
            names[index] = metrics.elidedText(self.notes[index].name, Qt.TextElideMode.ElideRight, 190)
            wanted.append((index, *seen[index, :2].tolist(), float(sizes[index]), metrics.horizontalAdvance(names[index]) + 10.0))
        places = place_names(wanted, np.column_stack([seen[:, :2], sizes]), self._sides, metrics.height() + 2, (self.width(), self.height()), (bright or set()) | current)
        back, text = mixed("surface_3", "surface_2", 1.0), QColor(theme.color("text"))
        for index, (left, top) in places.items():
            strength = 1.0 if bright else self._strength(seen[index, 2], False)
            box = QRectF(left, top, next(item[4] for item in wanted if item[0] == index), metrics.height() + 2)
            back.setAlphaF(0.78 * strength)
            text.setAlphaF(strength)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(back)
            painter.drawRoundedRect(box, 5, 5)
            painter.setPen(text)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, names[index])

    # Mouse and keyboard

    def _closer(self, times: float, point: QPointF | None = None) -> None:
        self._stop()
        self._touch()
        if self.deep:
            self._reach = min(6.0, max(0.3, self._reach * times))
        else:
            self._screen()  # Gives the zoom its first value.
            zoom = min(8.0, max(0.1, self._zoom * times))
            away = np.zeros(2) if point is None else np.array([point.x(), point.y()]) - self._middle()
            self._move = away - (away - self._move) * (zoom / self._zoom)  # What is under the mouse stays there.
            self._zoom, self._free = zoom, True
            self._keep_near()
        self.update()

    def _push(self, right: float, down: float) -> None:
        """Move the plane, or turn the globe."""
        self._touch()
        if self.deep:
            self._yaw = (self._yaw + right / self._radius()) % math.tau
            self._pitch = min(1.5, max(-1.5, self._pitch - down / self._radius()))
        else:
            self._screen()
            self._move, self._free = self._move + [right, down], True
            self._keep_near()
        self.update()

    def _carry(self, index: int, right: float, down: float) -> None:
        """Take a point with the mouse. On the globe it moves along the screen, at the depth where it is."""
        kind = self._kind
        place = self._places[kind][index]
        if self.deep:
            near = float((turned(self._yaw, self._pitch) @ place)[2])
            step = np.array([right, down, 0]) / self._radius() * max(EYE - near, 0.6) / EYE
            place = place + step @ turned(self._yaw, self._pitch)
            place = place * min(1.0, HIGH / max(1e-6, float(np.linalg.norm(place))))
        else:
            place = place + np.array([right, down]) / (self._scale() * self._zoom)
        self._places[kind][index] = np.clip(place, -FAR, FAR)
        self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        self._closer(1.0015 ** event.angleDelta().y(), event.position())
        event.accept()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        self._stop()
        self._touch()
        self._screen()
        self._pressed, self._dragged = event.position(), False
        self._held = self._at(event.position())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        point = event.position()
        if self._pressed is not None:
            step = point - self._pressed
            if self._dragged or step.manhattanLength() > 5:
                self._dragged = self._free = True  # From here on, the view only moves by hand.
                self._pressed = point
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                if self._held is None:
                    self._push(step.x(), step.y())
                else:
                    self._carry(self._held, step.x(), step.y())
            return
        over = self._at(point)
        if over != self._over:
            self._over = over
            self._touch()
            self.setCursor(Qt.CursorShape.ArrowCursor if over is None else Qt.CursorShape.PointingHandCursor)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._pressed is None:
            return
        held, self._held, self._pressed = self._held, None, None
        self._touch()
        self.unsetCursor()
        if held is None:
            return
        path = self.notes[held].path
        if self._dragged:
            self.moved[self._kind][path] = [round(float(item), 4) for item in self._places[self._kind][held]]
            self.arranged.emit()
        else:
            self.note_chosen.emit(path)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if self._at(event.position()) is None:
            self.center()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        steps = {Qt.Key.Key_Left: (40, 0), Qt.Key.Key_Right: (-40, 0), Qt.Key.Key_Up: (0, 40), Qt.Key.Key_Down: (0, -40)}
        if event.key() in steps:
            self._stop()
            self._push(*steps[event.key()])
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self._closer(1.2)
        elif event.key() == Qt.Key.Key_Minus:
            self._closer(1 / 1.2)
        elif event.key() in (Qt.Key.Key_Home, Qt.Key.Key_0):
            self.center()
        else:
            super().keyPressEvent(event)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self._over = None
        self.update()
