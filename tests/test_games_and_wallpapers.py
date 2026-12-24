from __future__ import annotations

import io
import json
import os
import time
import urllib.error

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.integrations import wallpaper_engine
from taskfy.integrations.steam import library

ACCOUNT = "76561197960265733"  # Folder 5.


def wait_for(condition, seconds=5):
    limit = time.monotonic() + seconds
    while not condition() and time.monotonic() < limit:
        loop = QEventLoop()
        QTimer.singleShot(10, loop.quit)
        loop.exec()
    assert condition()


@pytest.fixture()
def steam(tmp_path, monkeypatch):
    folder, other = tmp_path / "Steam", tmp_path / "Outro"

    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, "utf-8")

    def manifest(place, number, name, state=4):
        write(
            place / "steamapps" / f"appmanifest_{number}.acf",
            f'"AppState"\n{{ "appid" "{number}" "name" "{name}" "StateFlags" "{state}" "SizeOnDisk" "2147483648" }}',
        )

    escaped = str(other).replace("\\", "\\\\")
    write(folder / "steamapps/libraryfolders.vdf", f'"libraryfolders" {{ "0" {{ "path" "{escaped}" "apps" {{ "10" "1" }} }} }}')
    write(folder / "config/loginusers.vdf", f'"users" {{ "{ACCOUNT}" {{ "PersonaName" "a \\"b\\"" "MostRecent" "1" }} }}')
    write(
        folder / "userdata/5/config/localconfig.vdf",
        '"UserLocalConfigStore" { "Software" { "valve" { "Steam" { "Apps" { "10" { "LastPlayed" "1700000000" "Playtime" "125" } } } } } }',
    )
    manifest(folder, 10, "Ação no Espaço")
    manifest(other, 20, "Baixando", state=1026)
    manifest(other, 30, "Zebra")
    manifest(other, library.COMMON_FILES, "Steamworks Common Redistributables")
    cover = folder / "appcache/librarycache/10/abc/library_600x900.jpg"
    cover.parent.mkdir(parents=True)
    picture = QImage(60, 90, QImage.Format.Format_RGB32)
    picture.fill(QColor("red"))
    picture.save(str(cover))

    engine = folder / "steamapps/common/wallpaper_engine"
    write(engine / "wallpaper64.exe", "")
    for number, data in {
        "1": {"title": "Chuva", "type": "Scene", "preview": "preview.jpg"},
        "2": {"title": "Lago", "type": "video"},
        "3": {"title": "Ajuste", "dependency": "1"},
    }.items():
        write(folder / f"steamapps/workshop/content/431960/{number}/project.json", json.dumps(data))
    write(folder / "steamapps/workshop/content/431960/4/project.json", "quebrado")
    picture.save(str(folder / "steamapps/workshop/content/431960/1/preview.jpg"))
    chosen = {"Monitor0": {"file": str(folder / "steamapps/workshop/content/431960/1/scene.pkg")}}
    monkeypatch.setenv("USERNAME", "ana")
    write(engine / "config.json", json.dumps({"ana": {"general": {"wallpaperconfig": {"selectedwallpapers": chosen}}}}))
    monkeypatch.setattr(library, "find_steam", lambda: folder)
    return folder


@pytest.fixture()
def services(tmp_path):
    QApplication.instance() or QApplication([])
    return build_services(AppConfig.for_testing(tmp_path))


def test_installed_games_come_from_every_disk_with_time_and_cover(services, steam):
    first, second = services.steam_service.games()
    assert (first.name, first.minutes, first.last_played, first.size) == ("Ação no Espaço", 125, 1700000000, 2 * 1024**3)
    assert second.name == "Zebra"
    assert services.steam_service.cover(10).name == "library_600x900.jpg" and services.steam_service.cover(30) is None


def test_only_an_installed_game_is_opened(services, steam, asked_outside):
    services.steam_service.play(10)
    with pytest.raises(NotFoundError):
        services.steam_service.play(20)
    assert asked_outside == [("rungameid", 10)]


def test_a_damaged_steam_file_does_not_stop_the_others(services, steam):
    (steam / "steamapps/appmanifest_10.acf").write_text('"AppState" { "appid" "10" }}}} "x"', "utf-8")
    assert [game.id for game in services.steam_service.games()] == [30]


