from __future__ import annotations

import base64
import json
import os
import struct
import time
import zlib
from calendar import timegm

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import QEventLoop, QSize, QTimer
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.world import sky
from taskfy.core.world.model import Points, Snapshot, Weather
from taskfy.integrations.world import client, grib, sources
from taskfy.link.http import Request
from taskfy.ui.windows.main_window import MainWindow
from taskfy.ui.world import details, paint
from taskfy.ui.world.atlas import atlas
from taskfy.ui.world.renderer import Eye, NoGraphicsError, Renderer, Scene, unit
from taskfy.ui.world_remote import WorldAnswers

# Air temperature over the middle of Brazil, cut by NOAA from the GFS of 2026-12-23 18:00 (public domain).
REAL_MAP = (
    "eNpzD/J0YmBgYGIAA2YhICHKyMAOFGFkZH/FIw4SYARiD2YQYydIERsDBhCFYob/QNB48nCD4MPFDAYNM6Y1CAtdYGDgd3IAYQegAiUW"
    "iA4mhgSoyWzpYP5/uFmsEIvcnuyMAElwg+1kA8ozpbAv/8ymb5/mdWn6o9/eZ3QuLG2VmTVh4QdLtTnHpjm1u6ataa7uSyycp3SplJOB"
    "w+uUpovqkZJWvo+HjY6x3fHevujhjENrQ1kfVApuYAiZsmhqMJekysLHP4p513lP/eC73PRZzuXzM6XFmzdKak81WDNVqNjjRcmPeT17"
    "meZFxxfpLjUQL3QTal9oHdO9sWx9qs+0S1ZmLjveeRwtT3stFVQl/8hnS7fBopDrQkfivSUd1Lc8mKb75EZfvud2nSfnigQmquiwzama"
    "sIytRzxrfmBXoc05rwP/ZaN+xXJNddV+OmHaJW1BzwcdxVJHbaYKW009U3ns577SX3dive5n6rLOMi2pqnaJKGFS79izpDTz0Ne70XXn"
    "777dy3bn2t3dRzO91myc23RN9/jFPeavuQ0KeO4Kq8yRS3tf+2Hv8wM3RSt+OrdtONJWkCN/NXfJ9ilu0y9y8LNLHDYs3Lhyw+KiYwnT"
    "L6WKrMypU+58c2/d1neLJlz8Jr/0w72Y4vbA0wezN3zpEj+fudnwotuhGxntnI+YZwb5fFxtcPlY2qUaubruB5Vyih+45/gwdfS//Hcg"
    "9d+Kx4eOKC4quLT4+q4bApk3tA6fqTJfWnD7lnR2Nrdt5s4vizxbZ8nGv3qorhT4S5TtgGkcR2n6lrQlJ2fv5k4/4/Ju8mWjj1OsJjm0"
    "eyyU+qjkFXKqPeCs5UKFJ1PWC2pFWXdOrV57xWDq1Q0+GgvXSmsZbema+isjhW0i43rhdacmVy1weZlrM3uClcK5pH6f9N6YZUfOTA/8"
    "lePEyrJq2jWvp1OVTqW/fnJi3aW65hmaT+yfbVm1JJmtmCcy2yM38L7RU7bVop2Z+QvMzc3NAbUfR1g="
)
NOW = timegm((2026, 12, 24, 3, 0, 0))
ISS = (
    "OBJECT_NAME,OBJECT_ID,EPOCH,MEAN_MOTION,ECCENTRICITY,INCLINATION,RA_OF_ASC_NODE,ARG_OF_PERICENTER,"
    "MEAN_ANOMALY,EPHEMERIS_TYPE,CLASSIFICATION_TYPE,NORAD_CAT_ID,ELEMENT_SET_NO,REV_AT_EPOCH,BSTAR,"
    "MEAN_MOTION_DOT,MEAN_MOTION_DDOT\n"
    "ISS (ZARYA),1998-067A,2026-12-23T15:20:44.780352,15.49966089,.0006743,51.6328,82.4039,159.3593,200.7669,"
    "0,U,25544,999,60112,.0001,.00005,0\n"
)


