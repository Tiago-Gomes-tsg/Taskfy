from __future__ import annotations

import base64
import hashlib
import json
import os
import threading
import time
import urllib.request
from urllib.parse import parse_qs, urlsplit

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services import spotify_service
from taskfy.integrations import spotify
from taskfy.integrations.spotify import NoDeviceError, SignedOutError

CLIENT = "0123456789abcdef0123456789abcdef"
TRACK = {
    "uri": "spotify:track:1",
    "name": "Canção",
    "artists": [{"name": "Fulana"}, {"name": "Beltrano"}],
    "album": {"images": []},
    "duration_ms": 200_000,
    "external_urls": {"spotify": "https://open.spotify.com/track/1"},
}


class Fake:
    """Answers in place of Spotify. `answers` holds a list by "METHOD /path", and its last one repeats."""

    def __init__(self):
        self.answers, self.sent = {}, []

    def __call__(self, request):
        path = urlsplit(request.full_url).path.removeprefix("/v1")
        key = f"{request.get_method()} {path}"
        self.sent.append((key, parse_qs(urlsplit(request.full_url).query), request))
        line = self.answers.get(key, [(200, {}, {})])
        return line.pop(0) if len(line) > 1 else line[0]

    def asked(self):
        return [key for key, _query, _request in self.sent]


@pytest.fixture()
def fake(monkeypatch):
    fake = Fake()
    monkeypatch.setattr(spotify, "_send", fake)
    monkeypatch.setattr(spotify_service.time, "sleep", lambda _seconds: None)
    return fake


@pytest.fixture()
def services(tmp_path):
    QApplication.instance() or QApplication([])
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture()
def service(services, fake):
    services.settings_service.set(spotify_service.CLIENT_ID, CLIENT)
    services.settings_service.set_secret(spotify_service.TOKENS, json.dumps({"access": "velho", "refresh": "r1", "expires": time.time() + 1000}))
    return services.spotify_service


def test_sign_in_uses_the_local_address_and_no_secret(services, fake, monkeypatch, tmp_path):
    token = {"access_token": "a1", "refresh_token": "r1", "expires_in": 3600}
    fake.answers["POST /api/token"] = [(200, {}, token)]
    asked, pages = {}, []

    def browser(address):
        asked.update({name: values[0] for name, values in parse_qs(urlsplit(address).query).items()})

        def accept():
            for state in ("errado", asked["state"]):
                try:
                    with urllib.request.urlopen(f"{asked['redirect_uri']}?code=c1&state={state}") as answer:
                        pages.append(answer.status)
                except urllib.error.HTTPError as exc:
                    pages.append(exc.code)

        threading.Thread(target=accept).start()

    monkeypatch.setattr("webbrowser.open", browser)
    services.spotify_service.connect(f" {CLIENT} ")
    assert services.spotify_service.connected() and pages[0] == 404
    assert asked["redirect_uri"].startswith("http://127.0.0.1:") and asked["code_challenge_method"] == "S256"
    fields = parse_qs(fake.sent[0][2].data.decode())
    digest = hashlib.sha256(fields["code_verifier"][0].encode()).digest()
    assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == asked["code_challenge"]
    assert "client_secret" not in fields and fields["code"] == ["c1"]
    kept = b"".join(path.read_bytes() for path in tmp_path.rglob("*") if path.is_file())
    assert b'"r1"' not in kept


def test_sign_in_can_be_cancelled_and_needs_a_real_client_id(services, fake):
    with pytest.raises(ValidationError, match="cancelada"):
        services.spotify_service.connect(CLIENT, lambda: True)
    with pytest.raises(ValidationError, match="32"):
        services.spotify_service.connect("abc")
    assert not services.spotify_service.connected()


def test_an_old_access_is_renewed_once_and_kept(service, fake):
    fake.answers["GET /me/player"] = [(401, {}, {}), (204, {}, {})]
    fake.answers["POST /api/token"] = [(200, {}, {"access_token": "novo", "expires_in": 3600})]
    assert service.playing() is None
    assert fake.asked() == ["GET /me/player", "POST /api/token", "GET /me/player"]
    assert fake.sent[-1][2].get_header("Authorization") == "Bearer novo"
    kept = json.loads(service.settings.get_secret(spotify_service.TOKENS))
    assert (kept["access"], kept["refresh"]) == ("novo", "r1")


def test_an_expired_sign_in_forgets_the_access(service, fake):
    fake.answers["GET /me/player"] = [(401, {}, {})]
    fake.answers["POST /api/token"] = [(400, {}, {"error": "invalid_grant"})]
    with pytest.raises(SignedOutError):
        service.playing()
    assert not service.connected() and service.client_id() == CLIENT


