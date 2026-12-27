"""The accounts and the profile between the devices of one person. Every key here is invented."""

from __future__ import annotations

import json
import zipfile
from base64 import b64encode
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage, QPainter

from taskfy.link.accounts import LOOK_EVERY
from taskfy.link.errors import LinkError
from taskfy.link.reminders import Reminders
from tests.test_link import group, pair, sync  # noqa: F401  # pytest finds the fixture by its name.

TOKEN = "github_pat_" + "a1" * 20
OTHER = "github_pat_" + "b2" * 20
STEAM = "0123456789abcdef0123456789abcdef"
CLIENT = "fedcba9876543210fedcba9876543210"


def connect_github(services, token=TOKEN, login="ana"):
    services.settings_service.set_secret("github.token", token)
    services.settings_service.set("github.login", login)


@pytest.fixture()
def two(group):  # noqa: F811
    giver, taker = group("Mesa"), group("Notebook")
    connect_github(giver)
    giver.settings_service.set_secret("steam.api_key", STEAM)
    giver.settings_service.set("spotify.client_id", CLIENT)
    pair(taker, giver)
    sync(taker, giver)
    return giver, taker


def look(taker, giver) -> list[str]:
    return taker.accounts.look(giver.link.device_id)


def test_nothing_goes_without_both_clicks(two):
    giver, taker = two
    with pytest.raises(LinkError) as refused:
        look(taker, giver)
    assert refused.value.status == 403
    with pytest.raises(LinkError):
        taker.link.ask(giver.link.device_id, "POST", "/contas/receber", {"ids": ["github"]})

    giver.accounts.give_to(taker.link.device_id, True)
    listed = taker.link.ask(giver.link.device_id, "GET", "/contas")
    assert TOKEN not in json.dumps(listed) and STEAM not in json.dumps(listed)
    assert look(taker, giver) == []
    assert taker.accounts.offers() == [(giver.link.device_id, ["GitHub", "Steam", "Spotify"])]
    assert not taker.github_service.connected()

    assert taker.accounts.answer_offer(giver.link.device_id, True) == ["GitHub", "Steam", "Spotify"]
    assert taker.settings_service.get_secret("github.token") == TOKEN and taker.github_service.login() == "ana"
    assert taker.steam_service.has_key() and taker.accounts.offers() == []
    # Only the registration of the app goes: the person signs in there.
    assert taker.spotify_service.client_id() == CLIENT and not taker.spotify_service.connected()
    assert taker.accounts.missing_sign_in() == [("spotify", "Spotify")]
    assert giver.accounts.given_to(taker.link.device_id) == ["GitHub", "Steam", "Spotify"]


def test_what_is_connected_later_goes_by_itself(two, monkeypatch):
    giver, taker = two
    giver.accounts.give_to(taker.link.device_id, True)
    taker.accounts.answer_offer(giver.link.device_id, True)
    giver.agent_service.save_gemini("chave-inventada-de-teste-123", giver.agent_service.gemini_model())
    connect_github(giver, OTHER)
    taker.accounts._looked[giver.link.device_id] = -LOOK_EVERY * 1e6
    sync(taker)
    assert taker.settings_service.get_secret("agent_gemini_key") == "chave-inventada-de-teste-123"
    assert taker.settings_service.get_secret("github.token") == OTHER

    giver.accounts.give_to(taker.link.device_id, False)
    connect_github(giver, TOKEN)
    with pytest.raises(LinkError):
        look(taker, giver)
    assert taker.settings_service.get_secret("github.token") == OTHER


def test_the_choice_of_the_person_here_wins(two):
    giver, taker = two
    connect_github(taker, OTHER, "ana-trabalho")
    giver.accounts.give_to(taker.link.device_id, True)
    taker.accounts.answer_offer(giver.link.device_id, True)
    assert taker.github_service.login() == "ana-trabalho"

    taker.steam_service.disconnect()
    assert look(taker, giver) == [] and not taker.steam_service.has_key()

    # The one that gave disconnects, and what is in the other does not bring it back.
    taker.accounts.give_to(giver.link.device_id, True)
    giver.spotify_service.settings.settings.set("spotify.client_id", "")
    giver.accounts.answer_offer(taker.link.device_id, True)
    assert not giver.settings_service.get("spotify.client_id")
    assert giver.settings_service.get_secret("github.token") == TOKEN


