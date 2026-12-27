"""Live data of the globe: when to ask each source, and the copies used without internet."""

from __future__ import annotations

import json
import os
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlencode

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.time_utils import local_today
from taskfy.integrations import forecast
from taskfy.integrations.world import client

if TYPE_CHECKING:
    from taskfy.core.world.model import Points, Snapshot

MINUTE, HOUR = 60, 3600
PLANE_LIFE = 12 * MINUTE  # A plane that nobody hears for longer leaves the globe.
SHIP_LIFE = 6 * HOUR
NORWAY_SECRET = "world_barentswatch"


@dataclass(frozen=True)
class Layer:
    key: str
    title: str
    source: str
    url: str
    every: int  # Seconds between two requests to the source.
    about: str
    on: bool = True


LAYERS = [
    Layer("planes", "Aviões", "adsb.fi", "https://adsb.fi", 6, "Posição enviada pelos próprios aviões. Vermelho é emergência."),
    Layer(
        "ships", "Navios", "Fintraffic (CC BY 4.0) e NOAA", "https://www.digitraffic.fi/en/marine-traffic/", 3 * MINUTE,
        "Ao vivo só no Mar Báltico. No resto do mundo, navios que informam o tempo a cada hora.",
    ),
    Layer("satellites", "Satélites", "CelesTrak", "https://celestrak.org", 3 * HOUR, "Estações espaciais e os satélites mais brilhantes."),
    Layer("starlink", "Starlink", "CelesTrak", "https://celestrak.org", 6 * HOUR, "Os milhares de satélites de internet da SpaceX.", False),
    Layer("quakes", "Terremotos", "USGS", "https://earthquake.usgs.gov", 5 * MINUTE, "Tremores de 2,5 ou mais nas últimas 24 horas."),
    Layer("events", "Incêndios, vulcões e tempestades", "NASA EONET", "https://eonet.gsfc.nasa.gov", HOUR, "Eventos que a NASA acompanha agora."),
    Layer("launches", "Próximos foguetes", "The Space Devs", "https://thespacedevs.com", HOUR, "De onde saem os próximos lançamentos."),
    Layer("weather", "Tempo", "NOAA GFS", "https://www.ncei.noaa.gov/products/weather-climate-models/global-forecast", HOUR, "Vento, temperatura, chuva e nuvens."),
    Layer("aurora", "Aurora", "NOAA SWPC", "https://www.swpc.noaa.gov/products/aurora-30-minute-forecast", 15 * MINUTE, "Chance de aurora."),
]  # fmt: skip
BY_KEY = {layer.key: layer for layer in LAYERS}