def test_waits_when_spotify_asks(service, fake):
    fake.answers["GET /me/player"] = [(429, {"Retry-After": "30"}, {})]
    for _attempt in range(2):
        with pytest.raises(ValidationError, match="esperar"):
            service.playing()
    assert len(fake.sent) == 1


def test_opens_spotify_and_plays_here_when_nothing_is_open(service, fake, asked_outside, monkeypatch):
    monkeypatch.setenv("COMPUTERNAME", "CASA")
    none = (404, {}, {"error": {"status": 404, "reason": "NO_ACTIVE_DEVICE"}})
    fake.answers["PUT /me/player/play"] = [none, (204, {}, {})]
    computers = [
        {"id": "s", "name": "Caixa", "type": "Speaker"},
        {"id": "b", "name": "Trabalho", "type": "Computer"},
        {"id": "a", "name": "Casa", "type": "Computer"},
    ]
    speaker = (200, {}, {"devices": computers[:1]})
    fake.answers["GET /me/player/devices"] = [speaker, speaker, (200, {}, {"devices": computers})]
    service.play(["spotify:track:1"])
    assert asked_outside == [("spotify",)]
    assert fake.sent[-1][1] == {"device_id": ["a"]}
    assert json.loads(fake.sent[-1][2].data) == {"uris": ["spotify:track:1"]}


def test_gives_up_when_spotify_does_not_open(service, fake, monkeypatch):
    monkeypatch.setattr(spotify_service, "OPENING_SECONDS", -1)
    fake.answers["PUT /me/player/play"] = [(404, {}, {"error": {"reason": "NO_ACTIVE_DEVICE"}})]
    with pytest.raises(NoDeviceError):
        service.play()


def test_reads_the_formats_of_2026(service, fake):
    fake.answers["GET /playlists/p1/items"] = [(200, {}, {"items": [{"item": TRACK}, {"item": None}], "next": None})]
    fake.answers["GET /me/player/recently-played"] = [
        (200, {}, {"items": [{"track": TRACK, "played_at": "2026-12-23T12:00:00.000Z"}]})
    ]
    fake.answers["GET /me/library/contains"] = [(200, {}, {"items": [True]})]
    (track,) = service.tracks("spotify:playlist:p1")
    assert (track.title, track.detail, track.duration) == ("Canção", "Fulana, Beltrano", 200_000)
    assert service.recent()[0].played_at
    assert service.is_liked("spotify:track:1")
    service.search("a" * 300)
    assert fake.sent[-1][1]["limit"] == ["10"]


def test_offline_mode_asks_nothing(service, fake):
    service.settings.set_bool("privacy.offline_mode", True)
    with pytest.raises(Exception, match="offline"):
        service.playing()
    assert not fake.sent


def wait_for(condition, seconds=5):
    limit = time.monotonic() + seconds
    while not condition() and time.monotonic() < limit:
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    assert condition()


def test_page_connects_plays_and_leaves(services, service, fake):
    from taskfy.ui.pages.spotify_page import SpotifyPage

    device = {"id": "a", "name": "Casa", "volume_percent": 40}
    state = {"device": device, "item": TRACK, "is_playing": True, "progress_ms": 5000}
    fake.answers["GET /me/player"] = [(200, {}, state)]
    fake.answers["GET /me/top/tracks"] = [(200, {}, {"items": [TRACK, TRACK | {"uri": "spotify:track:2"}]})]
    page = SpotifyPage(services)
    page.show()
    page.refresh()
    wait_for(lambda: page.title.text() == "Canção")
    assert (page.volume.value(), page.total.text(), page.device.currentText()) == (40, "3:20", "Casa")
    page.set_view("top")
    wait_for(lambda: page.list.count() == 2)
    assert page.list.item(1).text().startswith("2. Canção")
    page.list.setCurrentRow(1)
    page.play_chosen()
    wait_for(lambda: "PUT /me/player/play" in fake.asked())
    sent = next(request for key, _query, request in fake.sent if key == "PUT /me/player/play")
    assert json.loads(sent.data) == {"uris": ["spotify:track:2"]}
    page.toggle()
    wait_for(lambda: "PUT /me/player/pause" in fake.asked())
    service.disconnect()
    page.refresh()
    assert page.stack.currentIndex() == 0 and not page.leave_button.isVisible()
    page.hide()
    assert not page.poll.isActive()


def test_client_id_comes_filled_and_can_be_changed(tmp_path):
    service = build_services(AppConfig.for_testing(tmp_path)).spotify_service
    assert service.client_id() == spotify_service.OWN_CLIENT_ID
    assert not service.connected()  # Having the id is not having the account.
    service.settings.set(spotify_service.CLIENT_ID, CLIENT)
    assert service.client_id() == CLIENT
