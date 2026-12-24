"""Make the map files of the globe in taskfy/resources/world from Natural Earth (public domain).

Usage: python packaging/build_world_map.py FOLDER
FOLDER holds these files of https://github.com/nvkelso/natural-earth-vector/tree/master/geojson:
ne_50m_land, ne_50m_admin_0_countries, ne_50m_admin_0_boundary_lines_land, ne_50m_populated_places.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QBrush, QColor, QImage, QPainter, QPainterPath

TARGET = Path(__file__).resolve().parents[1] / "taskfy" / "resources" / "world"
WIDTH, HEIGHT = 2048, 1024


def features(folder: Path, name: str) -> list[dict]:
    return json.loads((folder / f"{name}.json").read_text(encoding="utf-8"))["features"]


def polygons(geometry: dict) -> list[list]:
    return [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]


def outline(geometry: dict) -> QPainterPath:
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for rings in polygons(geometry):
        for ring in rings:
            points = [QPointF((x + 180) * WIDTH / 360, (90 - y) * HEIGHT / 180) for x, y, *_ in ring]
            path.addPolygon(points)
            path.closeSubpath()
    return path


def line_pairs(lines: list[list]) -> np.ndarray:
    """Pairs of points, ready to be drawn as separate lines, in hundredths of a degree."""
    pairs = []
    for line in lines:
        points = np.round(np.array([point[:2] for point in line]) * 100).astype(np.int16)
        points = points[np.r_[True, np.any(np.diff(points, axis=0) != 0, axis=1)]]
        # Lines along the edges of the flat map are not coast.
        edge = (np.abs(points[:, 0]) >= 17999) | (points[:, 1] <= -8999)
        keep = ~(edge[:-1] & edge[1:])
        pairs.append(np.stack([points[:-1], points[1:]], axis=1)[keep].reshape(-1, 2))
    return np.concatenate(pairs)


def main(folder: Path) -> None:
    TARGET.mkdir(parents=True, exist_ok=True)
    land = features(folder, "ne_50m_land")
    mask = QImage(WIDTH, HEIGHT, QImage.Format.Format_Grayscale8)
    mask.fill(0)
    painter = QPainter(mask)
    for feature in land:
        painter.fillPath(outline(feature["geometry"]), QBrush(Qt.GlobalColor.white))
    painter.end()
    mask.convertToFormat(QImage.Format.Format_Mono, Qt.ImageConversionFlag.ThresholdDither).save(str(TARGET / "land.png"))

    # Each country is painted in its own number, so a point of the map tells the country.
    countries = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
    countries.fill(0)
    painter = QPainter(countries)
    names = [""]
    for feature in features(folder, "ne_50m_admin_0_countries"):
        info = feature["properties"]
        names.append([info.get("NAME_PT") or info["NAME"], round(info["LABEL_X"], 2), round(info["LABEL_Y"], 2), info["LABELRANK"]])
        painter.fillPath(outline(feature["geometry"]), QBrush(QColor(0, 0, len(names) - 1)))
    painter.end()
    index = np.frombuffer(countries.constBits(), np.uint32).reshape(HEIGHT, WIDTH) & 0xFF
    gray = QImage(index.astype(np.uint8).tobytes(), WIDTH, HEIGHT, WIDTH, QImage.Format.Format_Grayscale8)
    gray.save(str(TARGET / "countries.png"))

    cities = []
    for feature in features(folder, "ne_50m_populated_places"):
        info = feature["properties"]
        x, y = feature["geometry"]["coordinates"][:2]
        cities.append([info.get("NAME_PT") or info["NAME"], round(x, 2), round(y, 2), max(0, info["POP_MAX"]) // 1000])
    cities.sort(key=lambda city: -city[3])
    (TARGET / "names.json").write_text(
        json.dumps({"countries": names[1:], "cities": cities}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )

    coast = line_pairs([ring for feature in land for rings in polygons(feature["geometry"]) for ring in rings])
    borders = []
    for feature in features(folder, "ne_50m_admin_0_boundary_lines_land"):
        geometry = feature["geometry"]
        borders += [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
    np.savez_compressed(TARGET / "lines.npz", coast=coast, borders=line_pairs(borders))


if __name__ == "__main__":
    main(Path(sys.argv[1]))
