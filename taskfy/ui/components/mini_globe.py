"""A small globe for the first page. It is painted by the processor, because loading the graphics driver
would take a third of a second and 100 MB on every start."""

from __future__ import annotations

import time

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QPushButton, QSizePolicy, QStyle

from taskfy.ui import motion
from taskfy.ui.attention import watched
from taskfy.ui.themes import theme
from taskfy.ui.utils.worker import run_in_background

SMALLEST = 96
TILT = -14.0
FRAME_MS = 125  # It turns about one pixel in this time.


class _Sphere:
    """The numbers that stay the same while the globe turns."""

    def __init__(self, side: int, land, grid: tuple[int, int] | None = None):
        import numpy as np

        self.np, self.side, self.land = np, side, land
        self.grid = columns, rows = grid or (side, side)
        x, y = np.meshgrid((np.arange(columns) + 0.5) / columns * 2 - 1, 1 - (np.arange(rows) + 0.5) / rows * 2)
        square = x * x + y * y
        self.inside = square < 1
        x, y, z = x[self.inside], y[self.inside], np.sqrt(1 - square[self.inside])
        tilt = np.radians(TILT)
        up = y * np.cos(tilt) + z * np.sin(tilt)
        front = z * np.cos(tilt) - y * np.sin(tilt)
        self.latitude = np.degrees(np.arcsin(np.clip(up, -1, 1)))
        self.longitude = np.degrees(np.arctan2(x, front))
        step = 4.5
        row = (np.floor(self.latitude / step) + 0.5) * step
        self.row = np.clip(((90 - row) / 180 * land.shape[0]).astype(int), 0, land.shape[0] - 1)
        self.count = np.maximum(1, np.floor(360 * np.cos(np.radians(row)) / step))
        self.above = (self.latitude - row) / step
        self.rim = (1 - z) ** 3
        self.soft = np.clip((1 - np.sqrt(square[self.inside])) * side / 2, 0, 1)
        self.sine, self.cosine = np.sin(np.radians(self.latitude)), np.cos(np.radians(self.latitude))

    def characters(self, longitude: float, sun: tuple[float, float], cell: tuple[int, int]) -> QImage:
        """The globe of the hologram theme. The grid has one place for each character."""
        from taskfy.ui.holo import ascii

        np = self.np
        column = (((self.longitude + longitude) / 360 + 0.5) % 1 * self.land.shape[1]).astype(int)
        line = np.clip(((90 - self.latitude) / 180 * self.land.shape[0]).astype(int), 0, self.land.shape[0] - 1)
        ground = self.land[line, column]
        turn = np.radians(self.longitude + longitude - sun[0])
        height = np.radians(sun[1])
        day = np.clip((self.sine * np.sin(height) + self.cosine * np.cos(height) * np.cos(turn)) * 3 + 0.5, 0, 1)
        light = np.zeros((self.grid[1], self.grid[0]), np.float32)
        light[self.inside] = np.where(ground > 0.4, 0.42 + 0.50 * day, 0.10 + 0.07 * day) + self.rim * 0.55
        ink = np.empty((*light.shape, 3), np.float32)
        ink[:] = ascii.rgb(theme.color("primary"))
        # Night on land has the gold of the city lights.
        night = np.zeros(light.shape, bool)
        night[self.inside] = (ground > 0.4) & (day < 0.3)
        ink[night] = ascii.rgb(theme.color("secondary"))
        return ascii.compose(light, ink, cell)

    def picture(self, longitude: float, sun: tuple[float, float]) -> QImage:
        np = self.np
        place = (self.longitude + longitude) / 360 + 0.5
        cell = place * self.count
        middle = np.floor(cell) + 0.5
        column = ((middle / self.count) % 1 * self.land.shape[1]).astype(int)
        away = np.hypot(cell - middle, self.above)
        dots = np.clip((0.40 - away) * 6, 0, 1) * self.land[self.row, column]
        sun_lat = np.radians(sun[1])
        turn = np.radians(self.longitude + longitude - sun[0])
        day = np.clip((self.sine * np.sin(sun_lat) + self.cosine * np.cos(sun_lat) * np.cos(turn)) * 4 + 0.5, 0, 1)
        pixels = np.zeros((self.side, self.side, 4), np.uint8)
        colors = np.empty((len(day), 4), np.float32)
        for index, (night, light, dot_night, dot_light, glow) in enumerate(
            ((4, 8, 22, 75, 70), (12, 38, 80, 215, 200), (26, 64, 128, 250, 255))
        ):
            colors[:, index] = (
                night + (light - night) * day + dots * (dot_night + (dot_light - dot_night) * day) + self.rim * glow
            )
        colors[:, 3] = 255
        pixels[self.inside] = np.minimum(colors, 255) * self.soft[:, None]
        return QImage(pixels.tobytes(), self.side, self.side, self.side * 4, QImage.Format.Format_RGBA8888_Premultiplied).copy()


