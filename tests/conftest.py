from __future__ import annotations

import logging

import pytest


@pytest.fixture(autouse=True)
def close_logging_handlers():
    yield
    logging.shutdown()


@pytest.fixture(autouse=True)
def no_agents(monkeypatch):
    """The AI programs of this computer must never run, and spend tokens, because of a test."""
    from taskfy.core.services import agent_service, extension_service
    from taskfy.integrations.agents import engines

    monkeypatch.setattr(engines, "find_program", lambda name: "")
    monkeypatch.setattr(agent_service, "find_program", lambda name: "")
    monkeypatch.setattr(extension_service, "roomy_folder", lambda usual, _name="": usual)
    monkeypatch.setattr(agent_service, "roomy_folder", lambda usual: usual)  # The light model may be on this computer.


@pytest.fixture(autouse=True)
def quick_probe(monkeypatch):
    """The real analysis takes seconds and depends on the computer that runs the tests."""
    from taskfy.integrations.system import probe

    gib = 1024**3
    facts = {
        "name": "teste",
        "system": "Microsoft Windows 11 Pro",
        "processor": "Processador",
        "memory": {"total": 16 * gib, "available": 8 * gib},
        "volumes": [{"name": "C:", "path": "C:\\", "free": 5 * gib, "total": 200 * gib}],
    }
    monkeypatch.setattr(probe, "collect", lambda: dict(facts))


@pytest.fixture(autouse=True)
def quick_protection(monkeypatch):
    from taskfy.integrations.cyber import windows

    monkeypatch.setattr(windows, "collect", lambda: {"rdp": True, "guest": False})


@pytest.fixture(autouse=True)
def controlled(monkeypatch):
    """The tests must never turn off, lock or change the sound of the computer that runs them."""
    from taskfy.integrations.system import control, desktop

    done: list[tuple] = []
    state = {"volume": 60, "muted": False}
    monkeypatch.setattr(control, "WINDOWS", True)
    monkeypatch.setattr(control, "sound", lambda: dict(state))
    monkeypatch.setattr(control, "set_volume", lambda value: state.update(volume=value))
    monkeypatch.setattr(control, "set_muted", lambda muted: state.update(muted=muted))
    monkeypatch.setattr(control, "press_media_key", lambda name: done.append(("key", name)))
    monkeypatch.setattr(control, "programs", lambda: [{"id": "app!1", "name": "Calculadora"}])
    monkeypatch.setattr(control, "open_program", lambda app_id: done.append(("open", app_id)))
    monkeypatch.setattr(control, "power_actions", lambda: ["lock", "sleep", "restart", "shutdown"])
    monkeypatch.setattr(control, "do_power", lambda action: done.append(("power", action)))
    window = {"id": "10-1", "title": "Carta - Bloco de Notas", "program": "notepad"}
    window |= {"active": False, "minimized": False, "own": False}
    monkeypatch.setattr(desktop, "list_windows", lambda: [dict(window)])
    monkeypatch.setattr(
        desktop, "ACTIONS", {name: lambda item, name=name: done.append((name, item)) for name in desktop.ACTIONS}
    )
    return done


@pytest.fixture(autouse=True)
def pretend_places(monkeypatch, tmp_path_factory):
    """The tests must never look for rubbish in the folders of this computer, much less delete it or change Windows."""
    from taskfy.integrations.system import administrator, boost, cleaner, space
    from taskfy.integrations.system.places import Places

    home = tmp_path_factory.mktemp("pessoa")
    local, roaming, windows = home / "AppData/Local", home / "AppData/Roaming", home / "Windows"
    for folder in (local / "Temp", roaming, windows / "Temp", home / "Downloads"):
        folder.mkdir(parents=True)
    done: list = []
    monkeypatch.setattr(
        Places, "real", classmethod(lambda cls, *ours: cls(home, local / "Temp", local, roaming, windows, (home / "Programas",), ours))
    )
    monkeypatch.setattr(cleaner, "bin_size", lambda: (0, 0))
    monkeypatch.setattr(space, "_move_to_trash", lambda path: done.append(("trash", path.name)) or True)
    monkeypatch.setattr(cleaner, "empty_bin", lambda: done.append("bin"))
    monkeypatch.setattr(boost, "startup_entries", lambda: [boost.StartupEntry("Exemplo", "exemplo.exe", True, True, "Run")])
    monkeypatch.setattr(boost, "is_on", lambda tweak: tweak.key in done)
    monkeypatch.setattr(boost, "set_on", lambda tweak, on: done.append(tweak.key) if on else done.remove(tweak.key))
    monkeypatch.setattr(boost, "set_startup", lambda entry, on: done.append((entry.name, on)))
    monkeypatch.setattr(boost, "_powershell", lambda: home / "nao-existe.exe")
    monkeypatch.setattr(administrator, "run", lambda path, parameters: done.append((path.name, parameters)) or 0)
    return done


