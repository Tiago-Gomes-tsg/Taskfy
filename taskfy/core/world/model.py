"""What the globe shows: points that may move, and maps of a value over the whole Earth."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np


@dataclass
class Points:
    """One item of each list for each thing on the globe."""

    names: list[str]
    longitude: np.ndarray
    latitude: np.ndarray
    height: np.ndarray  # Kilometres.
    speed: np.ndarray  # Metres a second.
    heading: np.ndarray  # Degrees from the north.
    when: np.ndarray  # Seconds since 1970 of each position.
    size: np.ndarray  # From 0 to 1, how much it matters.
    kind: np.ndarray  # Number of the colour inside the layer.
    raw: list[dict]

    def __len__(self) -> int:
        return len(self.names)

    @classmethod
    def build(cls, rows: list[dict]) -> Points:
        def column(key: str, default: float = 0.0) -> np.ndarray:
            return np.array([row.get(key, default) for row in rows], dtype=float)

        return cls(
            [row["name"] for row in rows],
            column("lon"),
            column("lat"),
            column("height"),
            column("speed"),
            column("heading"),
            column("when"),
            column("size", 0.4),
            column("kind"),
            [row.get("raw", {}) for row in rows],
        )

    def keep(self, mask: np.ndarray) -> Points:
        chosen = np.flatnonzero(mask)
        arrays = (self.longitude, self.latitude, self.height, self.speed, self.heading, self.when, self.size, self.kind)
        return Points(
            [self.names[index] for index in chosen], *(item[mask] for item in arrays), [self.raw[i] for i in chosen]
        )

    @classmethod
    def join(cls, parts: list[Points]) -> Points:
        if not parts:
            return cls.build([])
        names = ("longitude", "latitude", "height", "speed", "heading", "when", "size", "kind")
        return cls(
            [name for part in parts for name in part.names],
            *(np.concatenate([getattr(part, name) for part in parts]) for name in names),
            [raw for part in parts for raw in part.raw],
        )


@dataclass
class Weather:
    """Values on a grid of one degree: rows from 90° to -90°, columns from 0° to 359° east."""

    temperature: np.ndarray  # Celsius.
    rain: np.ndarray  # Millimetres an hour.
    clouds: np.ndarray  # Percent.
    east: np.ndarray  # Metres a second.
    north: np.ndarray

    def at(self, longitude: float, latitude: float) -> dict[str, float]:
        row = min(180, max(0, round(90 - latitude)))
        column = round(longitude) % 360
        east, north = float(self.east[row, column]), float(self.north[row, column])
        return {
            "temperature": float(self.temperature[row, column]),
            "rain": float(self.rain[row, column]),
            "clouds": float(self.clouds[row, column]),
            "wind": float(np.hypot(east, north)) * 3.6,
            # Winds are named after where they come from.
            "from": float(np.degrees(np.arctan2(-east, -north)) % 360),
        }


@dataclass
class Snapshot:
    """The answer of one source."""

    data: object
    taken: float  # When the data is from, in seconds since 1970.
    problem: str = ""  # Why this is an old copy, when it is one.
    notes: list[str] = field(default_factory=list)
