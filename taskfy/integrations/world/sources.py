"""The free sources of the globe: their addresses, and how to read what they answer."""

from __future__ import annotations

import csv
import io
import json
import math
import re
from collections.abc import Callable
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from functools import wraps
from urllib.parse import quote, urlencode

import numpy as np

from taskfy.core.errors import ValidationError
from taskfy.core.world.model import Points, Snapshot, Weather
from taskfy.core.world.sky import Orbits
from taskfy.integrations.world import grib

__all__ = ["Points", "Snapshot"]  # Also used through this module.

PLANES_NEAR = "https://opendata.adsb.fi/api/v3/lat/{lat:.1f}/lon/{lon:.1f}/dist/250"
PLANES_MILITARY = "https://opendata.adsb.fi/api/v2/mil"
ROUTE = "https://api.adsbdb.com/v0/callsign/"
SHIPS_FINLAND = "https://meri.digitraffic.fi/api/ais/v1/locations"
SHIPS_FINLAND_NAMES = "https://meri.digitraffic.fi/api/ais/v1/vessels"
SHIPS_WEATHER = "https://www.ndbc.noaa.gov/ship_obs.php?uom=M&time=2"
SHIPS_NORWAY = "https://live.ais.barentswatch.no/v1/latest/combined"
SHIPS_NORWAY_LOGIN = "https://id.barentswatch.no/connect/token"
SATELLITES = "https://celestrak.org/NORAD/elements/gp.php?FORMAT=csv&GROUP="
QUAKES = "https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson"
EVENTS = "https://eonet.gsfc.nasa.gov/api/v3/events?status=open&limit=500"
LAUNCHES = "https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=20&hide_recent_previous=true"
AURORA = "https://services.swpc.noaa.gov/json/ovation_aurora_latest.json"
PLACES = "https://geocoding-api.open-meteo.com/v1/search?count=6&language=pt&name="
WEATHER = "https://nomads.ncep.noaa.gov/cgi-bin/filter_gfs_1p00.pl?"

# Busy places of the sky, looked at in turn. Each one covers 460 km around it.
AIR_HUBS = [
    (-46.6, -23.5), (-43.2, -20.5), (-48.0, -15.8), (-35.5, -8.5), (-51.5, -29.0), (-38.5, -12.9), (-60.0, -3.1),
    (-48.5, -1.4), (-58.5, -34.6), (-70.7, -33.4), (-77.0, -12.0), (-74.1, 4.7), (-79.5, 9.0), (-99.1, 19.4),
    (-80.3, 26.5), (-84.4, 33.6), (-74.5, 40.6), (-87.7, 41.9), (-97.0, 32.8), (-104.7, 39.8), (-118.2, 34.0),
    (-122.3, 40.5), (-122.8, 48.0), (-79.5, 44.5), (-0.5, 51.5), (2.5, 47.5), (-4.0, 40.0), (-9.0, 39.0),
    (8.5, 50.0), (12.5, 42.5), (12.5, 55.5), (20.5, 52.0), (24.5, 60.5), (28.9, 41.0), (23.7, 37.9), (31.4, 30.1),
    (3.4, 6.6), (28.2, -26.1), (36.9, -1.3), (39.2, 21.7), (54.5, 25.0), (77.1, 28.6), (72.9, 19.1), (77.7, 13.0),
    (100.7, 13.9), (103.9, 1.4), (106.7, -6.1), (114.0, 22.4), (121.4, 31.2), (116.5, 40.0), (127.0, 37.4),
    (139.7, 35.6), (135.0, 34.5), (121.0, 14.6), (151.2, -33.9), (145.0, -37.8), (153.1, -27.4), (174.8, -37.0),
]  # fmt: skip


def careful(read: Callable) -> Callable:
    """A site that changes its format becomes a message, not a crash."""

    @wraps(read)
    def safe(*args):
        try:
            return read(*args)
        except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
            raise ValidationError("O site respondeu de um jeito que o Taskfy não entende.") from exc

    return safe


def seconds(text: str) -> float:
    moment = datetime.fromisoformat(text)
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).timestamp()


def _number(value: object, default: float = 0.0) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return number if math.isfinite(number) else default


# Planes


