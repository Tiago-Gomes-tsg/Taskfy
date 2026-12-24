"""Closing the window keeps Taskfy, and the connection of the phone, alive. Leaving for real stops everything."""

from __future__ import annotations

import sys

import pytest
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.integrations.system import startup
from taskfy.link import discovery
from taskfy.link.service import LinkService
from taskfy.ui.tray.system_tray import SystemTray
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def tray(monkeypatch):
    """A tray that exists, as in a real Windows. The tests have none."""
    state = {"there": True, "explained": 0, "asked": []}
    monkeypatch.setattr(SystemTray, "available", lambda self: state["there"])
    monkeypatch.setattr(SystemTray, "explain", lambda self: state.update(explained=state["explained"] + 1))
    monkeypatch.setattr(startup, "set_on", lambda on: state["asked"].append(on))
    return state


@pytest.fixture()
def window(tmp_path, monkeypatch, tray):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    monkeypatch.setattr(LinkService, "_work", lambda self: None)
    monkeypatch.setattr(app, "quit", lambda: None)
    services = build_services(AppConfig.for_testing(tmp_path))
    link = services.link
    link._preferred_port, link._host, link._discovery_port = 0, "127.0.0.1", 0
    link.start()
    window = MainWindow(services)
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()
    app.setQuitOnLastWindowClosed(True)


def test_closing_keeps_the_connection_and_explains_only_once(window, tray):
    window.show()
    assert not QApplication.quitOnLastWindowClosed()
    window.close()
    assert not window.isVisible() and window.services.link.running() and tray["explained"] == 1
    window.open_from_tray()
    window.close()
    assert window.services.link.running() and tray["explained"] == 1


def test_leaving_from_the_tray_stops_all_even_with_the_window_hidden(window, monkeypatch):
    agents = []
    monkeypatch.setattr(window, "_close_agents", lambda: agents.append(1))
    window.show()
    window.close()
    window.tray.menu.actions()[-1].trigger()
    assert window.tray.menu.actions()[-1].text() == "Sair do Taskfy"
    assert not window.services.link.running() and window.force_quit
    window.close()
    assert agents == [1]


def test_there_is_a_way_out_inside_the_program_too(window):
    window._run_command("quit")
    assert not window.services.link.running()


def test_who_turned_it_off_closes_for_real(window):
    window.show()
    window.services.settings_service.set_bool("runtime.keep_running_on_close", False)
    window._sync_runtime_preferences()
    window.close()
    assert not window.services.link.running()


def test_without_a_tray_the_window_does_not_disappear_for_ever(window, tray):
    tray["there"] = False
    window._sync_runtime_preferences()
    window.show()
    window.close()
    assert not window.services.link.running()


def test_windows_turning_off_is_not_held(window):
    window.show()
    window._windows_ends(None)
    window.close()
    assert not window.services.link.running()


def test_opening_with_windows_follows_the_switch(window, tray):
    assert tray["asked"] == []  # Nothing is written in Windows before the person asks.
    page = window.show_page("settings") or window.pages["settings"]
    page.with_windows.setChecked(True)
    page.with_windows.setChecked(False)
    assert tray["asked"] == [True, False]


def test_with_windows_it_waits_for_the_tray_and_then_shows_the_window(window, tray, monkeypatch):
    waits = []
    monkeypatch.setattr(QTimer, "singleShot", lambda _time, _owner, run: waits.append(run))
    window.start_with_windows()
    assert not window.isVisible() and not waits
    tray["there"] = False
    window.start_with_windows(1)
    tray["there"] = True
    waits.pop()()
    assert not window.isVisible() and not waits and window.tray.isVisible()
    tray["there"] = False
    window.start_with_windows(0)
    assert window.isVisible()


@pytest.mark.skipif(sys.platform != "win32", reason="Only Windows has the key")
def test_what_is_written_in_windows(monkeypatch):
    import winreg

    kept = {}

    class Key:
        __enter__ = __exit__ = lambda self, *_args: None

    def delete(_folder, name):
        if name not in kept:
            raise FileNotFoundError
        del kept[name]

    monkeypatch.setattr(winreg, "CreateKeyEx", lambda *_args: Key())
    monkeypatch.setattr(winreg, "SetValueEx", lambda _folder, name, _zero, _kind, value: kept.update({name: value}))
    monkeypatch.setattr(winreg, "DeleteValue", delete)
    assert not startup.set_on(True) and not kept  # From the source nothing is written.
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", r"C:\Meus programas\Taskfy.exe")
    assert startup.set_on(True) and kept == {"Taskfy": r'"C:\Meus programas\Taskfy.exe" --bandeja'}
    assert startup.set_on(False) and startup.set_on(False) and not kept
