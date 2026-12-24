"""What the page tells about each thing of the globe."""

from __future__ import annotations

import math
import re
import time
from datetime import datetime

import numpy as np

from taskfy.core.time_utils import format_day
from taskfy.core.world import sky
from taskfy.core.world.model import Points
from taskfy.integrations.world.sources import SHIP_KINDS

WINDS = ["norte", "nordeste", "leste", "sudeste", "sul", "sudoeste", "oeste", "noroeste"]
Lines = list[tuple[str, str]]


def number(value: float, digits: int = 0) -> str:
    """Number the way it is written in Brazil."""
    return f"{value:,.{digits}f}".replace(",", " ").replace(".", ",").replace(" ", ".")


def compass(degrees: float) -> str:
    return WINDS[round(degrees / 45) % 8]


def ago(moment: float, now: float | None = None) -> str:
    passed = max(0, (now or time.time()) - moment)
    if passed < 60:
        return "agora"
    if passed < 3600:
        return f"há {int(passed // 60)} min"
    if passed < 86400:
        return f"há {int(passed // 3600)} h"
    days = int(passed // 86400)
    return f"há {days} dia" + ("s" if days > 1 else "")


def clock(moment: float) -> str:
    """Day and hour of this computer, such as 'hoje, 18:30'."""
    local = datetime.fromtimestamp(moment)
    return f"{format_day(local.date())}, {local:%H:%M}"


def until(moment: float) -> str:
    left = moment - time.time()
    if left <= 0:
        return "agora"
    days, hours, minutes = int(left // 86400), int(left % 86400 // 3600), int(left % 3600 // 60)
    if days:
        return f"em {days} d {hours} h"
    return f"em {hours} h {minutes:02} min" if hours else f"em {minutes} min"


def spot(longitude: float, latitude: float) -> str:
    text = f"{abs(latitude):.2f}° {'N' if latitude >= 0 else 'S'}, {abs(longitude):.2f}° {'L' if longitude >= 0 else 'O'}"
    return text.replace(".", ",")


def distance(a: tuple[float, float], longitude, latitude) -> np.ndarray:
    """Kilometres over the ground from one place to others."""
    lon1, lat1, lon2, lat2 = (np.radians(value) for value in (a[0], a[1], longitude, latitude))
    half = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371 * np.arcsin(np.sqrt(np.clip(half, 0, 1)))


def direction(a: tuple[float, float], b: tuple[float, float]) -> float:
    lon1, lat1, lon2, lat2 = (math.radians(value) for value in (*a, *b))
    y = math.sin(lon2 - lon1) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(lon2 - lon1)
    return math.degrees(math.atan2(y, x)) % 360


def plane(points: Points, index: int, route: dict | None) -> tuple[str, Lines]:
    raw = points.raw[index]
    lines = []
    if route:
        if route["airline"]:
            lines.append(("Companhia", route["airline"]))
        lines.append(("De", f"{route['origin']['city']} ({route['origin']['code']})"))
        lines.append(("Para", f"{route['destination']['city']} ({route['destination']['code']})"))
    if raw["model"]:
        lines.append(("Modelo", raw["model"]))
    if raw["registration"]:
        lines.append(("Matrícula", raw["registration"]))
    lines.append(("Altitude", "No chão" if raw["ground"] else f"{number(points.height[index] * 1000)} m"))
    lines.append(("Velocidade", f"{number(points.speed[index] * 3.6)} km/h"))
    if points.speed[index] > 5:
        lines.append(("Rumo", compass(points.heading[index])))
    meaning = {"7500": "Sequestro", "7600": "Sem rádio", "7700": "Emergência"}.get(raw["squawk"])
    if meaning:
        lines.insert(0, ("Alerta", f"{meaning} (código {raw['squawk']})"))
    lines.append(("Ouvido", ago(points.when[index])))
    return "Avião militar" if raw["military"] else "Avião", lines


def ship(points: Points, index: int) -> tuple[str, Lines]:
    raw, lines = points.raw[index], []
    if raw["source"] == "NOAA":
        for title, key, unit, scale in (
            ("Vento", "wind", "km/h", 3.6), ("Ondas", "waves", "m", 1), ("Ar", "air", "°C", 1), ("Água", "water", "°C", 1),
        ):  # fmt: skip
            if raw[key] is not None:
                lines.append((title, f"{number(raw[key] * scale, 0 if scale > 1 else 1)} {unit}"))
        lines.append(("Identificação", "A NOAA esconde o nome do navio."))
    else:
        if kind := SHIP_KINDS.get(raw.get("type", 0) // 10):
            lines.append(("Tipo", kind))
        if raw.get("destination"):
            lines.append(("Destino", raw["destination"]))
        moving = points.speed[index] > 0.3
        lines.append(("Velocidade", f"{number(points.speed[index] * 3.6)} km/h" if moving else "Parado"))
        if moving:
            lines.append(("Rumo", compass(points.heading[index])))
        lines.append(("MMSI", str(raw["id"])))
    lines.append(("Posição", ago(points.when[index])))
    lines.append(("Fonte", raw["source"]))
    return "Navio", lines


def satellite(orbits: sky.Orbits, index: int) -> tuple[str, Lines]:
    now = time.time()
    one = orbits.pick(index)
    sky_place = one.positions(now)
    lon, lat, height = (float(value[0]) for value in sky.geographic(sky.turn(sky_place, now)))
    speed = float(np.linalg.norm(one.positions(now + 1) - sky_place))
    sun = sky.sun_direction(now)
    along = float(sky_place[0] @ sun)
    lit = along > 0 or np.linalg.norm(sky_place[0] - along * sun) > sky.EARTH_KM
    lines = [
        ("Altura", f"{number(height)} km"),
        ("Velocidade", f"{number(speed * 3600)} km/h"),
        ("Uma volta", f"{number(2 * math.pi / float(one.motion[0]) / 60)} min"),
        ("Acima de", spot(lon, lat)),
        ("Agora", "No sol" if lit else "Na sombra da Terra"),
        ("Número", str(int(one.numbers[0]))),
    ]
    return "Satélite", lines


def quake_place(text: str) -> str:
    """From '68 km ENE of Chignik, Alaska' to '68 km a leste-nordeste de Chignik, Alaska'."""
    match = re.fullmatch(r"(\d+) km ([NSEW]{1,3}) of (.+)", text)
    if not match:
        return text
    words = {"N": "norte", "S": "sul", "E": "leste", "W": "oeste", "NE": "nordeste", "NW": "noroeste", "SE": "sudeste", "SW": "sudoeste"}
    letters = match[2]
    way = words.get(letters) or f"{words.get(letters[0], '')}-{words.get(letters[1:], '')}"
    return f"{match[1]} km a {way} de {match[3]}"


def quake(points: Points, index: int) -> tuple[str, Lines]:
    raw = points.raw[index]
    lines = [
        ("Magnitude", number(raw["magnitude"], 1)),
        ("Lugar", quake_place(raw["place"])),
        ("Profundidade", f"{number(raw['depth'])} km"),
        ("Quando", f"{clock(points.when[index])} ({ago(points.when[index])})"),
    ]
    if raw["tsunami"]:
        lines.append(("Tsunami", "Há um aviso para esta região. Veja a página oficial."))
    return "Terremoto", lines


def event(points: Points, index: int) -> tuple[str, Lines]:
    raw = points.raw[index]
    lines = [("Visto", ago(points.when[index]))]
    if raw["size"]:
        unit = {"kts": "km/h", "acres": "hectares"}.get(raw["unit"], raw["unit"])
        scale = {"kts": 1.852, "acres": 0.4047}.get(raw["unit"], 1)
        lines.append(("Força do vento" if raw["unit"] == "kts" else "Tamanho", f"{number(raw['size'] * scale)} {unit}"))
    return raw["kind"], lines


def launch(points: Points, index: int) -> tuple[str, Lines]:
    raw = points.raw[index]
    lines = [
        ("Quando", clock(raw["launch"]) if raw["exact"] else f"{clock(raw['launch']).split(',')[0]}, hora a definir"),
        ("Falta", until(raw["launch"])),
        ("De", raw["place"]),
        ("Empresa", raw["company"]),
        ("Situação", "Confirmado" if raw["ready"] else "A confirmar"),
    ]
    return "Lançamento", [line for line in lines if line[1]]