@careful
def planes(data: bytes, now: float) -> Points:
    answer = json.loads(data)
    rows = []
    for item in answer.get("ac") or answer.get("aircraft") or []:
        if "lat" not in item or "lon" not in item:
            continue
        military = bool(int(_number(item.get("dbFlags"))) & 1)
        distress = item.get("squawk") in {"7500", "7600", "7700"}
        on_ground = item.get("alt_baro") == "ground"
        feet = 0.0 if on_ground else _number(item.get("alt_baro"), _number(item.get("alt_geom")))
        rows.append(
            {
                "name": str(item.get("flight") or "").strip() or str(item.get("r") or item.get("hex", "")).upper(),
                "lon": _number(item["lon"]),
                "lat": _number(item["lat"]),
                "height": max(0.0, feet) * 0.0003048,
                "speed": _number(item.get("gs")) * 0.514444,
                "heading": _number(item.get("track"), _number(item.get("true_heading"))),
                "when": now - _number(item.get("seen_pos")),
                "size": 1.0 if distress else 0.6 if military else 0.45,
                "kind": 2 if distress else 1 if military else 0,
                "raw": {
                    "id": item.get("hex", ""),
                    "callsign": str(item.get("flight") or "").strip(),
                    "registration": item.get("r", ""),
                    "model": item.get("desc") or item.get("t", ""),
                    "squawk": item.get("squawk", ""),
                    "ground": on_ground,
                    "military": military,
                },
            }
        )
    return Points.build(rows)


@careful
def route(data: bytes) -> dict | None:
    """Where a flight leaves from and goes to."""
    found = json.loads(data)["response"]
    if not isinstance(found, dict) or not found.get("flightroute"):
        return None
    found = found["flightroute"]

    def airport(item: dict) -> dict:
        return {
            "code": item["iata_code"],
            "city": item["municipality"],
            "lon": float(item["longitude"]),
            "lat": float(item["latitude"]),
        }

    return {
        "airline": (found.get("airline") or {}).get("name", ""),
        "origin": airport(found["origin"]),
        "destination": airport(found["destination"]),
    }


# Ships

SHIP_KINDS = {3: "Pesca, reboque ou serviço", 4: "Alta velocidade", 5: "Apoio", 6: "Passageiros", 7: "Carga", 8: "Tanque"}