def test_the_key_is_kept_only_when_steam_accepts_it(services, steam, monkeypatch):
    service, sent = services.steam_service, []
    key = "0123456789abcdef0123456789ABCDEF"

    def answer(request, timeout):
        sent.append(request)
        if len(sent) == 1:
            raise urllib.error.HTTPError(request.full_url, 403, "", {}, io.BytesIO())
        games = [{"appid": 10, "name": "x", "playtime_forever": 300}, {"appid": 99, "name": "Da nuvem"}]
        return io.BytesIO(json.dumps({"response": {"games": games}}).encode())

    monkeypatch.setattr(library.urllib.request, "urlopen", answer)
    with pytest.raises(ValidationError):
        service.connect("curta")
    with pytest.raises(ValidationError):
        service.connect(key)
    assert not service.has_key()
    assert service.connect(key) == 2 and service.has_key()
    assert key not in sent[1].full_url and ACCOUNT in sent[1].full_url
    games = {game.id: game for game in service.games()}
    assert games[10].installed and games[10].minutes == 300 and not games[99].installed
    service.disconnect()
    assert not service.has_key() and 99 not in {game.id for game in service.games()}


def test_the_library_respects_offline_mode(services, steam):
    services.settings_service.set_bool("privacy.offline_mode", True)
    with pytest.raises(Exception, match="offline"):
        services.steam_service.connect("0" * 32)


def test_games_page_shows_hides_and_plays(services, steam, asked_outside):
    from taskfy.ui.pages.games_page import GamesPage

    page = GamesPage(services)
    page.show()
    page.refresh()
    wait_for(lambda: page.list.count() == 2)
    assert "2,1 h jogadas" in page.detail.text()
    wait_for(lambda: page.list._pictures)
    page.play()
    assert asked_outside == [("rungameid", 10)]
    page.toggle_hidden()
    assert list(page.games) == ["30"]
    page.set_view("hidden")
    assert list(page.games) == ["10"]
    page.set_view("installed")
    page.search.setText("nada")
    assert page.empty.isVisible() and not page.bar.isVisible()


def test_without_steam_the_pages_say_why(services):
    from taskfy.ui.pages.games_page import GamesPage
    from taskfy.ui.pages.wallpapers_page import WallpapersPage

    for page in (GamesPage(services), WallpapersPage(services)):
        page.refresh()
        wait_for(lambda page=page: "não está instalad" in page.empty_text.text())


def test_wallpapers_are_listed_and_the_one_in_use_is_known(services, steam):
    service = services.wallpaper_service
    assert [(item.title, item.kind) for item in service.wallpapers()] == [("Chuva", "scene"), ("Lago", "video")]
    assert service.current() == "431960/1"
    with pytest.raises(ValidationError, match="fechado"):
        service.command("pause")


def test_wallpaper_commands_are_the_documented_ones(services, steam, monkeypatch):
    sent = []

    class Done:
        stdout = b""

    monkeypatch.setattr(wallpaper_engine, "running", lambda folder: folder / "wallpaper64.exe")
    monkeypatch.setattr(wallpaper_engine.subprocess, "run", lambda words, **_options: sent.append(words[1:]) or Done())
    service = services.wallpaper_service
    service.command("mute")
    service.use("431960/2", 1)
    assert sent[0] == ["-control", "mute"]
    assert sent[1][:3] == ["-control", "openWallpaper", "-file"] and sent[1][-2:] == ["-monitor", "1"]
    assert sent[1][3].endswith("project.json")
    assert service.use_random().title == "Lago"
    with pytest.raises(ValidationError):
        service.command("closeWallpaper")
    with pytest.raises(NotFoundError):
        service.use("431960/../../x")


def test_wallpapers_page_puts_the_one_in_use_first(services, steam):
    from taskfy.ui.pages.wallpapers_page import WallpapersPage

    page = WallpapersPage(services)
    page.show()
    page.refresh()
    wait_for(lambda: page.list.count() == 2)
    assert page.list.item(0).text() == "Em uso: Chuva" and not page.use_button.isEnabled()
    page.list.setCurrentRow(1)
    assert page.use_button.isEnabled() and page.name.text() == "Lago"
    assert page.start_button.isVisible()