def grib_file(values: np.ndarray, code: tuple[int, int], template: int = 0) -> bytes:
    """A map packed by the test: plain numbers, or differences in groups of two sizes, as NOAA packs them."""
    rows, columns = values.shape
    whole = np.round((values - values.min()) * 10).astype(int).ravel()
    grid = bytearray(72)
    grid[30:38] = struct.pack(">II", columns, rows)
    product = bytearray(34)
    product[9], product[10] = code
    info = struct.pack(">IHfHHB", len(whole), template, float(values.min()) * 10, 0, 1, 16) + b"\0"
    if template == 0:
        packed = whole.astype(">u2").tobytes()
    else:
        steps = np.diff(whole, 2, prepend=[0, 0])
        steps[:2] = 0
        lowest = int(steps.min())
        steps -= lowest
        steps[:2] = 0
        lengths = [40] * (len(steps) // 40 - 1)
        lengths.append(len(steps) - sum(lengths))
        parts = np.split(steps, np.cumsum(lengths)[:-1])
        references = [int(part.min()) for part in parts]
        widths = [int(part.max() - part.min()).bit_length() for part in parts]
        bits = "".join(f"{item:016b}" for item in references) + "".join(f"{item:08b}" for item in widths)
        numbers = "".join(
            f"{item - reference:0{width}b}" if width else ""
            for part, reference, width in zip(parts, references, widths, strict=True)
            for item in part
        )
        numbers += "0" * (-len(numbers) % 8)
        packed = struct.pack(">HHH", whole[0], whole[1], abs(lowest) | (0x8000 if lowest < 0 else 0))
        packed += int(bits + numbers, 2).to_bytes((len(bits) + len(numbers)) // 8, "big")
        info += struct.pack(">BBIIIBBIBIB", 1, 0, 0, 0, len(parts), 0, 8, 40, 1, lengths[-1], 0) + bytes([2, 2])
    sections = [(3, bytes(grid[5:])), (4, bytes(product[5:])), (5, info), (6, b"\xff"), (7, packed)]
    body = b"".join(struct.pack(">IB", len(data) + 5, number) + data for number, data in sections)
    return b"GRIB\0\0\0\x02" + struct.pack(">Q", len(body) + 20) + body + b"7777"


def test_a_real_map_of_noaa_is_read():
    field = grib.read(zlib.decompress(base64.b64decode("".join(REAL_MAP))))[0]
    assert field.code == (0, 0) and field.instant and field.values.shape == (21, 21)
    celsius = field.values - 273.15
    assert celsius.min() > 5 and celsius.max() < 42
    # The rows come from the south in this file, and the reader puts the north first.
    assert celsius[0].mean() == pytest.approx(25.351, abs=0.01)


@pytest.mark.parametrize("template", [0, 3])
def test_both_ways_of_packing_give_the_values_back(template):
    y, x = np.mgrid[0:30, 0:50]
    values = np.round(np.sin(x / 9) * 12 + np.cos(y / 7) * 9, 1)
    field = grib.read(grib_file(values, (2, 2), template))[0]
    assert np.abs(field.values - values).max() < 0.051


@pytest.mark.parametrize("cut", [0.3, 0.6, 0.95])
def test_a_broken_map_becomes_a_message(cut):
    data = grib_file(np.random.default_rng(1).random((30, 50)) * 40, (0, 0), 3)
    with pytest.raises(ValidationError):
        grib.read(data[: int(len(data) * cut)])
    with pytest.raises(ValidationError):
        grib.read(b"<html>Forbidden</html>")


def test_the_sun_and_the_station_are_where_they_should_be():
    # Values of wheretheiss.at at 1798082564, with elements of twelve hours before.
    lon, lat = sky.sun_position(1798082564)
    assert (lon, lat) == (pytest.approx(129.158, abs=0.1), pytest.approx(-23.418, abs=0.1))
    station = sources.orbits(ISS.encode())
    lon, lat, height = sky.geographic(sky.turn(station.positions(1798082564), 1798082564))
    assert (lon[0], lat[0]) == (pytest.approx(-138.066, abs=0.6), pytest.approx(-50.769, abs=0.6))
    assert height[0] == pytest.approx(436, abs=20)


def test_passes_happen_in_the_dark_and_day_and_night_are_told():
    station = sources.orbits(ISS.encode())
    passes = sky.visible_passes(station, -46.6, -23.5, NOW)
    assert passes
    for item in passes:
        assert item.start <= item.peak <= item.end and 15 <= item.height <= 90
        assert sky.sun_height(-46.6, -23.5, item.peak) < -5.5
    rise, down = sky.sun_times(-46.6, -23.5, NOW)
    assert time.gmtime(rise).tm_hour == 8 and time.gmtime(down).tm_hour == 21
    assert sky.sun_times(0, -85, NOW) == (None, None)  # Summer at the South Pole.


def plane(**changes) -> dict:
    return {
        "hex": "e480d1", "flight": "TAM8016 ", "r": "PR-MHP", "t": "A320", "desc": "AIRBUS A-320", "alt_baro": 34000,
        "gs": 432.4, "track": 90, "squawk": "3531", "lat": 0.0, "lon": 10.0, "seen_pos": 2, **changes,
    }  # fmt: skip


def test_planes_are_read_and_go_on_flying():
    data = json.dumps({"ac": [plane(), plane(hex="a", alt_baro="ground", dbFlags=1), plane(hex="b", squawk="7700"), {"hex": "c"}]})
    points = sources.planes(data.encode(), NOW)
    assert points.names == ["TAM8016"] * 3
    assert list(points.kind) == [0, 1, 2]
    assert points.height[0] == pytest.approx(10.36, abs=0.01) and points.height[1] == 0
    place, motion = paint.moving(points, NOW + 58)
    # 432 knots to the east for a minute is 13.3 km, or 0.12 degrees over the equator.
    assert np.degrees(np.arctan2(place[0, 1], place[0, 0])) == pytest.approx(10.12, abs=0.002)
    assert motion[0] @ unit(100, 0) > 0
    title, lines = details.plane(points, 2, None)
    assert title == "Avião" and lines[0][0] == "Alerta"
    assert ("Altitude", "No chão") in details.plane(points, 1, None)[1]


def test_only_airline_flights_ask_for_a_route():
    assert sources.route_url("GLO1234").endswith("/GLO1234")
    assert sources.route_url("PRMHP") is None and sources.route_url("../../x") is None
    assert sources.route(b'{"response":"unknown callsign"}') is None


def test_ships_of_the_high_seas_come_from_a_table():
    line = "SHIP     {hour}  {lat}  -74.8  180  10.3     -   0.5   3.0  985.6     -   8.1     -     -   1.9    8     -"
    page = "<title>NDBC - Ship Observations Report</title>" + "".join(
        f"<span>{line.format(hour=hour, lat=lat)}</span>" for hour, lat in (("03", 18.5), ("23", 20.0), ("03", 18.5))
    )
    points = sources.ships_weather(page.encode(), NOW + 60)
    assert list(points.latitude) == [18.5, 20.0]
    assert points.when[0] == NOW and points.when[1] == NOW - 4 * 3600  # 23 h was yesterday.
    assert points.raw[0]["wind"] == 10.3 and points.raw[0]["waves"] == 0.5
    with pytest.raises(ValidationError):
        sources.ships_weather(b"<html>maintenance</html>", NOW)


def test_a_site_that_changes_its_answer_becomes_a_message():
    for read in (sources.quakes, sources.events, sources.aurora, sources.orbits, sources.places):
        for answer in (b"", b"[]", b"<html>", b'{"features":[{}],"events":[{}],"results":[{}]}'):
            with pytest.raises(ValidationError):
                read(answer)


def test_the_address_of_the_forecast():
    url, moment = sources.weather_run(NOW, NOW, 0)
    # At 3 h the run of 0 h is not published yet, so the one of 18 h is used.
    assert "gfs.20261223%2F18%2Fatmos" in url and "f009" in url and moment == NOW
    url, moment = sources.weather_run(NOW + 24 * 3600, NOW, 1)
    assert "%2F12%2F" in url and "f039" in url and moment == NOW + 24 * 3600


def test_texts_are_in_portuguese():
    assert details.quake_place("68 km ENE of Chignik, Alaska") == "68 km a leste-nordeste de Chignik, Alaska"
    assert details.quake_place("South of Fiji") == "South of Fiji"
    assert details.number(1234567.891, 1) == "1.234.567,9" and details.compass(350) == "norte"
    assert details.distance((-46.6, -23.5), -43.2, -22.9) == pytest.approx(353, abs=8)
    assert details.direction((0, 0), (10, 0)) == pytest.approx(90)


def test_the_map_knows_the_countries():
    world = atlas()
    assert world.country(-47.9, -15.8) == "Brasil" and world.country(2.3, 47) == "França"
    assert world.country(-30, 0) == "" and world.country(180, 0) == ""


def test_what_is_under_the_mouse_is_what_was_drawn():
    for eye in (Eye(-46, -20, 1), Eye(170, 60, 6)):
        flat, seen = eye.project(unit(np.array([eye.longitude + 5]), np.array([eye.latitude - 4])), 800, 600)
        assert seen[0]
        lon, lat = eye.ground(*flat[0], 800, 600)
        assert (lon + 180) % 360 == pytest.approx((eye.longitude + 185) % 360, abs=1e-6)
        assert lat == pytest.approx(eye.latitude - 4, abs=1e-6)
        assert not eye.project(-eye.matrix()[2:], 800, 600)[1][0]
    assert Eye().ground(1, 1, 800, 600) is None


def calm_weather() -> Weather:
    grid = np.zeros((181, 360), np.float32)
    return Weather(grid + 25, grid + 1, grid + 100, grid + 10, grid)


def test_the_wind_flows_to_where_it_blows():
    lines = paint.wind_lines(calm_weather(), (0, 0), 1)
    start, end = unit_lon(lines[0::2]), unit_lon(lines[1::2])
    assert np.all((end - start + 540) % 360 - 180 > 0)
    assert calm_weather().at(-46, -23)["from"] == pytest.approx(270)  # It comes from the west.


def unit_lon(rows: np.ndarray) -> np.ndarray:
    return np.degrees(np.arctan2(rows[:, 1], rows[:, 0]))


def test_the_picture_starts_at_the_other_side_of_the_world():
    grid = np.full((181, 360), -40.0)
    grid[:, :90] = 42.0  # From 0 to 90 degrees east it is hot.
    image = paint.SCALES["temperature"].image(grid)
    assert image.pixelColor(190, 90).red() > 200 > image.pixelColor(10, 90).red()


# Copies without internet


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


QUAKES = json.dumps(
    {
        "metadata": {"generated": NOW * 1000},
        "features": [
            {
                "id": "us1",
                "properties": {"mag": 6.1, "place": "10 km S of Lima, Peru", "time": NOW * 1000, "url": "https://x"},
                "geometry": {"coordinates": [-77.0, -12.1, 30.0]},
            }
        ],
    }
).encode()


def test_without_internet_the_last_copy_is_used_and_says_so(services):
    world, asked = services.world_service, []

    def site(url, *_args):
        asked.append(url)
        if len(asked) > 1:
            raise client.OfflineError("Sem conexão com o site.")
        return QUAKES

    world._get = site
    assert world.load("quakes").problem == ""
    assert world.load("quakes").problem == "" and len(asked) == 1  # Recent enough to not ask again.
    copy = world.folder / "quakes.dat"
    os.utime(copy, (NOW, NOW))
    old = world.load("quakes")
    assert old.problem == "Sem conexão com o site." and old.data.names == ["Tremor 6,1"] and old.taken == NOW


def test_a_site_that_refuses_is_not_asked_again_at_once(services):
    world, asked = services.world_service, []

    def site(url, *_args):
        asked.append(url)
        raise ValidationError("O site recusou o acesso.")

    world._get = site
    for _ in range(3):
        with pytest.raises(ValidationError, match="recusou"):
            world.load("starlink")
    assert len(asked) == 1


def test_old_ships_say_that_the_site_did_not_answer(services):
    world = services.world_service
    seen = time.time() - 7200  # Old enough to ask again, recent enough to show.
    line = f"SHIP     {time.gmtime(seen).tm_hour:02}  18.5  -74.8  180  10.3     -   0.5   3.0  985.6     -   8.1     -     -   1.9    8     -"
    page = f"<title>NDBC - Ship Observations Report</title><span>{line}</span>"
    world._keep("ships-noaa", page.encode(), seen)
    shot = world.load("ships")  # The tests have no internet.
    assert len(shot.data) == 1 and "Alto-mar: Sem conexão" in shot.problem and "Mar Báltico: " in shot.problem


def test_without_internet_and_without_a_copy_there_is_an_error(services):
    for key in ("quakes", "ships", "satellites", "aurora"):
        with pytest.raises((client.OfflineError, ValidationError)):
            services.world_service.load(key)
    with pytest.raises(client.OfflineError):
        services.world_service.weather()


def test_the_forecast_goes_back_to_the_last_published_run(services):
    world, asked = services.world_service, []
    maps = [((0, 0), 300.0), ((2, 2), 5.0), ((2, 3), 0.0), ((1, 7), 0.0), ((6, 1), 50.0)]
    slope = np.arange(181 * 360).reshape(181, 360) % 7 / 10
    answer = b"".join(grib_file(slope + value, code) for code, value in maps)

    def site(url, *_args):
        asked.append(url)
        if len(asked) < 3:
            raise client.MissingError("")
        return answer

    world._get = site
    shot = world.weather(0)
    assert len(asked) == 3 and abs(shot.taken - time.time()) <= 1.6 * 3600
    assert shot.data.at(0, 0)["temperature"] == pytest.approx(27, abs=1)
    assert world.weather(0).problem == "" and len(asked) == 3


def test_the_place_of_the_user_and_the_access_of_norway(services):
    world = services.world_service
    assert world.home() is None
    world.set_home({"name": "Campinas", "lon": -47.06, "lat": -22.9, "area": "São Paulo"})
    assert world.home() == {"name": "Campinas", "lon": -47.06, "lat": -22.9}
    world.set_home(None)
    assert world.home() is None

    def refuse(*_args):
        raise ValidationError("O site recusou o acesso.")

    world._get = refuse
    with pytest.raises(ValidationError):
        world.set_norway("eu", "errada")
    assert not world.has_norway()
    world._get = lambda *_args: b'{"access_token":"abc"}'
    world.set_norway("eu", "certa")
    assert world.has_norway()
    assert "certa" not in (services.config.db_path.read_bytes()).decode("latin-1")
    world.remove_norway()
    assert not world.has_norway()


# Screen


@pytest.fixture()
def window(services):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.show()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def wait(condition, limit: int = 5000) -> bool:
    loop, end = QEventLoop(), time.monotonic() + limit / 1000
    while not condition() and time.monotonic() < end:
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    return bool(condition())


def test_the_page_works_offline_and_rests_when_hidden(window):
    window.show_page("world")
    page = window.pages["world"]
    assert wait(lambda: "Sem conexão" in page.states["quakes"].text())
    assert wait(lambda: "Sem conexão" in page.states["planes"].text())
    assert page.clock.isActive() and page.globe._timer.isActive() != page.globe._broken
    window.show_page("tasks")
    assert not page.clock.isActive() and not page.globe._timer.isActive()


def test_clicking_shows_the_details(window):
    window.show_page("world")
    page = window.pages["world"]
    points, _taken = sources.quakes(QUAKES)
    page.globe.set_layer("quakes", points)
    page._pick("quakes", 0)
    grid = page.info_lines
    texts = [grid.itemAtPosition(row, 1).widget().text() for row in range(grid.rowCount()) if grid.itemAtPosition(row, 1)]
    assert "10 km a sul de Lima, Peru" in texts and page.info.isVisible()
    page.globe.set_layer("quakes", Points.build([]))  # The quake left the list while it was selected.
    page._every_second()
    assert page.globe.selected is None and page.info.isHidden()
    page._pick_ground(-47.9, -15.8)
    assert page.info.isVisible() and page._ground["name"] == "Brasília"
    page._close_info()
    assert page.info.isHidden()


def test_planes_of_two_answers_are_joined(window):
    window.show_page("world")
    page = window.pages["world"]
    now = time.time()
    page._merge_planes(sources.planes(json.dumps({"ac": [plane(), plane(hex="b")]}).encode(), now))
    page._merge_planes(sources.planes(json.dumps({"ac": [plane(lon=11.0), plane(hex="z", seen_pos=3000)]}).encode(), now))
    assert sorted(raw["id"] for raw in page._planes.raw) == ["b", "e480d1"]
    assert page._trails["e480d1"] == [(10.0, 0.0), (11.0, 0.0)]


def test_the_start_does_not_load_numpy():
    import subprocess
    import sys

    code = "import sys, taskfy.app.bootstrap, taskfy.ui.windows.main_window, taskfy.ui.pages.dashboard_page; sys.exit('numpy' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], timeout=60).returncode == 0


def test_the_globe_is_drawn():
    QApplication.instance() or QApplication([])
    world = atlas()
    try:
        renderer = Renderer(world.land, world.lights, world.coast, world.borders)
    except NoGraphicsError:
        pytest.skip("Needs OpenGL.")
    scene = Scene(float(NOW), unit(*(np.array(value) for value in sky.sun_position(NOW))), layers=["planes"])
    assert renderer.draw(QSize(300, 200), Eye(-50, -10), scene) is None  # The first one is still being drawn.
    image, eye = renderer.draw(QSize(300, 200), Eye(20, 0), scene)
    assert eye.longitude == -50 and image.size() == QSize(300, 200)
    assert image.pixelColor(150, 100).alpha() == 255
    middle, corner = (sum(image.pixelColor(x, y).getRgb()[:3]) for x, y in ((66, 100), (3, 3)))
    assert middle > corner
    renderer.close()


def test_the_phones_of_the_group_receive_what_is_heavy(services):
    calm = np.zeros((181, 360))
    weather = Weather(calm - 12.4, calm + 0.34, calm + 80, calm - 7.5, calm + 3)
    ship = {"name": "Barco", "lon": 20.0, "lat": 60.0, "when": NOW, "raw": {"id": 7, "source": "Fintraffic"}}
    answers = {
        "satellites": sources.orbits(ISS.encode()),
        "ships": Points.build([ship]),
        "aurora": np.full((181, 360), 40, np.float32),
    }
    services.world_service.load = lambda key: Snapshot(answers[key], NOW)
    services.world_service.weather = lambda hours: Snapshot(weather, NOW + hours)
    WorldAnswers(services)

    def ask(name: str, **query) -> dict:
        handler, _params, public = services.link.routes.find("GET", f"/mundo/{name}")
        assert not public
        # It has to survive the trip as JSON.
        return json.loads(json.dumps(handler(Request("GET", f"/mundo/{name}", {}, query, None))))

    assert ask("satelites")["rows"][0][:2] == ["ISS (ZARYA)", 25544]
    assert ask("navios")["rows"][0][:3] == ["Barco", 20.0, 60.0]
    found = ask("tempo", horas="6")
    assert found["taken"] == NOW + 6
    read = {name: np.frombuffer(base64.b64decode(found[name]), kind) for name, kind in (("temperature", "i1"), ("rain", "u1"), ("east", "i1"))}
    assert len(read["temperature"]) == 91 * 180
    assert (read["temperature"][0], read["rain"][0], read["east"][0]) == (-12, 3, -15)
    assert base64.b64decode(ask("aurora")["aurora"])[5] == 40
    with pytest.raises(ValidationError):
        ask("tempo", horas="../1")
