"""The weather of one city today, from Open-Meteo: free for personal use, without a key.

celular/src/resumo.js reads the same answer on the phone.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass

from taskfy.core.errors import ValidationError

# The place goes rounded to about 10 km, enough for a forecast and not for an address.
ADDRESS = (
    "https://api.open-meteo.com/v1/forecast?latitude={lat:.1f}&longitude={lon:.1f}&current=temperature_2m"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"
    "&timezone=auto&forecast_days=1"
)


@dataclass(frozen=True, slots=True)
class Forecast:
    day: str  # In the time of the city, as 2026-12-24.
    now: int
    high: int
    low: int
    rain: int  # Chance in percent.
    code: int  # Of the World Meteorological Organization.


def url(place: dict) -> str:
    return ADDRESS.format(lat=place["lat"], lon=place["lon"])


def read(data: bytes) -> Forecast:
    try:
        answer = json.loads(data)
        day = {name: values[0] for name, values in answer["daily"].items()}
        return Forecast(
            str(day["time"]),
            _whole(answer["current"]["temperature_2m"]),
            _whole(day["temperature_2m_max"]),
            _whole(day["temperature_2m_min"]),
            _whole(day["precipitation_probability_max"] or 0),
            int(day["weather_code"]),
        )
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as exc:
        raise ValidationError("O site da previsão respondeu de um jeito que o Taskfy não entende.") from exc


def _whole(value: float) -> int:
    return math.floor(float(value) + 0.5)  # Halves go up, as on the phone.
