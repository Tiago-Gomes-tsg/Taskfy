"""Turns numbers of the world into colours and lines for the globe."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from PySide6.QtGui import QImage

from taskfy.core.world.model import Points, Weather
from taskfy.ui.world.renderer import unit

EARTH_M = 6_371_000.0


@dataclass(frozen=True)
class Scale:
    """Colours of a map: values, and the colour and strength of each."""

    title: str
    unit: str
    stops: tuple[tuple[float, tuple[int, int, int], float], ...]

    def image(self, grid: np.ndarray) -> QImage:
        """Picture that starts at 180° west, as the shader reads it."""
        grid = np.roll(grid, 180, axis=1)
        values = [stop[0] for stop in self.stops]
        channels = [np.interp(grid, values, [stop[1][index] for stop in self.stops]) for index in range(3)]
        channels.append(np.interp(grid, values, [stop[2] * 255 for stop in self.stops]))
        pixels = np.ascontiguousarray(np.stack(channels, axis=-1).astype(np.uint8))
        rows, columns = grid.shape
        return QImage(pixels.tobytes(), columns, rows, columns * 4, QImage.Format.Format_RGBA8888).copy()


SCALES = {
    "temperature": Scale(
        "Temperatura", "°C",
        ((-40, (120, 70, 190), 0.82), (-20, (70, 90, 215), 0.82), (0, (55, 160, 235), 0.80), (12, (60, 190, 170), 0.78),
         (22, (215, 205, 95), 0.80), (32, (245, 125, 50), 0.84), (42, (215, 35, 50), 0.88)),
    ),
    "rain": Scale(
        "Chuva", "mm/h",
        ((0.05, (60, 140, 220), 0.0), (0.4, (60, 150, 235), 0.55), (2, (70, 215, 200), 0.72),
         (6, (250, 220, 90), 0.82), (15, (240, 80, 90), 0.92)),
    ),
    "clouds": Scale("Nuvens", "%", ((20, (170, 200, 220), 0.0), (60, (185, 210, 228), 0.34), (100, (225, 236, 245), 0.72))),
    "wind": Scale(
        "Vento", "km/h",
        ((5, (40, 90, 140), 0.0), (20, (50, 140, 170), 0.42), (45, (120, 205, 140), 0.60),
         (75, (245, 200, 90), 0.75), (110, (235, 80, 90), 0.88)),
    ),
    "aurora": Scale("Aurora", "% de chance", ((4, (60, 220, 140), 0.0), (20, (70, 235, 150), 0.55), (50, (210, 240, 110), 0.8), (90, (250, 90, 110), 0.92))),
}  # fmt: skip


def weather_image(weather: Weather, kind: str) -> QImage:
    grid = np.hypot(weather.east, weather.north) * 3.6 if kind == "wind" else getattr(weather, kind)
    return SCALES[kind].image(grid)


def wind_lines(weather: Weather, center: tuple[float, float], zoom: float) -> np.ndarray:
    """Paths of the wind, as pairs of points. The graphics chip moves a light along each one."""
    random = np.random.default_rng(7)
    count, steps = 2600, 26
    if zoom < 2.2:
        z = random.uniform(-0.98, 0.98, count)
        longitude, latitude = random.uniform(-180, 180, count), np.degrees(np.arcsin(z))
        reach = 0.011
    else:
        # From close, the same number of paths goes only to what is on screen.
        width = min(75.0, 95 / zoom)
        latitude = np.clip(center[1] + random.uniform(-width, width, count), -85, 85)
        longitude = center[0] + random.uniform(-width, width, count) / np.maximum(0.2, np.cos(np.radians(latitude)))
        reach = 0.011 * 2.2 / zoom
    path, speeds = np.empty((steps, count, 3)), np.empty((steps, count))
    for step in range(steps):
        x = longitude % 360
        column, row = np.floor(x).astype(int) % 360, np.clip(np.floor(90 - latitude).astype(int), 0, 179)
        dx, dy = x - np.floor(x), np.clip(90 - latitude - row, 0, 1)

        def sample(grid, column=column, row=row, dx=dx, dy=dy):
            after = (column + 1) % 360
            top = grid[row, column] * (1 - dx) + grid[row, after] * dx
            return top * (1 - dy) + (grid[row + 1, column] * (1 - dx) + grid[row + 1, after] * dx) * dy

        east, north = sample(weather.east), sample(weather.north)
        path[step], speeds[step] = unit(longitude, latitude, 1.004), np.hypot(east, north)
        # Weak winds still draw a short line, so calm places are not empty.
        gain = np.degrees(reach) * (0.25 + speeds[step] / 12) / np.maximum(speeds[step], 0.5)
        longitude = longitude + east * gain / np.maximum(0.15, np.cos(np.radians(latitude)))
        latitude = np.clip(latitude + north * gain, -89, 89)
    along = np.repeat(np.linspace(0, 1, steps)[:, None], count, axis=1)
    phase = np.repeat(random.random(count)[None], steps, axis=0)
    rows = np.concatenate([path, np.stack([along, phase, speeds], axis=-1)], axis=-1)
    return np.stack([rows[:-1], rows[1:]], axis=2).reshape(-1, 6).astype(np.float32)


def moving(points: Points, now: float, lift: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    """Where the points are now, going on as they were, and their motion each second."""
    start = unit(points.longitude, points.latitude)
    lon, lat, heading = (np.radians(item) for item in (points.longitude, points.latitude, points.heading))
    east = np.stack([-np.sin(lon), np.cos(lon), np.zeros_like(lon)], axis=-1)
    north = np.stack([-np.sin(lat) * np.cos(lon), -np.sin(lat) * np.sin(lon), np.cos(lat)], axis=-1)
    way = east * np.sin(heading)[:, None] + north * np.cos(heading)[:, None]
    rate = points.speed / EARTH_M
    angle = (rate * np.clip(now - points.when, 0, 900))[:, None]
    place = start * np.cos(angle) + way * np.sin(angle)
    motion = (way * np.cos(angle) - start * np.sin(angle)) * rate[:, None]
    # Planes fly low for a globe, so they are drawn a little higher than they are.
    radius = (lift + points.height * 0.0006)[:, None]
    return place * radius, motion * radius


def curve(start: tuple[float, float], end: tuple[float, float], rise: float = 0.06, steps: int = 64) -> np.ndarray:
    """The shortest way between two places, a little above the ground."""
    a, b = unit(*start), unit(*end)
    angle = float(np.arccos(np.clip(a @ b, -1, 1)))
    t = np.linspace(0, 1, steps)[:, None]
    line = a + (b - a) * t if angle < 1e-4 else (np.sin((1 - t) * angle) * a + np.sin(t * angle) * b) / np.sin(angle)
    return line * (1.004 + rise * min(1.0, angle) * np.sin(np.pi * t))


def strip(path: np.ndarray, color: tuple[float, float, float, float], fade: bool = False) -> np.ndarray:
    """Pairs of points of one line. With `fade`, the start is almost clear."""
    if len(path) < 2:
        return np.empty((0, 7), np.float32)
    tints = np.repeat(np.array([color]), len(path), axis=0)
    if fade:
        tints[:, 3] *= np.linspace(0.08, 1, len(path))
    rows = np.concatenate([path, tints], axis=1)
    return np.stack([rows[:-1], rows[1:]], axis=1).reshape(-1, 7).astype(np.float32)
