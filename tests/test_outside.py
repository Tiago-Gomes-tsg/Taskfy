"""What comes from other programs, sites and files does not hold Taskfy back, and hides nothing."""

from __future__ import annotations

import os
import socket
import sqlite3
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from contextlib import suppress
from threading import Event, Thread, Timer

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from taskfy.core.cyber import defenses
from taskfy.core.errors import ValidationError
from taskfy.core.private_text import is_private
from taskfy.core.services.home_service import _is_safe_scene
from taskfy.core.study import read_cards
from taskfy.integrations import sign_in
from taskfy.integrations.cyber import defenses as tools
from taskfy.integrations.cyber import network, practice
from taskfy.integrations.google.text import plain
from taskfy.integrations.world import grib, sources
from taskfy.link.relay import _shown_as


def quick(work, seconds: float = 2.0):
    before = time.monotonic()
    found = work()
    assert time.monotonic() - before < seconds
    return found


def test_texts_made_to_be_slow_are_read_quickly(tmp_path):
    quick(lambda: is_private("eyJ" + "a" * 40 + ("-eyJ" + "a" * 20) * 8000))
    cards = tmp_path / "cartas.txt"
    cards.write_text("#x:1\n" * 200_000 + "a;b\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        quick(lambda: read_cards(cards))
    cards.write_text("#html:true\n#separator:tab\na\t" + "<" * 100_000 + "\n", encoding="utf-8")
    quick(lambda: read_cards(cards))
    page = b"Ship Observations Report" + b"<span" * 200_000
    quick(lambda: sources.ships_weather(page, time.time()))


def test_invisible_letters_are_dropped():
    assert plain("a\ufe0fb\u3164c\u2800d\U000e0041e\u034ff") == "abcdef"


def test_only_what_cannot_run_keeps_its_kind():
    assert _shown_as("TEXT/HTML; charset=utf-8").startswith("text/plain")
    assert _shown_as("Image/SVG+xml").startswith("text/plain")
    assert _shown_as("application/x-anything") == "application/octet-stream"
    assert _shown_as("video/mp4") == "video/mp4" and _shown_as("application/pdf") == "application/pdf"


def test_a_weather_map_must_have_the_points_it_says():
    info = bytes(5) + (4_000_000_000).to_bytes(4, "big") + bytes(12)
    with pytest.raises(ValueError):
        grib._unpack(info, b"", 65_160)


# The training site


@pytest.fixture()
def site():
    found = practice.PracticeSite(0)
    yield found.start()
    found.stop()


def test_the_training_site_stops_an_endless_command():
    endless = "x' UNION WITH RECURSIVE a(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM a) SELECT max(n) FROM a --"
    who, command = quick(lambda: practice.login(endless, "x", False), 10)
    assert not who and "Erro do banco" in command
    database = practice._database()
    with pytest.raises((sqlite3.Error, sqlite3.Warning)):
        database.execute("SELECT '" + "a" * 30_000 + "'")
    assert practice.login("dona' --", "x", False)[0] == "dona"


def test_another_site_cannot_send_an_attack(site):
    request = urllib.request.Request(f"{site}/busca?q=a", headers={"Sec-Fetch-Site": "cross-site"})
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(request)
    for kind in ("none", "same-origin"):
        request = urllib.request.Request(f"{site}/busca?q=a", headers={"Sec-Fetch-Site": kind})
        assert urllib.request.urlopen(request).status == 200


# The analysis of a site


def serve(answer) -> int:
    server = socket.create_server(("127.0.0.1", 0))

    def run() -> None:
        connection, _address = server.accept()
        with connection, server:
            connection.recv(4000)
            with suppress(OSError):
                answer(connection)

    Thread(target=run, daemon=True).start()
    return server.getsockname()[1]


def drip(connection) -> None:
    connection.sendall(b"HTTP/1.1 200 OK\r\n")
    for number in range(400):
        time.sleep(0.1)
        connection.sendall(f"X-{number}: a\r\n".encode())


def test_a_slow_site_ends_with_the_time_and_with_the_button(monkeypatch):
    stop = Event()
    Timer(0.4, stop.set).start()
    port = serve(drip)
    with pytest.raises(ValidationError, match="parou"):
        quick(lambda: network.check_site(f"http://127.0.0.1:{port}/", "127.0.0.1", stop), 4)
    monkeypatch.setattr(network, "SITE_SECONDS", 0.5)
    port = serve(drip)
    with pytest.raises(ValidationError, match="não respondeu"):
        quick(lambda: network.check_site(f"http://127.0.0.1:{port}/", "127.0.0.1", Event()), 4)


def test_passwords_in_addresses_are_not_kept():
    answer = b"HTTP/1.1 302 Found\r\nLocation: /b?token=segredo2\r\nContent-Length: 0\r\n\r\n"
    port = serve(lambda connection: connection.sendall(answer))
    found = network.check_site(f"http://ana:segredo1@127.0.0.1:{port}/a?chave=segredo3", "127.0.0.1")
    assert "segredo" not in str(found) and found["redirect"] == f"http://127.0.0.1:{port}/b?token=***"


# The protection tools


def test_the_examined_folder_does_not_choose_the_settings(tmp_path):
    code = "import pathlib; print(sorted(p.name for p in pathlib.Path().iterdir()))"
    text = tools.run([sys.executable, "-c", code], Event())[1]
    for key in ("secrets", "packages"):
        command = tools.command(defenses.by_key(key), "x", tmp_path, None)
        assert command[command.index("--config") + 1] in text


def test_a_skipped_exam_is_not_a_clean_one():
    assert defenses.read_defender(0, "Scan finished. C:\\x was skipped.")[0].state == "unknown"
    assert defenses.read_defender(0, "Scan finished.")[0].state == "ok"


def test_a_scene_that_moves_a_lock_is_not_offered():
    assert _is_safe_scene(["light.sala", "media_player.tv"]) and _is_safe_scene(None)
    assert not _is_safe_scene(["light.sala", "lock.porta"]) and not _is_safe_scene("cover.portao")


# Signing in


def test_a_silent_visit_does_not_hold_the_sign_in(monkeypatch):
    opened: list[str] = []
    monkeypatch.setattr(sign_in.webbrowser, "open", opened.append)
    answers: list = []
    work = lambda: answers.append(sign_in.ask_browser("https://site.example", {}, 0))  # noqa: E731
    thread = Thread(target=work, daemon=True)
    thread.start()
    while not opened:
        time.sleep(0.02)
    query = dict(urllib.parse.parse_qsl(opened[0].partition("?")[2]))
    port = int(query["redirect_uri"].split(":")[2].split("/")[0])
    silent = [socket.create_connection(("127.0.0.1", port)) for _ in range(3)]
    address = f"{query['redirect_uri']}?state={query['state']}&code=ok"
    quick(lambda: urllib.request.urlopen(address).read())
    thread.join(5)
    assert answers[0][0]["code"] == "ok"
    [item.close() for item in silent]