@pytest.fixture(autouse=True)
def pretend_screen(monkeypatch):
    """The tests must never see the screen, move the mouse, type or listen on the computer that runs them."""
    import numpy as np

    from taskfy.integrations.system import full_access, hands, loopback, screen

    class Pretend:
        monitors = [screen.Monitor(0, 0, 640, 384, True), screen.Monitor(640, 0, 320, 320)]
        picture = np.full((384, 640, 4), 90, np.uint8)
        cursor = (320, 96)
        pointer = "arrow"
        locked = administrator = False
        done: list = []
        open = 0
        owner = 0  # The program of the window in front and under the mouse.

    pretend = Pretend()
    pretend.done = []

    class Grabber:
        def __init__(self, monitor):
            self.monitor = monitor
            pretend.open += 1

        def grab(self):
            return pretend.picture[: self.monitor.height, : self.monitor.width]

        def close(self):
            pretend.open -= 1

    class Listener:
        failed = False

        def __init__(self):
            pretend.done.append("listen")

        def after(self, seen, wait=1.0):
            return seen + 1, b"\1\0\2\0" * 100

        def close(self):
            pretend.done.append("deaf")

    def send(items):
        pretend.done += items
        return len(items)

    monkeypatch.setattr(screen, "monitors", lambda: list(pretend.monitors))
    monkeypatch.setattr(screen, "cursor", lambda: pretend.cursor)
    monkeypatch.setattr(screen, "out_of_reach", lambda: pretend.locked)
    monkeypatch.setattr(screen, "front_is_administrator", lambda: pretend.administrator)
    monkeypatch.setattr(screen, "owner_at", lambda x, y: pretend.owner)
    monkeypatch.setattr(screen, "front_owner", lambda: pretend.owner)
    monkeypatch.setattr(screen, "stay_awake", lambda: None)
    monkeypatch.setattr(screen, "Grabber", Grabber)
    monkeypatch.setattr(screen, "open_grabber", Grabber)
    monkeypatch.setattr(screen, "pointer", lambda: pretend.pointer)
    monkeypatch.setattr(loopback, "Listener", Listener)
    monkeypatch.setattr(hands, "send", send)
    monkeypatch.setattr(hands, "_whole_desktop", lambda: (0, 0, 960, 384))
    monkeypatch.setattr(hands, "_swapped", lambda: False)
    # Neither the full access of this computer nor the question of Windows.
    monkeypatch.setattr(full_access, "state", full_access.State)
    monkeypatch.setattr(full_access._Pipe, "open", lambda: None)
    monkeypatch.setattr(full_access, "_as_administrator", lambda *words: pretend.done.append(words) or True)
    return pretend


@pytest.fixture(autouse=True)
def asked_outside(monkeypatch):
    """The tests must never open a game, change the wallpaper, or sign in on the computer that runs them."""
    from taskfy.core.services import spotify_service
    from taskfy.integrations import wallpaper_engine
    from taskfy.integrations.steam import library

    done: list[tuple] = []
    monkeypatch.setattr(library, "find_steam", lambda: None)
    monkeypatch.setattr(library, "ask_steam", lambda command, number: done.append((command, number)))
    monkeypatch.setattr(wallpaper_engine, "running", lambda folder: None)
    monkeypatch.setattr(wallpaper_engine, "start", lambda folder: done.append(("start",)))
    monkeypatch.setattr("webbrowser.open", lambda address: done.append(("browser", address)))
    monkeypatch.setattr(spotify_service, "open_program", lambda: done.append(("spotify",)))
    return done


@pytest.fixture(autouse=True)
def said(monkeypatch):
    """The computer must not speak because of a test."""
    from taskfy.ui import voice

    done: list[str] = []
    monkeypatch.setattr(voice.Speaker, "say", lambda self, text: done.append(text) or True)
    monkeypatch.setattr(voice.Speaker, "growl", lambda self, text, volume: done.append(text) or True)
    return done


@pytest.fixture(autouse=True)
def quiet_world(monkeypatch):
    """The globe must not ask the sites for data because of a test."""
    from taskfy.integrations.world import client

    def offline(*_args):
        raise client.OfflineError("Sem conexão com o site.")

    monkeypatch.setattr(client, "get", offline)


@pytest.fixture(autouse=True)
def far_from_discord(monkeypatch):
    """The tests must never speak with the Discord of the computer that runs them."""
    from uuid import uuid4

    from taskfy.integrations import discord

    pipe = rf"\\.\pipe\taskfy-teste-{uuid4().hex}-{{}}"
    monkeypatch.setattr(discord, "PIPE", pipe)

    def offline(*_args, **_kwargs):
        raise discord.IntegrationUnavailableError("Os testes não usam a internet.")

    monkeypatch.setattr(discord, "_ask_token", offline)
    return pipe


def pytest_sessionfinish():
    """Without a screen, Qt keeps what was copied until after Python has ended, and then falls while deleting it."""
    import sys

    if "PySide6.QtGui" not in sys.modules:
        return
    from PySide6.QtGui import QGuiApplication

    if QGuiApplication.instance() and QGuiApplication.platformName() == "offscreen":
        QGuiApplication.clipboard().clear()
