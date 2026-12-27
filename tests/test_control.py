from __future__ import annotations

import base64
from pathlib import Path

import pytest
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from taskfy.core.errors import TaskfyError
from taskfy.core.services.spotify_service import Item, Playing
from taskfy.integrations.steam.library import Game
from taskfy.integrations.system import desktop
from taskfy.integrations.wallpaper_engine import Wallpaper
from taskfy.link.errors import LinkError
from taskfy.ui import control_remote
from taskfy.ui.components.control_panel import ControlPanel
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.control_remote import ALLOWED, SCREEN
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.utils.worker import run_in_background
from tests.test_link_ui import pair_of, wait  # noqa: F401


@pytest.fixture()
def remote(pair_of):  # noqa: F811
    """`window` is the computer being controlled. `ask` is the notebook asking."""
    window, pc, notebook = pair_of
    pc.link.start()
    notebook.link.join("127.0.0.1", pc.link.port, pc.link.open_code())

    def ask(method: str, path: str, data: dict | None = None) -> dict:
        answers: list = []
        # The answer needs the interface thread, so the question cannot wait in it.
        run_in_background(
            window,
            lambda: notebook.link.ask(pc.link.device_id, method, path, data),
            answers.append,
            lambda error: answers.append(LinkError(error)),
        )
        wait(lambda: answers)
        if isinstance(answers[0], LinkError):
            raise answers[0]
        return answers[0]

    return window, pc, notebook, ask


def act(ask, action: str, value: object = None) -> dict:
    return ask("POST", "/controle", {"action": action, "value": value})


def test_control_is_refused_until_the_owner_allows_it(remote, controlled):
    window, pc, _notebook, ask = remote
    for call in (
        lambda: ask("GET", "/controle"),
        lambda: ask("GET", "/controle/programas"),
        lambda: act(ask, "lock"),
    ):
        with pytest.raises(LinkError, match="não está liberado"):
            call()

    window.show_page("devices")
    page = window.pages["devices"]
    page.control.click()
    assert not page.control.isChecked() and not pc.settings_service.get_bool(ALLOWED)
    window.findChild(ConfirmDialog).confirmed.emit()
    assert page.control.isChecked()
    assert ask("GET", "/controle")["sound"] == {"volume": 60, "muted": False}
    page.control.click()
    with pytest.raises(LinkError, match="não está liberado"):
        ask("GET", "/controle")
    assert controlled == []


def test_sound_music_and_programs(remote, controlled):
    _window, pc, _notebook, ask = remote
    pc.settings_service.set_bool(ALLOWED, True)
    assert act(ask, "volume", 35)["sound"]["volume"] == 35
    assert act(ask, "mute", True)["sound"]["muted"]
    assert act(ask, "music_volume", 80)["music"]["volume"] == 80
    act(ask, "media_next")
    # Only what this computer offered can be opened.
    with pytest.raises(LinkError, match="lista"):
        act(ask, "open", "app!1")
    ask("GET", "/controle/programas")
    act(ask, "open", "app!1")
    with pytest.raises(LinkError, match="lista"):
        act(ask, "open", "C:\\Windows\\System32\\cmd.exe")
    with pytest.raises(LinkError, match="não conhece"):
        act(ask, "format")
    with pytest.raises(LinkError, match="inválido"):
        act(ask, "volume", "alto")
    assert controlled == [("key", "media_next"), ("open", "app!1")]


def test_windows_of_the_computer(remote, controlled, monkeypatch):
    _window, pc, _notebook, ask = remote
    with pytest.raises(LinkError, match="não está liberado"):
        ask("GET", "/controle/janelas")
    pc.settings_service.set_bool(ALLOWED, True)
    (item,) = ask("GET", "/controle/janelas")["windows"]
    assert item["title"] == "Carta - Bloco de Notas"
    for action in ("focus", "minimize", "close"):
        assert ask("POST", "/controle/janelas", {"action": action, "id": item["id"]})["done"]
    assert controlled == [(action, "10-1") for action in ("focus", "minimize", "close")]
    # The program asked something, and the window is still there.
    monkeypatch.setitem(desktop.ACTIONS, "close", lambda _id: False)
    assert not ask("POST", "/controle/janelas", {"action": "close", "id": item["id"]})["done"]
    with pytest.raises(LinkError, match="não conhece"):
        ask("POST", "/controle/janelas", {"action": "kill", "id": item["id"]})


