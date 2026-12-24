"""Where the Sun and the satellites are, computed on this computer."""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

EARTH_KM = 6378.137
_FLATTENING = 1 / 298.257223563
_MU = 398600.4418
_J2 = 1.08262668e-3
_DAY = 86400.0


def _days_since_2000(when) -> np.ndarray:
    return (np.asarray(when, dtype=float) - 946728000.0) / _DAY


def sidereal_angle(when):
    """Rotation of the Earth, in radians, at a time in seconds since 1970."""
    return np.radians((280.46061837 + 360.98564736629 * _days_since_2000(when)) % 360)


def sun_direction(when) -> np.ndarray:
    """Unit vector to the Sun in the sky that does not turn with the Earth."""
    days = _days_since_2000(when)
    mean = np.radians((357.529 + 0.98560028 * days) % 360)
    longitude = np.radians((280.459 + 0.98564736 * days + 1.915 * np.sin(mean) + 0.020 * np.sin(2 * mean)) % 360)
    tilt = np.radians(23.439 - 0.00000036 * days)
    return np.stack([np.cos(longitude), np.cos(tilt) * np.sin(longitude), np.sin(tilt) * np.sin(longitude)], axis=-1)


def sun_position(when: float) -> tuple[float, float]:
    """Longitude and latitude of the place that has the Sun right above."""
    x, y, z = sun_direction(when)
    longitude = math.degrees(math.atan2(y, x) - sidereal_angle(when))
    return (longitude + 180) % 360 - 180, math.degrees(math.asin(z))


def sun_height(longitude: float, latitude: float, when: float) -> float:
    """Degrees of the Sun above the horizon. Negative at night."""
    sun_lon, sun_lat = (math.radians(value) for value in sun_position(when))
    lon, lat = math.radians(longitude), math.radians(latitude)
    sine = math.sin(lat) * math.sin(sun_lat) + math.cos(lat) * math.cos(sun_lat) * math.cos(lon - sun_lon)
    return math.degrees(math.asin(max(-1.0, min(1.0, sine))))


@dataclass
class Orbits:
    """Orbits from the public elements of CelesTrak. One item of each array for each satellite."""

    names: list[str]
    numbers: np.ndarray
    epoch: np.ndarray  # Seconds since 1970.
    motion: np.ndarray  # Radians a second.
    eccentricity: np.ndarray
    inclination: np.ndarray
    node: np.ndarray
    perigee: np.ndarray
    anomaly: np.ndarray
    drag: np.ndarray  # Change of the motion, in radians a second each second.

    def __len__(self) -> int:
        return len(self.names)

    def pick(self, index: int) -> Orbits:
        part = slice(index, index + 1)
        return Orbits(self.names[part], *(getattr(self, name)[part] for name in list(self.__dataclass_fields__)[1:]))

    def positions(self, when) -> np.ndarray:
        """Kilometres from the centre of the Earth, in the sky that does not turn.

        It follows the ellipse and the drift caused by the flattened Earth. With elements of the last days
        the error is some tens of kilometres, which does not show on a globe.
        """
        time = np.asarray(when, dtype=float) - self.epoch
        axis = (_MU / self.motion**2) ** (1 / 3)
        ratio = 1 - self.eccentricity**2
        pull = 1.5 * _J2 * (EARTH_KM / (axis * ratio)) ** 2 * self.motion
        cosine = np.cos(self.inclination)
        node = self.node - pull * cosine * time
        perigee = self.perigee + pull * (2 - 2.5 * np.sin(self.inclination) ** 2) * time
        mean = (self.anomaly + self.motion * time + 0.5 * self.drag * time**2) % (2 * np.pi)
        eccentric = mean + self.eccentricity * np.sin(mean)
        for _ in range(6):
            eccentric = eccentric - (eccentric - self.eccentricity * np.sin(eccentric) - mean) / (
                1 - self.eccentricity * np.cos(eccentric)
            )
        x = axis * (np.cos(eccentric) - self.eccentricity)
        y = axis * np.sqrt(ratio) * np.sin(eccentric)
        cos_p, sin_p, cos_n, sin_n = np.cos(perigee), np.sin(perigee), np.cos(node), np.sin(node)
        along, across = x * cos_p - y * sin_p, x * sin_p + y * cos_p
        return np.stack(
            [
                along * cos_n - across * cosine * sin_n,
                along * sin_n + across * cosine * cos_n,
                across * np.sin(self.inclination),
            ],
            axis=-1,
        )