def test_the_permission_ends_when_the_device_leaves(two):
    giver, taker = two
    giver.accounts.give_to(taker.link.device_id, True)
    giver.link.remove_device(taker.link.device_id)
    assert not giver.accounts.gives_to(taker.link.device_id)
    taker.link.remove_device(giver.link.device_id)
    pair(taker, giver)
    assert not giver.accounts.gives_to(taker.link.device_id)
    # Paired again without leaving first.
    giver.accounts.give_to(taker.link.device_id, True)
    pair(taker, giver)
    assert not giver.accounts.gives_to(taker.link.device_id)


def test_a_backup_neither_gives_the_permission_nor_has_a_password(two):
    giver, taker = two
    device = taker.link.device_id
    giver.accounts.give_to(device, True)
    taker.accounts.answer_offer(giver.link.device_id, True)
    made = giver.backup_service.create_local_backup()
    with zipfile.ZipFile(made) as kept:
        inside = b"".join(kept.read(name) for name in kept.namelist())
    for secret in (TOKEN, STEAM):
        assert secret.encode() not in inside
    giver.accounts.give_to(device, False)
    giver.backup_service.restore_backup(made)
    assert not giver.accounts.gives_to(device)


def test_the_mark_in_the_question_of_entering(group):  # noqa: F811
    giver, taker = group("Mesa"), group("Notebook")
    connect_github(giver)
    giver.accounts.promise(taker.link.device_id)
    assert not giver.accounts.gives_to(taker.link.device_id)
    pair(taker, giver)
    assert giver.accounts.gives_to(taker.link.device_id)


def test_a_password_that_another_device_knows_is_not_enough(two):
    giver, taker = two
    giver.accounts.give_to(taker.link.device_id, True)
    giver.link._add_token(taker.link.device_id, "senha-que-outro-aparelho-apresentou-" + "x" * 20)
    with pytest.raises(LinkError) as refused:
        look(taker, giver)
    assert refused.value.status == 409


def test_what_arrives_is_checked(two):
    giver, taker = two
    accounts = taker.accounts._accounts()
    for key, data in (
        ("github", {"token": "x", "alerts": "", "login": "ana"}),
        ("steam", {"key": STEAM + "\n"}),
        ("home", {"address": "file:///c:/x", "token": "abc"}),
        ("hermes", {"address": "http://10.0.0.5/v1", "model": "m", "key": "abc"}),
        ("google", {"client_id": "a b", "client_secret": ""}),
    ):
        with pytest.raises(Exception, match="não reconhece"):
            accounts[key].keep(data)
    # A password for an address that is not in the list here is not even asked.
    giver.accounts.give_to(taker.link.device_id, True)
    giver.settings_service.set_secret("jellyfin:nada", "x")
    assert not [key for key in accounts if key.startswith(("repository:", "jellyfin:"))]


def test_every_account_survives_the_trip(two):
    giver, taker = two
    url, server = "https://livros.example/opds", "https://filmes.example"
    giver.reading_service.store.create("Livros", url, "ana")
    giver.anime_service.anime.create("Série", "jellyfin", f"{server}#1", "")
    sync(giver, taker, giver)
    mine = giver.accounts._accounts()
    values = {
        "hermes": {"address": "https://ia.example/v1", "model": "modelo", "key": "k" * 20},
        "home": {"address": "http://192.168.0.9:8123", "token": "t" * 40},
        "norway": {"client_id": "ana:app", "secret": "s" * 20},
        "google": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "GOCSPX-inventado"},
        "discord": {"client_id": "123456789012345678"},
        f"repository:{url}": {"password": "senha inventada"},
        f"jellyfin:{server}": {"user_id": "u1", "token": "j" * 32},
    }
    for key, data in values.items():
        mine[key].keep(data)
    giver.accounts.give_to(taker.link.device_id, True)
    taker.accounts.answer_offer(giver.link.device_id, True)
    theirs = taker.accounts._accounts()
    assert {key: theirs[key].read() for key in values} == values
    # Nothing of this is in the database, which goes in the backup.
    kept = taker.config.db_path.read_bytes() + Path(f"{taker.config.db_path}-wal").read_bytes()
    for secret in (TOKEN, STEAM, "k" * 20, "t" * 40, "senha inventada", "j" * 32):
        assert secret.encode() not in kept


def picture(path: Path, color: str) -> Path:
    image = QImage(900, 600, QImage.Format.Format_RGB32)
    image.fill(QColor(color))
    assert image.save(str(path))
    return path