class WorldService:
    def __init__(self, settings: SettingsService, folder: Path, get: Callable[..., bytes] | None = None):
        self.settings = settings
        self.folder = folder
        self._site = get or (lambda *args: client.get(*args))
        self._norway: tuple[str, float] = ("", 0.0)
        self._files = threading.Lock()
        self._turns: dict[str, threading.Lock] = {}  # One request at a time for each thing.
        self._refused: dict[str, tuple[float, str]] = {}  # Until when each site is not asked again.

    @cached_property
    def sources(self):
        """Loaded on the first use: it brings numpy, which the start of the program does not need."""
        from taskfy.integrations.world import sources

        return sources

    def _get(self, *args) -> bytes:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError("O modo offline está ligado. Desligue em Configurações, Privacidade.")
        return self._site(*args)

    # Choices of the user

    def enabled(self, key: str) -> bool:
        return self.settings.get_bool(f"world.layer.{key}", BY_KEY[key].on)

    def enable(self, key: str, on: bool) -> None:
        self.settings.set_bool(f"world.layer.{key}", on)

    def home(self) -> dict | None:
        """The place the user chose, never guessed from the internet address."""
        with suppress(ValueError, KeyError, TypeError):
            place = json.loads(self.settings.get("world.home") or "")
            return {"name": str(place["name"]), "lon": float(place["lon"]), "lat": float(place["lat"])}
        return None

    def set_home(self, place: dict | None) -> None:
        self.settings.set("world.home", json.dumps({key: place[key] for key in ("name", "lon", "lat")}) if place else "")

    def find_places(self, name: str) -> list[dict]:
        if len(name.strip()) < 2:
            raise ValidationError("Escreva o nome da cidade.")
        return self.sources.places(self._get(self.sources.place_url(name)))

    def has_norway(self) -> bool:
        return bool(self.settings.get_secret(NORWAY_SECRET))

    def set_norway(self, client_id: str, secret: str) -> None:
        """Test the access to the ships of Norway, and keep it."""
        client_id, secret = client_id.strip(), secret.strip()
        if not client_id or not secret:
            raise ValidationError("Preencha os dois campos.")
        self._norway_token(client_id, secret)
        self.settings.set_secret(NORWAY_SECRET, json.dumps([client_id, secret]))
        self._refused.pop("ships-norway", None)

    def remove_norway(self) -> None:
        self._norway = ("", 0.0)
        self.settings.delete_secret(NORWAY_SECRET)
        self._refused.pop("ships-norway", None)
        with suppress(OSError):
            (self.folder / "ships-norway.dat").unlink()

    def forecast(self, place: dict) -> forecast.Forecast:
        """Today in one city, kept for an hour. A copy of another day is not today's weather."""
        name = f"forecast-{place['lat']:.1f}-{place['lon']:.1f}"
        data, _at, problem = self._fetch(name, forecast.url(place), HOUR)
        seen = forecast.read(data)
        if seen.day != local_today().isoformat() and not problem:
            data, _at, problem = self._fetch(name, forecast.url(place), 0)
            seen = forecast.read(data)
        if seen.day != local_today().isoformat() and problem:
            raise ValidationError(problem)
        return seen

    # Data. These run in a thread.

    def load(self, key: str) -> Snapshot:
        return {
            "ships": self._ships,
            "satellites": lambda: self._orbits("stations", "visual"),
            "starlink": lambda: self._orbits("starlink"),
            "quakes": lambda: self._simple("quakes", self.sources.QUAKES, lambda data, _at: self.sources.quakes(data)),
            "events": lambda: self._simple("events", self.sources.EVENTS, lambda data, at: (self.sources.events(data), at)),
            "launches": lambda: self._simple(
                "launches", self.sources.LAUNCHES, lambda data, at: (self.sources.launches(data, time.time()), at)
            ),
            "aurora": lambda: self._simple("aurora", self.sources.AURORA, lambda data, _at: self.sources.aurora(data)),
        }[key]()

    def planes(self, place: tuple[float, float] | None) -> Points:
        """Planes around a place, or the military ones of the whole world. The place goes out only to the degree."""
        place = (float(round(place[0])), float(round(place[1]))) if place else None
        url = self.sources.PLANES_NEAR.format(lon=place[0], lat=place[1]) if place else self.sources.PLANES_MILITARY
        return self.sources.planes(self._get(url), time.time())

    def route(self, callsign: str) -> dict | None:
        url = self.sources.route_url(callsign)
        if not url:
            return None
        try:
            return self.sources.route(self._get(url))
        except client.MissingError:
            return None

    def weather(self, hours: int = 0) -> Snapshot:
        """Forecast for `hours` from now."""
        with self._turn(f"weather-{hours}"):
            return self._weather(hours)

    def _weather(self, hours: int) -> Snapshot:
        now = time.time()
        target = now + hours * HOUR
        name = f"weather-{hours}"
        problem = ""
        data, valid = self._kept(name)
        # A forecast is good while its hour is the nearest one published.
        if data is None or abs(valid - target) > 1.6 * HOUR:
            try:
                self._check_refused(name)
                for back in range(4):
                    url, moment = self.sources.weather_run(target, now, back)
                    try:
                        fresh = self._get(url)
                        weather = self.sources.weather(fresh)
                        self._keep(name, fresh, moment)
                        return self.sources.Snapshot(weather, moment)
                    except client.MissingError:
                        continue
                raise ValidationError("A NOAA ainda não publicou esta previsão.")
            except TaskfyError as exc:
                self._refuse(name, exc)
                if data is None:
                    raise
                problem = str(exc)
        return self.sources.Snapshot(self.sources.weather(data), valid, problem)

    def _simple(self, key: str, url: str, read: Callable[[bytes, float], tuple[object, float]]) -> Snapshot:
        data, at, problem = self._fetch(key, url, BY_KEY[key].every)
        result, taken = read(data, at)
        return self.sources.Snapshot(result, taken, problem)

    def _orbits(self, *groups: str) -> Snapshot:
        found, taken, problem = [], [], ""
        for group in groups:
            # CelesTrak blocks who asks for the same list more than once every 2 hours.
            data, at, trouble = self._fetch(f"orbits-{group}", self.sources.SATELLITES + group, 3 * HOUR)
            found.append(self.sources.orbits(data))
            taken.append(at)
            problem = problem or trouble
        unique = self.sources.join_orbits(found)
        return self.sources.Snapshot(unique, min(taken), problem)

    def _ships(self) -> Snapshot:
        now = time.time()
        parts: list[Points] = []
        problems: list[str] = []
        notes: list[str] = []

        def attempt(name: str, load: Callable[[], Points]) -> None:
            try:
                points = load()
                points = points.keep((now - points.when < SHIP_LIFE) & (points.when < now + 600))
                parts.append(points)
                notes.append(f"{name}: {len(points)}")
            except TaskfyError as exc:
                problems.append(f"{name}: {exc}")

        def note(name: str, problem: str) -> None:
            if problem:
                problems.append(f"{name}: {problem}")

        def finland() -> Points:
            about: dict[int, dict] = {}
            with suppress(TaskfyError):  # Without the names, the ships still show.
                about = self.sources.ship_names(self._fetch("ship-names", self.sources.SHIPS_FINLAND_NAMES, 6 * HOUR)[0])
            data, _at, problem = self._fetch("ships-finland", self.sources.SHIPS_FINLAND, 2 * MINUTE)
            note("Mar Báltico", problem)
            return self.sources.ships_finland(data, about)[0]

        def noaa() -> Points:
            data, at, problem = self._fetch("ships-noaa", self.sources.SHIPS_WEATHER, 20 * MINUTE)
            note("Alto-mar", problem)
            return self.sources.ships_weather(data, at)

        attempt("Mar Báltico", finland)
        attempt("Alto-mar", noaa)
        if self.has_norway():
            attempt("Noruega", self._ships_norway)
        if not parts:
            raise ValidationError(problems[0])
        points = self.sources.Points.join(parts)
        taken = float(points.when.max()) if len(points) else now
        return self.sources.Snapshot(points, taken, " ".join(problems), notes)

    def _ships_norway(self) -> Points:
        def ask(url: str) -> bytes:
            value, until = self._norway
            if time.time() > until:
                value = self._norway_token(*json.loads(self.settings.get_secret(NORWAY_SECRET) or "[]"))
            return self._get(url, {"Authorization": f"Bearer {value}"})

        return self.sources.ships_norway(self._fetch("ships-norway", self.sources.SHIPS_NORWAY, 2 * MINUTE, ask)[0])

    def _norway_token(self, client_id: str, secret: str) -> str:
        fields = {"client_id": client_id, "client_secret": secret, "scope": "ais", "grant_type": "client_credentials"}
        value = self.sources.token(self._get(self.sources.SHIPS_NORWAY_LOGIN, None, urlencode(fields).encode()))
        self._norway = (value, time.time() + 45 * MINUTE)
        return value

    # Copies on disk

    def _turn(self, name: str) -> threading.Lock:
        with self._files:
            return self._turns.setdefault(name, threading.Lock())

    def _check_refused(self, name: str) -> None:
        until, message = self._refused.get(name, (0.0, ""))
        if time.time() < until:
            raise ValidationError(message)

    def _refuse(self, name: str, exc: TaskfyError) -> None:
        """A site that refuses is left alone for a while: CelesTrak blocks who insists."""
        if isinstance(exc, ValidationError) and self._refused.get(name, (0.0, ""))[0] < time.time():
            self._refused[name] = (time.time() + 15 * MINUTE, str(exc))

    def _fetch(
        self, name: str, url: str, every: float, ask: Callable[[str], bytes] | None = None
    ) -> tuple[bytes, float, str]:
        """The answer of a site, its time, and the problem when it is an old copy."""
        with self._turn(name):
            return self._fetch_alone(name, url, every, ask or self._get)

    def _fetch_alone(self, name: str, url: str, every: float, ask: Callable[[str], bytes]) -> tuple[bytes, float, str]:
        kept, at = self._kept(name)
        if kept is not None and 0 <= time.time() - at < every:
            return kept, at, ""
        try:
            self._check_refused(name)
            data = ask(url)
        except TaskfyError as exc:
            self._refuse(name, exc)
            if kept is None:
                raise
            return kept, at, str(exc)
        now = time.time()
        self._keep(name, data, now)
        return data, now, ""

    def _kept(self, name: str) -> tuple[bytes | None, float]:
        path = self.folder / f"{name}.dat"
        with suppress(OSError):
            return path.read_bytes(), path.stat().st_mtime
        return None, 0.0

    def _keep(self, name: str, data: bytes, moment: float) -> None:
        # A full disk must not stop the globe.
        with suppress(OSError), self._files:
            self.folder.mkdir(parents=True, exist_ok=True)
            part = self.folder / f"{name}.part"
            part.write_bytes(data)
            os.utime(part, (moment, moment))
            part.replace(self.folder / f"{name}.dat")