@pytest.mark.parametrize("wrong", ["", "abc", "0-0", "1-999999999", "-5-1", "9" * 40 + "-1"])
def test_only_a_window_that_is_open_can_be_touched(wrong, monkeypatch):
    if not desktop.WINDOWS:
        pytest.skip("Só no Windows.")
    with pytest.raises(TaskfyError):
        desktop.close_window(wrong)


def test_the_screen_has_its_own_permission(remote, controlled, monkeypatch):
    window, pc, _notebook, ask = remote
    pc.settings_service.set_bool(ALLOWED, True)
    image = QImage(2560, 1440, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    monkeypatch.setattr(control_remote, "grab_screen", lambda _index: (image, 2))
    assert not ask("GET", "/controle")["screen"]
    with pytest.raises(LinkError, match="tela não está liberada"):
        ask("POST", "/controle/tela", {"screen": 0})
    window.show_page("devices")
    page = window.pages["devices"]
    page.screen.click()
    assert not page.screen.isChecked() and not pc.settings_service.get_bool(SCREEN)
    window.findChild(ConfirmDialog).confirmed.emit()
    answer = ask("POST", "/controle/tela", {"screen": 0})
    seen = QImage.fromData(base64.b64decode(answer["image"]))
    assert (seen.width(), seen.height(), answer["screens"]) == (1280, 720, 2)
    monkeypatch.setattr(control_remote, "grab_screen", lambda _index: (QImage(), 1))
    with pytest.raises(LinkError, match="bloqueada"):
        ask("POST", "/controle/tela", {"screen": 0})
    pc.settings_service.set_bool(ALLOWED, False)
    with pytest.raises(LinkError, match="não está liberado"):
        ask("POST", "/controle/tela", {"screen": 0})


def test_games_wallpapers_and_spotify(remote, controlled, monkeypatch, tmp_path):
    window, pc, _notebook, ask = remote
    for path in ("jogos", "papeis", "spotify"):
        with pytest.raises(LinkError, match="não está liberado"):
            ask("GET", f"/controle/{path}")
    pc.settings_service.set_bool(ALLOWED, True)
    done: list[tuple] = []

    def record(service, *names):
        for name in names:
            monkeypatch.setattr(service, name, lambda *args, name=name, **more: done.append((name, *args, *more.items())))

    picture = tmp_path / "capa.png"
    image = QImage(600, 900, QImage.Format.Format_RGB32)
    image.fill(0x336699)
    image.save(str(picture))
    steam, papers, spotify = pc.steam_service, pc.wallpaper_service, pc.spotify_service
    record(steam, "play", "install")
    monkeypatch.setattr(steam, "games", lambda: [Game(10, "Ação"), Game(20, "Outro", False), Game(30, "Oculto")])
    monkeypatch.setattr(steam, "cover", lambda number: picture if number == 10 else None)
    steam.set_hidden(30, True)
    assert [game["name"] for game in ask("GET", "/controle/jogos")["games"]] == ["Ação", "Outro"]
    ask("POST", "/controle/jogos", {"action": "play", "id": 10})
    ask("POST", "/controle/jogos", {"action": "install", "id": 20})
    with pytest.raises(LinkError, match="lista"):
        ask("POST", "/controle/jogos", {"action": "install", "id": 99})
    seen = ask("POST", "/controle/figuras", {"kind": "game", "ids": [10, 20]})["pictures"]
    cover = QImage.fromData(base64.b64decode(seen["10"]))
    assert (cover.width(), cover.height(), seen["20"]) == (240, 360, "")
    assert done == [("play", 10), ("install", 20)]

    done.clear()
    record(papers, "use", "command")
    monkeypatch.setattr(papers, "wallpapers", lambda: [Wallpaper("a/1", "Chuva", "scene", Path("x"), picture)])
    monkeypatch.setattr(papers, "current", lambda _monitor: "a/1")
    monkeypatch.setattr(papers, "is_open", lambda: True)
    state = ask("GET", "/controle/papeis?monitor=1")
    assert (state["used"], state["wallpapers"][0]["title"], state["open"]) == ("a/1", "Chuva", True)
    ask("POST", "/controle/papeis", {"action": "use", "id": "a/1", "monitor": 1})
    ask("POST", "/controle/papeis", {"action": "pause"})
    assert done == [("use", "a/1", 1), ("command", "pause")]

    done.clear()
    assert ask("GET", "/controle/spotify") == {"connected": False, "playing": None}
    monkeypatch.setattr("taskfy.ui.leisure_remote.SPOTIFY_DELAY", 0)
    song = Item("spotify:track:1", "Canção", "Fulana")
    record(spotify, "play", "next", "set_liked")
    monkeypatch.setattr(spotify, "connected", lambda: True)
    monkeypatch.setattr(spotify, "playing", lambda: Playing(song, True, 5, "PC", "d1", 40, False, "off"))
    monkeypatch.setattr(spotify, "is_liked", lambda _uri: False)
    monkeypatch.setattr(spotify, "search", lambda _text: [song])
    assert ask("GET", "/controle/spotify")["playing"]["item"]["title"] == "Canção"
    assert ask("POST", "/controle/spotify", {"action": "like", "uri": song.uri, "value": True})["playing"]["liked"]
    ask("POST", "/controle/spotify", {"action": "play", "context": "spotify:playlist:9", "start": song.uri})
    assert ask("POST", "/controle/spotify/lista", {"list": "search", "value": "can"})["items"][0]["uri"] == song.uri
    with pytest.raises(LinkError, match="inválido"):
        ask("POST", "/controle/spotify", {"action": "play", "uris": ["file:///c:/x"]})
    assert done == [
        ("set_liked", song.uri, True),
        ("play", ("context", "spotify:playlist:9"), ("start", song.uri)),
    ]


def test_turning_off_waits_and_can_be_stopped_on_either_side(remote, controlled):
    window, pc, _notebook, ask = remote
    pc.settings_service.set_bool(ALLOWED, True)
    state = act(ask, "shutdown")
    assert state["waiting"]["action"] == "shutdown" and state["waiting"]["seconds"] > 25
    dialog = window.findChild(ConfirmDialog)
    dialog.confirmed.emit()
    assert ask("GET", "/controle")["waiting"] is None

    act(ask, "restart")
    assert act(ask, "cancel")["waiting"] is None
    wait(lambda: not any(item.isVisible() for item in window.findChildren(ModalOverlay)))

    act(ask, "shutdown")
    window.control_door._timer.start(1)
    wait(lambda: controlled == [("power", "shutdown")])
    assert ask("GET", "/controle")["waiting"] is None
    act(ask, "lock")
    wait(lambda: controlled[-1] == ("power", "lock"))


def test_the_panel_shows_and_changes_the_other_computer(remote, controlled):
    window, pc, notebook, _ask = remote
    pc.settings_service.set_bool(ALLOWED, True)
    device = notebook.link.devices()[0]
    panel = ControlPanel(notebook.link, device, window.centralWidget())
    panel.show()
    wait(lambda: panel.body.isEnabled())
    assert panel.volume.value() == 60 and not panel.music[1].isEnabled()
    panel.volume.setValue(20)
    wait(lambda: pc.settings_service and panel.volume.value() == 20 and not panel._asking)
    panel.act("restart")
    wait(lambda: panel.stop.isVisible())
    panel.stop.click()
    wait(lambda: not panel.stop.isVisible())
    pc.settings_service.set_bool(ALLOWED, False)
    panel.ask()
    wait(lambda: "não está liberado" in panel.status.text())
    assert not panel.body.isEnabled()
    panel.close()
    QApplication.processEvents()
    assert controlled == []


def test_turning_the_control_off_also_stops_what_was_going_to_happen(remote, controlled):
    window, pc, _notebook, ask = remote
    pc.settings_service.set_bool(ALLOWED, True)
    act(ask, "shutdown")
    pc.settings_service.set_bool(ALLOWED, False)
    window.control_door._finish()
    window.control_door._power("lock", "aparelho que saiu")
    window.control_door._finish_soon()
    assert controlled == []