def test_name_and_photo_go_to_the_other_devices(two, tmp_path):
    giver, taker = two
    giver.profile_service.update_profile(name="Ana", photo_source=picture(tmp_path / "a.png", "#ff0000"))
    sync(giver, taker)
    here = taker.profile_service.get_profile()
    assert here.name == "Ana" and QImage(here.photo_path).pixelColor(5, 5).red() > 240
    assert here.photo_path == taker.profile_service.get_profile().photo_path

    taker.profile_service.update_profile(photo_source=picture(tmp_path / "b.png", "#0000ff"))
    giver.profile_service.update_profile(theme_preference="light")  # Of this computer. It does not undo the photo.
    sync(taker, giver)
    assert QImage(giver.profile_service.get_profile().photo_path).pixelColor(5, 5).blue() > 240
    assert len(list(giver.config.profile_images_dir.iterdir())) == 1  # The one that arrived took the place of the old one.

    giver.profile_service.remove_profile_photo()
    sync(giver, taker)
    shown = Path(taker.profile_service.profiles.get().photo_path)
    assert taker.profile_service.get_profile().photo_path is None and not shown.exists()


def camera_photo(path: Path) -> Path:
    """What a phone makes: 50 megapixels lying down, and a mark that says to turn it a quarter. Red is the top."""
    image = QImage(8160, 6120, QImage.Format.Format_RGB32)
    image.fill(QColor("#0000ff"))
    painter = QPainter(image)
    painter.fillRect(0, 0, 2000, 6120, QColor("#ff0000"))
    painter.end()
    assert image.save(str(path), "JPG", 90)
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"  # Orientation 6.
    data = path.read_bytes()
    path.write_bytes(data[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + data[2:])
    return path


def test_a_big_photo_of_a_phone_arrives_small_and_upright(two, tmp_path):
    giver, taker = two
    giver.profile_service.update_profile(photo_source=camera_photo(tmp_path / "IMG_1.jpg"))
    sync(giver, taker)
    profile = taker.profile_service.get_profile()
    image = QImage(profile.photo_path)
    assert (image.width(), image.height()) == (288, 384) and b"Exif" not in Path(profile.photo_path).read_bytes()
    # Red on the short side that the mark puts on top.
    assert image.pixelColor(144, 5).red() > 200 and image.pixelColor(144, 370).blue() > 200


def forget_the_column(services):
    """As the version that had no column for the photo left it."""
    with services.link.store.scope() as db:
        for row in db.execute("SELECT local_id, data FROM local_rows WHERE kind = 'profile'").fetchall():
            data = json.loads(row["data"])
            del data["photo"]
            db.execute("UPDATE local_rows SET data = ? WHERE kind = 'profile' AND local_id = ?", (json.dumps(data), row["local_id"]))


@pytest.mark.parametrize("had_one", [False, True])
def test_a_photo_that_arrived_before_the_update_appears_after_it(two, tmp_path, had_one):
    """The version 2.37 got the photo of the phone and had no column for it."""
    giver, taker = two
    giver.profile_service.update_profile(photo_source=picture(tmp_path / "nova.png", "#0000ff"))
    sync(giver, taker)
    old = picture(taker.config.profile_images_dir / "profile-antiga.png", "#ff0000") if had_one else None
    taker.profile_service.profiles.update(photo=None, photo_path=str(old) if old else None)
    forget_the_column(taker)
    taker.profile_service.get_profile()  # The screen reads it before the devices talk.
    sync(taker, giver)
    for services in (taker, giver):
        assert QImage(services.profile_service.get_profile().photo_path).pixelColor(5, 5).blue() > 240


def test_the_window_hears_when_the_warnings_of_the_phone_find_the_photo_first(two, tmp_path):
    """With one computer and one phone, the phone may ask for the deadlines before it syncs."""
    giver, taker = two
    giver.profile_service.update_profile(photo_source=picture(tmp_path / "nova.png", "#0000ff"))
    sync(giver, taker)
    taker.profile_service.profiles.update(photo=None, photo_path=None)
    forget_the_column(taker)
    heard = []
    reminders = Reminders(taker.link.sync, taker.schedule_service, lambda: heard.append("data"))
    reminders.read()
    reminders.read()
    assert heard == ["data"] and QImage(taker.profile_service.get_profile().photo_path).pixelColor(5, 5).blue() > 240


def test_a_photo_of_before_and_one_that_is_not_a_photo(two, tmp_path):
    giver, _taker = two
    old = picture(giver.config.profile_images_dir / "profile-antiga.png", "#00ff00")
    giver.profile_service.profiles.update(photo_path=str(old))
    found = giver.profile_service.get_profile()
    assert found.photo and Path(found.photo_path).is_file() and not old.exists()
    giver.profile_service.profiles.update(photo=b64encode(b"MZ isto nao e uma foto").decode())
    assert giver.profile_service.get_profile().photo_path == found.photo_path