def turn(positions: np.ndarray, when) -> np.ndarray:
    """From the still sky to the Earth that turns."""
    angle = sidereal_angle(when)
    cosine, sine = np.cos(angle), np.sin(angle)
    x, y, z = positions[..., 0], positions[..., 1], positions[..., 2]
    return np.stack([x * cosine + y * sine, y * cosine - x * sine, z], axis=-1)


def geographic(earth: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Longitude, latitude and height in kilometres of points in kilometres."""
    x, y, z = earth[..., 0], earth[..., 1], earth[..., 2]
    flat = np.hypot(x, y)
    square = _FLATTENING * (2 - _FLATTENING)
    latitude = np.arctan2(z, flat * (1 - square))
    for _ in range(3):
        normal = EARTH_KM / np.sqrt(1 - square * np.sin(latitude) ** 2)
        latitude = np.arctan2(z + square * normal * np.sin(latitude), flat)
    normal = EARTH_KM / np.sqrt(1 - square * np.sin(latitude) ** 2)
    height = np.hypot(flat, z + square * normal * np.sin(latitude)) - normal
    return np.degrees(np.arctan2(y, x)), np.degrees(latitude), height


def observer(longitude: float, latitude: float) -> tuple[np.ndarray, np.ndarray]:
    """Place on the ground in kilometres, and the direction straight up."""
    lon, lat = math.radians(longitude), math.radians(latitude)
    square = _FLATTENING * (2 - _FLATTENING)
    normal = EARTH_KM / math.sqrt(1 - square * math.sin(lat) ** 2)
    up = np.array([math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat)])
    return up * np.array([normal, normal, normal * (1 - square)]), up


@dataclass(frozen=True)
class Pass:
    start: float
    peak: float
    end: float
    height: float  # Degrees above the horizon at the best moment.
    comes_from: float  # Compass direction, in degrees.
    goes_to: float


def visible_passes(orbit: Orbits, longitude: float, latitude: float, start: float, hours: float = 120) -> list[Pass]:
    """When one satellite shines in a dark sky, at least 15° above the horizon at its best."""
    times = np.arange(start, start + hours * 3600, 15.0)
    sky = orbit.positions(times)
    ground, up = observer(longitude, latitude)
    ray = turn(sky, times) - ground
    distance = np.linalg.norm(ray, axis=1)
    height = np.degrees(np.arcsin(ray @ up / distance))
    sun = sun_direction(times)
    along = np.sum(sky * sun, axis=1)
    lit = (along > 0) | (np.linalg.norm(sky - along[:, None] * sun, axis=1) > EARTH_KM)
    dark = turn(sun, times) @ up < math.sin(math.radians(-6))
    seen = (height > 10) & lit & dark
    edges = np.flatnonzero(np.diff(np.r_[False, seen, False].astype(int)))
    east = np.array([-math.sin(math.radians(longitude)), math.cos(math.radians(longitude)), 0.0])
    north = np.cross(up, east)

    def compass(index: int) -> float:
        return math.degrees(math.atan2(ray[index] @ east, ray[index] @ north)) % 360

    passes = []
    for first, after in zip(edges[::2], edges[1::2], strict=True):
        last = after - 1
        best = first + int(np.argmax(height[first:after]))
        if height[best] >= 15 and last > first:
            passes.append(
                Pass(times[first], times[best], times[last], float(height[best]), compass(first), compass(last))
            )
    return passes


def sun_times(longitude: float, latitude: float, when: float) -> tuple[float | None, float | None]:
    """The next sunrise and the next sunset in the coming day. None where the Sun does not cross the horizon."""
    times = np.arange(when, when + _DAY + 300, 60.0)
    _, up = observer(longitude, latitude)
    above = turn(sun_direction(times), times) @ up > math.sin(math.radians(-0.833))
    change = np.diff(above.astype(int))
    rise, down = np.flatnonzero(change == 1), np.flatnonzero(change == -1)
    return (float(times[rise[0]]) if len(rise) else None, float(times[down[0]]) if len(down) else None)