def _ship_color(code: float) -> int:
    return {6: 1, 7: 2, 8: 3}.get(int(code) // 10, 0)


@careful
def ships_finland(data: bytes, names: dict[int, dict]) -> tuple[Points, float]:
    answer = json.loads(data)
    rows = []
    for item in answer["features"]:
        info = item["properties"]
        about = names.get(item["mmsi"], {})
        course = _number(info.get("cog"))
        speed = _number(info.get("sog"))
        rows.append(
            {
                "name": about.get("name") or f"Navio {item['mmsi']}",
                "lon": item["geometry"]["coordinates"][0],
                "lat": item["geometry"]["coordinates"][1],
                # 102.3 and 360 mean that the ship does not say.
                "speed": speed * 0.514444 if speed < 102 else 0.0,
                "heading": course if course < 360 else 0.0,
                "when": _number(info.get("timestampExternal")) / 1000,
                "size": 0.5,
                "kind": _ship_color(about.get("type", 0)),
                "raw": {"id": item["mmsi"], "source": "Fintraffic", **about},
            }
        )
    return Points.build(rows), seconds(answer["dataUpdatedTime"])


@careful
def ship_names(data: bytes) -> dict[int, dict]:
    return {
        item["mmsi"]: {
            "name": (item.get("name") or "").strip(),
            "type": int(_number(item.get("shipType"))),
            "destination": (item.get("destination") or "").strip(),
            "callsign": (item.get("callSign") or "").strip(),
        }
        for item in json.loads(data)
    }


@careful
def ships_norway(data: bytes) -> Points:
    rows = []
    for item in json.loads(data):
        if item.get("latitude") is None or item.get("longitude") is None:
            continue
        rows.append(
            {
                "name": (item.get("name") or "").strip() or f"Navio {item['mmsi']}",
                "lon": _number(item["longitude"]),
                "lat": _number(item["latitude"]),
                "speed": _number(item.get("speedOverGround")) * 0.514444,
                "heading": _number(item.get("courseOverGround")) % 360,
                "when": seconds(item["msgtime"]),
                "size": 0.5,
                "kind": _ship_color(_number(item.get("shipType"))),
                "raw": {
                    "id": item["mmsi"],
                    "source": "BarentsWatch",
                    "type": int(_number(item.get("shipType"))),
                    "destination": (item.get("destination") or "").strip(),
                },
            }
        )
    return Points.build(rows)


MOST_REPORT = 4_000_000


@careful
def ships_weather(data: bytes, now: float) -> Points:
    """Ships anywhere that report the weather. The report hides the name and rounds the place to 0.1°."""
    text = data.decode("utf-8", "replace")
    if "Ship Observations Report" not in text:
        raise ValueError("another page")
    rows, seen = [], set()
    for line in re.findall(r"<span[^<>]*>\s{0,20}(SHIP\s[^<]{0,400})</span>", text[:MOST_REPORT]):
        parts = line.split()
        if len(parts) < 15:
            continue
        hour, lat, lon = int(parts[1]), float(parts[2]), float(parts[3])
        if (lat, lon) in seen:
            continue
        seen.add((lat, lon))
        moment = datetime.fromtimestamp(now, UTC).replace(hour=hour, minute=0, second=0, microsecond=0)
        if moment.timestamp() > now + 600:
            moment -= timedelta(days=1)

        def value(index: int, parts: list[str] = parts) -> float | None:
            return None if parts[index] == "-" else float(parts[index])

        raw = {"source": "NOAA", "wind": value(5), "waves": value(7), "air": value(11), "water": value(12)}
        rows.append(
            {
                "name": "Navio em alto-mar", "lon": lon, "lat": lat, "when": moment.timestamp(),
                "size": 0.5, "kind": 4, "raw": raw,
            }  # fmt: skip
        )
    return Points.build(rows)


# Sky


@careful
def orbits(data: bytes) -> Orbits:
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"))))
    if not rows or "MEAN_MOTION" not in rows[0]:
        raise ValueError("no satellites")
    turn = 2 * math.pi / 86400

    def column(name: str, scale: float = 1.0) -> np.ndarray:
        return np.array([float(row[name]) for row in rows]) * scale

    degree = math.pi / 180
    return Orbits(
        [row["OBJECT_NAME"].strip() for row in rows],
        column("NORAD_CAT_ID").astype(int),
        np.array([seconds(row["EPOCH"]) for row in rows]),
        column("MEAN_MOTION", turn),
        column("ECCENTRICITY"),
        column("INCLINATION", degree),
        column("RA_OF_ASC_NODE", degree),
        column("ARG_OF_PERICENTER", degree),
        column("MEAN_ANOMALY", degree),
        # The elements bring half of the change.
        column("MEAN_MOTION_DOT", 2 * turn / 86400),
    )


def join_orbits(parts: list[Orbits]) -> Orbits:
    """One list without repeated satellites."""
    names = [name for part in parts for name in part.names]
    fields = list(Orbits.__dataclass_fields__)[1:]
    values = [np.concatenate([getattr(part, name) for part in parts]) for name in fields]
    first = np.sort(np.unique(values[0], return_index=True)[1])
    return Orbits([names[index] for index in first], *(value[first] for value in values))


@careful
def launches(data: bytes, now: float) -> Points:
    rows = []
    for item in json.loads(data)["results"]:
        pad = item.get("pad") or {}
        when = seconds(item["net"])
        if pad.get("latitude") is None or when < now - 3600:
            continue
        rows.append(
            {
                "name": item["name"],
                "lon": float(pad["longitude"]),
                "lat": float(pad["latitude"]),
                "when": now,
                "size": 0.8,
                "raw": {
                    "id": item["id"],
                    "launch": when,
                    "exact": (item.get("net_precision") or {}).get("abbrev") in {"SEC", "MIN", "HR"},
                    "place": (pad.get("location") or {}).get("name", ""),
                    "company": (item.get("launch_service_provider") or {}).get("name", ""),
                    "ready": (item.get("status") or {}).get("abbrev") == "Go",
                },
            }
        )
    return Points.build(rows)


# Earth


@careful
def quakes(data: bytes) -> tuple[Points, float]:
    answer = json.loads(data)
    rows = []
    for item in answer["features"]:
        info = item["properties"]
        magnitude = _number(info.get("mag"))
        lon, lat, depth = item["geometry"]["coordinates"]
        rows.append(
            {
                "name": f"Tremor {magnitude:.1f}".replace(".", ","),
                "lon": lon,
                "lat": lat,
                "when": info["time"] / 1000,
                "size": min(1.0, max(0.25, (magnitude - 1.5) / 5)),
                "kind": 2 if magnitude >= 6 else 1 if magnitude >= 4.5 else 0,
                "raw": {
                    "id": item["id"], "place": info.get("place") or "", "depth": _number(depth),
                    "magnitude": magnitude, "tsunami": bool(info.get("tsunami")), "url": info.get("url", ""),
                },
            }  # fmt: skip
        )
    return Points.build(rows), answer["metadata"]["generated"] / 1000


EVENT_KINDS = {
    "wildfires": (0, "Incêndio"),
    "volcanoes": (1, "Vulcão"),
    "severeStorms": (2, "Tempestade"),
    "seaLakeIce": (3, "Iceberg"),
    "floods": (2, "Enchente"),
    "landslides": (1, "Deslizamento"),
    "dustHaze": (1, "Poeira"),
    "snow": (3, "Neve"),
    "drought": (0, "Seca"),
    "tempExtremes": (0, "Temperatura extrema"),
    "waterColor": (3, "Cor da água"),
    "manmade": (1, "Causado por pessoas"),
    "earthquakes": (1, "Terremoto"),
}


@careful
def events(data: bytes) -> Points:
    rows = []
    for item in json.loads(data)["events"]:
        places = [place for place in item["geometry"] if place["type"] == "Point"]
        if not places:
            continue
        last = places[-1]
        kind, name = EVENT_KINDS.get(item["categories"][0]["id"], (1, "Evento"))
        rows.append(
            {
                "name": item["title"],
                "lon": last["coordinates"][0],
                "lat": last["coordinates"][1],
                "when": seconds(last["date"]),
                "size": 0.8 if kind in (1, 2) else 0.45,
                "kind": kind,
                "raw": {
                    "id": item["id"], "kind": name, "size": last.get("magnitudeValue"),
                    "unit": last.get("magnitudeUnit") or "", "path": [place["coordinates"][:2] for place in places],
                    "url": (item.get("sources") or [{}])[0].get("url", ""),
                },
            }  # fmt: skip
        )
    return Points.build(rows)


# Maps


def weather_run(target: float, now: float, back: int) -> tuple[str, float]:
    """Address of the forecast for `target`, from the run published `back` turns ago, and its exact time."""
    # The model runs every 6 hours, and each run takes about 4 hours to be published.
    run = (int(now - 3.7 * 3600) // 21600 - back) * 21600
    ahead = max(3, round((target - run) / 10800) * 3)
    day = datetime.fromtimestamp(run, UTC)
    options = {"dir": f"/gfs.{day:%Y%m%d}/{day:%H}/atmos", "file": f"gfs.t{day:%H}z.pgrb2.1p00.f{ahead:03}"}
    options |= {f"var_{name}": "on" for name in ("UGRD", "VGRD", "TMP", "PRATE", "TCDC")}
    options |= {
        f"lev_{name}": "on" for name in ("10_m_above_ground", "2_m_above_ground", "surface", "entire_atmosphere")
    }
    return WEATHER + urlencode(options), run + ahead * 3600.0


@careful
def weather(data: bytes) -> Weather:
    found = {}
    for item in grib.read(data):
        # The temperature of the surface comes before the one of the air, at 2 metres.
        if item.instant and item.values.shape == (181, 360):
            found[item.code] = item.values
    return Weather(
        temperature=found[0, 0] - 273.15,
        rain=found[1, 7] * 3600,
        clouds=found[6, 1],
        east=found[2, 2],
        north=found[2, 3],
    )


@careful
def aurora(data: bytes) -> tuple[np.ndarray, float]:
    answer = json.loads(data)
    grid = np.zeros((181, 360), np.float32)
    points = np.array(answer["coordinates"])
    grid[90 - points[:, 1], points[:, 0] % 360] = points[:, 2]
    # Weak values cover half of the world and mean nothing to see.
    return grid, seconds(answer["Forecast Time"])


@careful
def places(data: bytes) -> list[dict]:
    found = []
    for item in json.loads(data).get("results", []):
        area = ", ".join(part for part in (item.get("admin1"), item.get("country")) if part)
        found.append({"name": item["name"], "area": area, "lon": item["longitude"], "lat": item["latitude"]})
    return found


def place_url(name: str) -> str:
    return PLACES + quote(name.strip()[:80])


def route_url(callsign: str) -> str | None:
    """Only airline flights have a route, such as GLO1234."""
    return ROUTE + callsign if re.fullmatch(r"[A-Z]{3}[0-9][0-9A-Z]{0,4}", callsign) else None


def token(data: bytes) -> str:
    with suppress(ValueError, KeyError, TypeError):
        return str(json.loads(data)["access_token"])
    raise ValidationError("A BarentsWatch não aceitou o acesso.")