def _load_land():
    from taskfy.ui.world.land import land_mask

    return land_mask()


class MiniGlobe(QPushButton):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self.setMinimumHeight(0)
        self.setMaximumHeight(224)
        self.setAccessibleName("Abrir o Mundo")
        self.setToolTip("Abrir o Mundo")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.animated = self.spinning = self.style().styleHint(QStyle.StyleHint.SH_Widget_Animation_Duration) > 0
        self.longitude = -50.0
        self._land = None
        self._sphere: _Sphere | None = None
        self._picture: QImage | None = None
        self._sun = (0.0, (0.0, 0.0))
        self._clock = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(SMALLEST, 0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._clock = time.perf_counter()
        if self._land is None:
            # The window appears first.
            QTimer.singleShot(1200, self, lambda: run_in_background(self, _load_land, self._start))
        else:
            self._timer.start(FRAME_MS)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self._picture = None  # Another theme draws it in another way.
            if self._land is not None and self.isVisible():
                self._timer.start(FRAME_MS)

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def _start(self, land) -> None:
        self._land = land
        if self.isVisible():
            self._timer.start(FRAME_MS)

    def _side(self) -> int:
        return min(self.width(), self.height()) - 18

    def _tick(self) -> None:
        side, window = self._side(), self.window()
        handle = window.windowHandle()
        if side < SMALLEST - 18 or window.isMinimized() or (handle and not handle.isExposed()) or not watched(self):
            self._timer.setInterval(1000)
            self._clock = time.perf_counter()
            return
        now = time.perf_counter()
        spinning = self.spinning and motion.on()
        if spinning:
            self.longitude = (self.longitude + min(0.5, now - self._clock) * 5 + 180) % 360 - 180
        self._clock = now
        if time.time() - self._sun[0] > 60:
            from taskfy.core.world.sky import sun_position

            self._sun = (time.time(), sun_position(time.time()))
        if theme.is_hologram():
            from taskfy.ui.holo.ascii import cell_of

            ratio = self.devicePixelRatioF()
            cell = cell_of(round(8 * ratio))
            side = round(side * ratio)
            grid = side // cell[0], side // cell[1]
            if not self._sphere or self._sphere.grid != grid:
                self._sphere = _Sphere(side, self._land, grid)
            self._picture = self._sphere.characters(self.longitude, self._sun[1], cell)
            self._picture.setDevicePixelRatio(ratio)
        else:
            side = min(180, round(side * self.devicePixelRatioF()))  # Enough for something this small.
            if not self._sphere or self._sphere.grid != (side, side):
                self._sphere = _Sphere(side, self._land)
            self._picture = self._sphere.picture(self.longitude, self._sun[1])
        self.update()
        self._timer.setInterval((FRAME_MS if window.isActiveWindow() else 400) if spinning else 60_000)

    def paintEvent(self, _event) -> None:  # noqa: N802
        side = self._side()
        if self._picture is None or side < SMALLEST - 18:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        center = QPointF(self.width() / 2, self.height() / 2)
        lit = self.underMouse() or self.hasFocus()
        glow = QColor(theme.color("primary")) if theme.is_hologram() else QColor(60, 190, 255)
        halo = QRadialGradient(center, side / 2 + 9)
        glow.setAlpha((150 if lit else 95) if not theme.is_hologram() else (110 if lit else 45))
        halo.setColorAt(0.86, glow)
        glow.setAlpha(0)
        halo.setColorAt(1.0, glow)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(center, side / 2 + 9, side / 2 + 9)
        if theme.is_hologram():
            painter.setBrush(QColor(theme.color("bg")))
            painter.drawEllipse(center, side / 2, side / 2)
            size = self._picture.deviceIndependentSize()
            place = QPointF(round(center.x() - size.width() / 2), round(center.y() - size.height() / 2))
            painter.drawImage(place, self._picture)
        else:
            painter.drawImage(QRectF(center.x() - side / 2, center.y() - side / 2, side, side), self._picture)
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.color("primary")) if theme.is_hologram() else QColor(110, 220, 255), 2))
            painter.drawEllipse(center, side / 2 + 5, side / 2 + 5)
