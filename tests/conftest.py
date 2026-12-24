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
    from taskfy.core.services import agent_service
    from taskfy.integrations.agents import engines

    monkeypatch.setattr(engines, "find_program", lambda name: "")
    monkeypatch.setattr(agent_service, "find_program", lambda name: "")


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
def pretend_screen(monkeypatch):
    """The tests must never see the screen, move the mouse, type or listen on the computer that runs them."""
    import numpy as np

    from taskfy.integrations.system import hands, loopback, screen

    class Pretend:
        monitors = [screen.Monitor(0, 0, 640, 384, True), screen.Monitor(640, 0, 320, 320)]
        picture = np.full((384, 640, 4), 90, np.uint8)
        cursor = (320, 96)
        locked = administrator = False
        done: list = []
        open = 0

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
    monkeypatch.setattr(screen, "stay_awake", lambda: None)
    monkeypatch.setattr(screen, "Grabber", Grabber)
    monkeypatch.setattr(loopback, "Listener", Listener)
    monkeypatch.setattr(hands, "send", send)
    monkeypatch.setattr(hands, "_whole_desktop", lambda: (0, 0, 960, 384))
    monkeypatch.setattr(hands, "_swapped", lambda: False)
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
