"""The globe on the page: turns with the mouse, moves the points and tells what was clicked."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QSizePolicy, QStyle, QWidget

from taskfy.core.world import sky
from taskfy.core.world.model import Points
from taskfy.core.world.sky import EARTH_KM, Orbits
from taskfy.ui import motion
from taskfy.ui.holo.ascii import cell_of
from taskfy.ui.themes import theme
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.world import paint
from taskfy.ui.world.atlas import atlas
from taskfy.ui.world.renderer import Eye, NoGraphicsError, Renderer, Scene, unit

logger = logging.getLogger(__name__)

FRAME_MS, CALM_MS, AWAY_MS = 33, 100, 125
REST_SECONDS = 90  # After this long out of sight, the graphics memory is given back.
MAX_ZOOM = 16.0
GLOW = QColor(110, 220, 255)
CHARACTER = 11  # Height of the characters of the hologram theme.


def tinted(red: int, green: int, blue: int, alpha: int = 255) -> QColor:
    """A blue of the globe, or the colour of the hologram theme with the same light."""
    if not theme.is_hologram():
        return QColor(red, green, blue, alpha)
    color = QColor(theme.color("primary"))
    part = 0.45 * red / 255  # The paler the blue, the paler the new colour.
    mixed = (round(value + (255 - value) * part) for value in (color.red(), color.green(), color.blue()))
    return QColor(*mixed, alpha)


@dataclass(frozen=True)
class Look:
    shape: int
    pixels: tuple[float, float]  # Smallest and biggest.
    colors: tuple[tuple[float, float, float], ...]


LOOKS = {
    "planes": Look(1, (8, 15), ((1.0, 0.86, 0.42), (0.60, 0.95, 0.55), (1.0, 0.30, 0.30))),
    "ships": Look(4, (9, 14), ((0.75, 0.84, 0.92), (0.95, 0.65, 0.95), (0.45, 0.90, 0.65), (1.0, 0.60, 0.40), (0.55, 0.75, 1.0))),
    "satellites": Look(3, (9, 17), ((0.80, 0.72, 1.0), (1.0, 1.0, 1.0))),
    "starlink": Look(0, (4.5, 4.5), ((0.70, 0.66, 0.95),)),
    "quakes": Look(2, (16, 58), ((1.0, 0.80, 0.35), (1.0, 0.52, 0.25), (1.0, 0.25, 0.28))),
    "events": Look(5, (9, 17), ((1.0, 0.50, 0.22), (1.0, 0.33, 0.45), (0.70, 0.60, 1.0), (0.75, 0.95, 1.0))),
    "launches": Look(6, (15, 15), ((0.98, 0.98, 1.0),)),
}  # fmt: skip
ORDER = ["events", "quakes", "ships", "launches", "starlink", "planes", "satellites"]
PICK_ORDER = ["launches", "satellites", "planes", "ships", "quakes", "events", "starlink"]


class Shown:
    """The things of one layer, with their places on the globe."""

    def __init__(self, data: Points | Orbits):
        self.data = data
        self.names = data.names
        self.place = np.empty((0, 3))
        self.motion = np.empty((0, 3))
        self.born = 0.0

    def settle(self, now: float) -> None:
        """Compute the exact places. Between two of these, everything goes straight ahead."""
        if isinstance(self.data, Orbits):
            here = sky.turn(self.data.positions(now), now) / EARTH_KM
            later = sky.turn(self.data.positions(now + 1), now + 1) / EARTH_KM
            # Some satellites go far beyond the eye of the camera.
            far = np.linalg.norm(here, axis=1, keepdims=True)
            shrink = np.where(far > 1.8, (1.8 + np.log1p(np.maximum(0, far - 1.8)) * 0.25) / far, 1.0)
            self.place, self.motion = here * shrink, (later - here) * shrink
        else:
            self.place, self.motion = paint.moving(self.data, now, 1.0025)
        self.born = now

    def at(self, now: float) -> np.ndarray:
        radius = np.linalg.norm(self.place, axis=1, keepdims=True)
        moved = self.place + self.motion * (now - self.born)
        return moved / np.maximum(np.linalg.norm(moved, axis=1, keepdims=True), 1e-9) * radius

    def key(self, index: int) -> object:
        return self.data.numbers[index] if isinstance(self.data, Orbits) else self.data.raw[index].get("id")

    def find(self, key: object) -> int | None:
        if key is None:
            return None
        if isinstance(self.data, Orbits):
            found = np.flatnonzero(self.data.numbers == key)
            return int(found[0]) if len(found) else None
        return next((index for index, raw in enumerate(self.data.raw) if raw.get("id") == key), None)


class GlobeView(QWidget):
    picked = Signal(str, int)
    ground_picked = Signal(float, float)
    moved = Signal()  # The eye stopped in another place.
    failed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(380, 320)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setAccessibleName("Globo. As setas giram, mais e menos aproximam.")
        self.eye = Eye()
        self.layers: dict[str, Shown] = {}
        self.spinning = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration) > 0
        self.following = False
        self.home: dict | None = None
        self.message = "Ligando o globo..."
        self.selected: tuple[str, object, int] | None = None  # Layer, key and place in the layer.
        self.pin: tuple[float, float] | None = None
        self.frame_ms = 0.0
        self._atlas = None
        self._renderer: Renderer | None = None
        self._broken = False
        self._weather = None
        self._field: QImage | None = None
        self._lines = np.empty((0, 7), np.float32)
        self._wind_for: tuple | None = None
        self._picture: QImage | None = None
        self._seen = self.eye  # Where the picture was seen from.
        self._hover: tuple[str, int] | None = None
        self._press: QPointF | None = None
        self._last: QPointF | None = None
        self._dragging = False
        self._speed = [0.0, 0.0]
        self._target: Eye | None = None
        self._idle_since = 0.0
        self._was_moving = False
        self._sun = (0.0, np.array([1.0, 0.0, 0.0]))
        self._clock = time.perf_counter()
        self._hover_at = 0.0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        self._rest = QTimer(self)
        self._rest.setSingleShot(True)
        self._rest.setInterval(REST_SECONDS * 1000)
        self._rest.timeout.connect(self.release)

    # Data

    def set_layer(self, key: str, data: Points | Orbits | None) -> None:
        if data is None:
            self.layers.pop(key, None)
        else:
            self.layers[key] = shown = Shown(data)
            self._send(key, shown)
        self._hover = None
        if self.selected and self.selected[0] == key:
            index = self.layers[key].find(self.selected[1]) if key in self.layers else None
            self.selected = (key, self.selected[1], index) if index is not None else None
            if index is None:
                self.set_lines([])
        self.update()

    def set_field(self, image: QImage | None) -> None:
        self._field = image
        if self._renderer and image is not None:
            self._renderer.set_field(image)

    def set_wind(self, weather) -> None:
        self._weather = weather
        self._wind_for = None

    def set_lines(self, parts: list[np.ndarray]) -> None:
        self._lines = np.concatenate(parts) if parts else np.empty((0, 7), np.float32)
        if self._renderer:
            self._renderer.set_lines(self._lines)

    def select(self, key: str, index: int) -> None:
        self.selected = (key, self.layers[key].key(index), index)
        self.pin = None

    def clear_selection(self) -> None:
        self.selected, self.pin, self.following = None, None, False
        self.set_lines([])

    def where(self, key: str, index: int) -> tuple[float, float]:
        x, y, z = self.layers[key].at(time.time())[index]
        return float(np.degrees(np.arctan2(y, x))), float(np.degrees(np.arctan2(z, np.hypot(x, y))))

    def fly_to(self, longitude: float, latitude: float, zoom: float | None = None) -> None:
        self._speed = [0.0, 0.0]
        self._idle_since = time.perf_counter()
        self._target = Eye(longitude, max(-85.0, min(85.0, latitude)), zoom or self.eye.zoom)

    def _send(self, key: str, shown: Shown) -> None:
        now = time.time()
        shown.settle(now)
        if not self._renderer:
            return
        look, data = LOOKS[key], shown.data
        count = len(data)
        if isinstance(data, Orbits):
            station = np.array([name.startswith(("ISS (ZARYA)", "CSS (TIANHE)")) for name in data.names], dtype=int)
            kind, size = (station, station * 1.0) if key == "satellites" else (np.zeros(count, int), np.zeros(count))
        else:
            kind, size = data.kind.astype(int), data.size
        colors = np.array(look.colors)[np.clip(kind, 0, len(look.colors) - 1)]
        pixels = (look.pixels[0] + (look.pixels[1] - look.pixels[0]) * size) * self._ratio()
        clear = np.full(count, 0.55 if key == "starlink" else 0.95)
        numbers = np.column_stack([shown.place, shown.motion, colors, clear, pixels, np.full(count, look.shape)])
        self._renderer.set_points(key, numbers, now)

    # Frames

    def _ratio(self) -> float:
        """Pixels drawn for each pixel of the page. Slow computers draw fewer of them."""
        ratio = self.devicePixelRatioF()
        room = max(1.0, self.width() * self.height() * ratio**2)
        return ratio * min(1.0, (1_700_000 / room) ** 0.5) * (0.6 if self.frame_ms > 30 else 1.0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._rest.stop()
        self._clock = time.perf_counter()
        self._timer.start(FRAME_MS)
        if not self._renderer and not self._broken:
            run_in_background(self, atlas, self._start, lambda error: self._fail(error))

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()
        self._rest.start()

    def _start(self, loaded) -> None:
        self._atlas = loaded
        if self._renderer or not self.isVisible():
            return
        try:
            self._renderer = Renderer(loaded.land, loaded.lights, loaded.coast, loaded.borders)
        except NoGraphicsError as exc:
            self._fail(str(exc))
            return
        self._wind_for = None
        if self._field is not None:
            self._renderer.set_field(self._field)
        self._renderer.set_lines(self._lines)
        for key, shown in self.layers.items():
            self._send(key, shown)

    def _fail(self, reason: str) -> None:
        logger.warning("O globo não pôde ser desenhado: %s", reason)
        self._broken = True
        self.message = "Este computador não conseguiu desenhar o globo."
        self._timer.stop()
        self.update()
        self.failed.emit()

    def release(self) -> None:
        if self._renderer:
            self._renderer.close()
            self._renderer = None
            self._picture = None

    def _tick(self) -> None:
        handle = self.window().windowHandle()
        if self.window().isMinimized() or (handle and not handle.isExposed()):
            self._timer.setInterval(1000)
            self._clock = time.perf_counter()
            return
        now = time.perf_counter()
        passed = min(0.1, now - self._clock)
        self._clock = now
        moving = self._advance(passed, now)
        if self._was_moving and not moving:
            self.moved.emit()
        self._was_moving = moving
        self._draw()
        self.update()
        lively = moving or (self.spinning and motion.on()) or self._weather is not None or "quakes" in self.layers
        pace = FRAME_MS if lively else CALM_MS
        if not self.window().isActiveWindow():
            pace = max(pace, AWAY_MS)
        # The globe never takes more than about a third of the time of the interface.
        self._timer.setInterval(int(max(pace, self.frame_ms * 3)))

    def _advance(self, passed: float, now: float) -> bool:
        """Move the eye. Returns whether the user, or a trip to a place, is moving it."""
        eye = self.eye
        if self.following and self.selected and not self._dragging:
            longitude, latitude = self.where(self.selected[0], self.selected[2])
            zoom = self._target.zoom if self._target else eye.zoom
            self._target = Eye(longitude, max(-85.0, min(85.0, latitude)), zoom)
        if self._target:
            goal, part = self._target, 1 - np.exp(-passed * 4.5)
            turn = (goal.longitude - eye.longitude + 180) % 360 - 180
            eye.longitude = (eye.longitude + turn * part + 180) % 360 - 180
            eye.latitude += (goal.latitude - eye.latitude) * part
            eye.zoom *= (goal.zoom / eye.zoom) ** part
            done = abs(turn) + abs(goal.latitude - eye.latitude) < 0.02 / eye.zoom
            if done and abs(goal.zoom / eye.zoom - 1) < 0.004:
                self._target = None
            return not self.following
        if self._dragging:
            self._idle_since = now
            return True
        if abs(self._speed[0]) + abs(self._speed[1]) > 0.5 / eye.zoom:
            self._turn(self._speed[0] * passed, self._speed[1] * passed)
            slow = float(np.exp(-passed * 3.2))
            self._speed = [self._speed[0] * slow, self._speed[1] * slow]
            self._idle_since = now
            return True
        if self.spinning and motion.on() and eye.zoom < 2 and not self.selected and not self.pin and now - self._idle_since > 4:
            eye.longitude = (eye.longitude + 2.4 * passed + 180) % 360 - 180
        return False

    def _turn(self, longitude: float, latitude: float) -> None:
        self.eye.longitude = (self.eye.longitude + longitude + 180) % 360 - 180
        self.eye.latitude = max(-85.0, min(85.0, self.eye.latitude + latitude))

    def _draw(self) -> None:
        if not self._renderer:
            return
        begin = time.perf_counter()
        now = time.time()
        for key, shown in self.layers.items():
            if now - shown.born > (5 if isinstance(shown.data, Orbits) else 30):
                self._send(key, shown)
        if now - self._sun[0] > 20:
            self._sun = (now, unit(*(np.array(value) for value in sky.sun_position(now))))
        if self._weather is not None:
            near = self.eye.zoom >= 2.2
            step = max(1.0, 24 / self.eye.zoom)
            spot = (round(self.eye.longitude / step), round(self.eye.latitude / step), round(np.log2(self.eye.zoom) * 2))
            wanted = spot if near else ("all",)
            if self._wind_for is None or (wanted != self._wind_for and not self._was_moving):
                center = (self.eye.longitude, self.eye.latitude)
                self._renderer.set_wind(paint.wind_lines(self._weather, center, self.eye.zoom))
                self._wind_for = wanted
        ratio = self._ratio()
        size = QSize(max(1, round(self.width() * ratio)), max(1, round(self.height() * ratio)))
        hologram = theme.is_hologram()
        scene = Scene(
            now,
            self._sun[1],
            paint=1.0 if self._field is not None else 0.0,
            wind=self._weather is not None,
            layers=[key for key in ORDER if key in self.layers],
            ink=QColor(theme.color("primary")).getRgbF()[:3] if hologram else None,
            cell=cell_of(max(7, round(CHARACTER * ratio))) if hologram else (1, 1),
        )
        if ready := self._renderer.draw(size, self.eye, scene):
            self._picture, self._seen = ready
        took = (time.perf_counter() - begin) * 1000
        self.frame_ms += (took - self.frame_ms) * 0.1

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        area = QRectF(self.rect())
        shape = QPainterPath()
        shape.addRoundedRect(area, 14, 14)
        painter.fillPath(shape, QColor(theme.color("bg")) if theme.is_hologram() else QColor(4, 9, 18))
        if self._picture is None:
            painter.setPen(tinted(170, 205, 225))
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)
            return
        painter.setClipPath(shape)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(area, self._picture)
        self._draw_names(painter)
        self._draw_marks(painter)
        self._draw_frame(painter)
        if self.hasFocus():
            painter.setClipping(False)
            painter.setPen(QPen(tinted(*GLOW.getRgb()), 2))
            painter.drawRoundedRect(area.adjusted(1, 1, -1, -1), 13, 13)

    def _text(self, painter: QPainter, x: float, y: float, text: str, color: QColor, size: int = 11, bold=False) -> None:
        font = QFont("Segoe UI")
        font.setPixelSize(size)
        font.setBold(bold)
        painter.setFont(font)
        painter.setPen(QColor(2, 8, 16, 210))
        painter.drawText(QPointF(x + 1, y + 1), text)
        painter.setPen(color)
        painter.drawText(QPointF(x, y), text)

    def _draw_names(self, painter: QPainter) -> None:
        world = self._atlas
        chosen = np.flatnonzero(world.label_zoom <= self._seen.zoom)
        if not len(chosen):
            return
        flat, seen = self._seen.project(world.label_places[chosen], self.width(), self.height())
        inside = seen & (flat[:, 0] > 0) & (flat[:, 0] < self.width()) & (flat[:, 1] > 12) & (flat[:, 1] < self.height())
        used: list[QRectF] = []
        for spot, index in zip(flat[inside], chosen[inside], strict=True):
            name, _zoom, city = world.labels[index]
            if self.home and name == self.home["name"]:
                continue
            width = len(name) * 6.2
            box = QRectF(spot[0] - (0 if city else width / 2), spot[1] - 9, width + 6, 14)
            if len(used) >= 45 or any(box.intersects(other) for other in used):
                continue
            used.append(box)
            if city:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(255, 215, 150, 220))
                painter.drawEllipse(QPointF(*spot), 1.8, 1.8)
                self._text(painter, spot[0] + 5, spot[1] + 4, name, QColor(235, 225, 205, 225))
            else:
                self._text(painter, box.x(), spot[1] + 3, name, tinted(150, 215, 240, 190), 12, True)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _spot(self, place: np.ndarray) -> QPointF | None:
        flat, seen = self._seen.project(place.reshape(1, 3), self.width(), self.height())
        return QPointF(*flat[0]) if seen[0] else None

    def _draw_marks(self, painter: QPainter) -> None:
        now = time.time()
        if self.home and (spot := self._spot(unit(self.home["lon"], self.home["lat"], np.array(1.002)))):
            painter.setPen(QPen(QColor(255, 255, 255, 230), 1.6))
            painter.drawEllipse(spot, 5, 5)
            painter.drawEllipse(spot, 1, 1)
            self._text(painter, spot.x() + 9, spot.y() + 4, self.home["name"], QColor(255, 255, 255, 235), 12, True)
        if self.pin and (spot := self._spot(unit(*self.pin, np.array(1.002)))):
            painter.setPen(QPen(tinted(*GLOW.getRgb()), 1.6))
            for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                painter.drawLine(QPointF(spot.x() + dx * 5, spot.y() + dy * 5), QPointF(spot.x() + dx * 12, spot.y() + dy * 12))
        if self.selected and (spot := self._spot(self.layers[self.selected[0]].at(now)[self.selected[2]])):
            reach = 13 + 2 * np.sin(now * 4)
            painter.setPen(QPen(QColor(255, 255, 255), 2))
            for dx, dy in ((1, 1), (1, -1), (-1, 1), (-1, -1)):
                corner = QPointF(spot.x() + dx * reach, spot.y() + dy * reach)
                painter.drawLine(corner, QPointF(corner.x() - dx * 6, corner.y()))
                painter.drawLine(corner, QPointF(corner.x(), corner.y() - dy * 6))
            name = self.layers[self.selected[0]].names[self.selected[2]]
            self._text(painter, spot.x() + 19, spot.y() + 4, name, QColor(255, 255, 255), 13, True)
        if self._hover and self._hover != (self.selected and (self.selected[0], self.selected[2])):
            key, index = self._hover
            if spot := self._spot(self.layers[key].at(now)[index]):
                self._text(painter, spot.x() + 12, spot.y() - 8, self.layers[key].names[index], QColor(255, 255, 255), 12, True)

    def _draw_frame(self, painter: QPainter) -> None:
        width, height = self.width(), self.height()
        painter.setPen(QPen(tinted(110, 220, 255, 120), 1.5))
        for x, y, dx, dy in ((14, 14, 1, 1), (width - 14, 14, -1, 1), (14, height - 14, 1, -1), (width - 14, height - 14, -1, -1)):
            painter.drawLine(QPointF(x, y), QPointF(x + dx * 18, y))
            painter.drawLine(QPointF(x, y), QPointF(x, y + dy * 18))
        latitude, longitude = self.eye.latitude, self.eye.longitude
        place = f"{abs(latitude):.1f}° {'N' if latitude >= 0 else 'S'}   {abs(longitude):.1f}° {'L' if longitude >= 0 else 'O'}"
        moment = time.strftime("%H:%M:%S", time.gmtime())
        self._text(painter, 22, 33, f"{moment} UTC", tinted(170, 230, 250), 12)
        self._text(painter, 22, height - 23, place.replace(".", ","), tinted(170, 230, 250), 12)

    # Mouse and keyboard

    def _degrees(self) -> float:
        """Degrees of the globe under each pixel."""
        return float(np.degrees(0.74 / self.eye.radius(self.width(), self.height())))

    def find(self, spot: QPointF) -> tuple[str, int] | None:
        """The thing under the mouse. The smaller layers win over the crowded ones."""
        best, now = None, time.time()
        for key in PICK_ORDER:
            shown = self.layers.get(key)
            if not shown or not len(shown.names):
                continue
            flat, seen = self.eye.project(shown.at(now), self.width(), self.height())
            distance = np.hypot(flat[:, 0] - spot.x(), flat[:, 1] - spot.y())
            distance[~seen] = 1e9
            index = int(np.argmin(distance))
            if distance[index] < 12 and (best is None or distance[index] < best[0] - 4):
                best = (float(distance[index]), key, index)
        return best[1:] if best else None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = self._last = event.position()
            self._target, self._speed = None, [0.0, 0.0]

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        spot, now = event.position(), time.perf_counter()
        if self._press is not None:
            if not self._dragging and (spot - self._press).manhattanLength() > QApplication.startDragDistance() // 2:
                self._dragging, self.following, self._hover = True, False, None
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self._last = spot
            if self._dragging:
                scale = self._degrees()
                turn = -(spot.x() - self._last.x()) * scale / max(0.3, np.cos(np.radians(self.eye.latitude)))
                rise = (spot.y() - self._last.y()) * scale
                self._turn(turn, rise)
                passed = max(0.008, now - self._idle_since)
                self._speed = [self._speed[0] * 0.6 + turn / passed * 0.4, self._speed[1] * 0.6 + rise / passed * 0.4]
                self._last, self._idle_since = spot, now
        elif now - self._hover_at > 0.05:
            self._hover_at = now
            self._hover = self.find(spot)
            self.setCursor(Qt.CursorShape.PointingHandCursor if self._hover else Qt.CursorShape.OpenHandCursor)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton or self._press is None:
            return
        self._press = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        if self._dragging:
            self._dragging = False
            # A hand that stopped before letting go does not throw the globe.
            if time.perf_counter() - self._idle_since > 0.09:
                self._speed = [0.0, 0.0]
            limit = 140 / self.eye.zoom
            self._speed = [max(-limit, min(limit, value)) for value in self._speed]
            return
        if found := self.find(event.position()):
            self.picked.emit(*found)
        elif ground := self.eye.ground(event.position().x(), event.position().y(), self.width(), self.height()):
            self.ground_picked.emit(*ground)

    def leaveEvent(self, _event) -> None:  # noqa: N802
        self._hover = None

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        ground = self.eye.ground(event.position().x(), event.position().y(), self.width(), self.height())
        if ground:
            self.fly_to(*ground, min(MAX_ZOOM, self.eye.zoom * 2.2))

    def wheelEvent(self, event) -> None:  # noqa: N802
        self.zoom_by(1.22 ** (event.angleDelta().y() / 120))
        event.accept()

    def zoom_by(self, factor: float) -> None:
        goal = self._target or Eye(self.eye.longitude, self.eye.latitude, self.eye.zoom)
        self._idle_since = time.perf_counter()
        self._target = Eye(goal.longitude, goal.latitude, max(0.75, min(MAX_ZOOM, goal.zoom * factor)))

    def keyPressEvent(self, event) -> None:  # noqa: N802
        step = 12 / self.eye.zoom
        turns = {
            Qt.Key.Key_Left: (-step, 0), Qt.Key.Key_Right: (step, 0), Qt.Key.Key_Up: (0, step), Qt.Key.Key_Down: (0, -step),
        }  # fmt: skip
        if event.key() in turns:
            self.following = False
            goal = self._target or self.eye
            dx, dy = turns[event.key()]
            self.fly_to(goal.longitude + dx, goal.latitude + dy, goal.zoom)
        elif event.key() in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(1.4)
        elif event.key() == Qt.Key.Key_Minus:
            self.zoom_by(1 / 1.4)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Space):
            self.ground_picked.emit(self.eye.longitude, self.eye.latitude)
        else:
            super().keyPressEvent(event)
