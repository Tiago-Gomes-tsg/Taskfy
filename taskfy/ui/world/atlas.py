"""The map of the world that comes with the program (Natural Earth, public domain)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from PySide6.QtGui import QImage

from taskfy.ui.world.land import FOLDER, gray
from taskfy.ui.world.renderer import unit


@dataclass
class Atlas:
    land: QImage
    lights: QImage
    coast: np.ndarray
    borders: np.ndarray
    countries: np.ndarray  # The number of the country of each point of the map.
    country_names: list[str]
    labels: list[tuple[str, float, bool]]  # Name, zoom from which it shows, and whether it is a city.
    label_places: np.ndarray
    label_zoom: np.ndarray

    def country(self, longitude: float, latitude: float) -> str:
        rows, columns = self.countries.shape
        row = min(rows - 1, max(0, int((90 - latitude) / 180 * rows)))
        number = int(self.countries[row, int((longitude + 180) / 360 * columns) % columns])
        return self.country_names[number - 1] if number else ""


@lru_cache(maxsize=1)
def atlas() -> Atlas:
    names = json.loads((FOLDER / "names.json").read_text(encoding="utf-8"))
    with np.load(FOLDER / "lines.npz") as lines:
        coast, borders = (unit(lines[key][:, 0] / 100, lines[key][:, 1] / 100, 1.0008) for key in ("coast", "borders"))

    # At night, the light of each city grows with its people.
    lights = np.zeros((512, 1024), np.float32)
    for _name, lon, lat, people in names["cities"]:
        x, y = int((lon + 180) / 360 * 1024) % 1024, min(510, max(1, int((90 - lat) / 180 * 512)))
        power = min(1.0, 0.25 + (people / 9000) ** 0.5)
        lights[y, x] = max(lights[y, x], power)
        if people > 1500:
            for dy, dx in ((0, 1), (1, 0), (0, -1), (-1, 0)):
                lights[y + dy, (x + dx) % 1024] = max(lights[y + dy, (x + dx) % 1024], power * 0.55)
    glow = QImage((lights * 255).astype(np.uint8).tobytes(), 1024, 512, 1024, QImage.Format.Format_Grayscale8)

    labels = [(name, 1.9 + rank * 0.45, False) for name, _lon, _lat, rank in names["countries"]]
    labels += [
        (name, 3.2 if people > 6000 else 4.5 if people > 2000 else 6.5 if people > 700 else 9.0, True)
        for name, _lon, _lat, people in names["cities"]
    ]
    places = np.array([item[1:3] for item in names["countries"] + names["cities"]], dtype=float)
    return Atlas(
        land=QImage(str(FOLDER / "land.png")).convertToFormat(QImage.Format.Format_Grayscale8),
        lights=glow.copy(),
        coast=coast.astype(np.float32),
        borders=borders.astype(np.float32),
        countries=gray("countries.png"),
        country_names=[item[0] for item in names["countries"]],
        labels=labels,
        label_places=unit(places[:, 0], places[:, 1]),
        label_zoom=np.array([item[1] for item in labels]),
    )
