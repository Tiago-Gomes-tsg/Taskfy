from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.services import routine_service
from taskfy.integrations.system import control
from taskfy.integrations.wallpaper_engine import Wallpaper
from taskfy.link.errors import LinkError
from taskfy.ui.control_remote import ALLOWED
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.dialogs.routine_dialog import RoutineDialog
from taskfy.ui.windows.main_window import MainWindow
from tests.test_control import remote  # noqa: F401
from tests.test_link_ui import pair_of, wait  # noqa: F401

PROGRAMS = [{"id": f"app!{name}", "name": name} for name in ("Discord", "Notepad", "Steam")]


@pytest.fixture(autouse=True)
def programs(monkeypatch):
    monkeypatch.setattr(control, "programs", lambda: [dict(item) for item in PROGRAMS])
    monkeypatch.setattr(routine_service, "WALLPAPER_REST", 0)


def give_wallpapers(service, *, is_open: bool) -> list:
    """A Wallpaper Engine that only takes notes."""
    done: list = []
    papers, state = service.papers, {"open": is_open}
    papers.wallpapers = lambda: [Wallpaper(f"w/{n}", f"Papel {n}", "scene", Path(), None) for n in range(3)]
    papers.is_open = lambda: state["open"]
    papers.open_program = lambda: (done.append("start"), state.update(open=True))
    papers.use = lambda key, monitor=0: done.append((key, monitor))
    return done


@pytest.fixture()
def service(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path)).routine_service


def test_every_step_is_done(service, controlled):
    papers = give_wallpapers(service, is_open=False)
    control.set_muted(True)
    made = service.save(name=" Modo  jogo ", programs=["app!Steam", "app!Discord", "app!Steam"], volume=70, wallpaper="w/1")
    assert service.routines() == [made]
    assert made.summary() == "Abre Steam e Discord, volume em 70%, papel de parede Papel 1"
    assert service.run(made.id, 2) == []
    assert controlled == [("open", "app!Steam"), ("open", "app!Discord")]
    assert control.sound() == {"volume": 70, "muted": False}
    assert papers == ["start", ("w/1", 0), ("w/1", 1)]


def test_one_failure_does_not_stop_the_rest(service, controlled, monkeypatch):
    give_wallpapers(service, is_open=False)
    made = service.save(name="Tudo", programs=["app!Steam", "app!Discord"], volume=10, wallpaper="w/0")
    monkeypatch.setattr(routine_service, "WALLPAPER_WAIT", 0)
    service.papers.open_program = lambda: None
    monkeypatch.setattr(control, "programs", lambda: PROGRAMS[:1])

    def silent(_value):
        raise TaskfyError("sem saída de som.")

    monkeypatch.setattr(control, "set_volume", silent)
    assert service.run(made.id) == [
        "Volume: sem saída de som.",
        "Steam: não está mais instalado.",
        "Papel de parede: O Wallpaper Engine não abriu a tempo.",
    ]
    assert controlled == [("open", "app!Discord")]


def test_only_what_the_computer_offered(service):
    for values, error in (
        ({"programs": ["C:\\Windows\\cmd.exe"]}, NotFoundError),
        ({"wallpaper": "../x"}, NotFoundError),
        ({"volume": 101}, ValidationError),
        ({"volume": 5, "icon": "../x"}, ValidationError),
        ({}, ValidationError),
        ({"programs": [f"p{n}" for n in range(13)]}, ValidationError),
        ({"volume": 5, "name": " "}, ValidationError),
        ({"volume": 5, "routine_id": "outra"}, NotFoundError),
    ):
        with pytest.raises(error):
            service.save(**{"name": "Rotina"} | values)
    assert service.routines() == []


def test_edit_keeps_place_and_missing_programs(service, monkeypatch):
    first = service.save(name="Jogo", programs=["app!Steam"])
    service.save(name="Estudo", volume=20)
    with pytest.raises(ValidationError, match="Já existe"):
        service.save(name="jógo", volume=1)
    monkeypatch.setattr(control, "programs", list)  # Windows did not answer.
    service.save(name="Jogos", programs=["app!Steam"], volume=5, routine_id=first.id)
    assert [item.name for item in service.routines()] == ["Jogos", "Estudo"]
    service.remove(first.id)
    assert [item.name for item in service.routines()] == ["Estudo"]
    with pytest.raises(NotFoundError):
        service.run(first.id)


def test_one_at_a_time_and_strange_settings(service):
    made = service.save(name="Som", volume=5)
    with service._running, pytest.raises(ValidationError, match="Outra rotina"):
        service.run(made.id)
    assert service.run(made.id) == []
    for text in ("{", "[1]", '[{"id": 1}]'):
        service.settings.set("routines", text)
        assert service.routines() == []


# Window


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.show()
    window.show_page("routines")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    window.deleteLater()


def form(window) -> RoutineDialog:
    wait(lambda: window.findChild(RoutineDialog))
    return window.findChild(RoutineDialog)


def test_create_from_a_model_use_edit_and_remove(window, controlled):
    page, service = window.pages["routines"], window.services.routine_service
    assert page.empty.isVisible()
    page.models[0].click()
    dialog = form(window)
    # Only the suggested programs that this computer has are marked.
    assert dialog.values() == {
        "name": "Modo jogo", "icon": "gamepad", "programs": ["app!Discord", "app!Steam"], "volume": 70, "wallpaper": "",
        "scene": "", "record": "", "mic": "", "home": [],
    }  # fmt: skip
    dialog.search.setText("note")
    assert [dialog.programs.item(n).isHidden() for n in range(3)] == [True, True, False]
    dialog.programs.item(0).setCheckState(Qt.CheckState.Unchecked)
    dialog.name.setText("")
    dialog.submitted.emit()
    assert dialog.notice.isVisible() and not service.routines()
    dialog.name.setText("Jogar")
    dialog.submitted.emit()
    [made] = service.routines()
    assert [item["name"] for item in made.programs] == ["Steam"] and not page.empty.isVisible()

    page.use_buttons[made.id].click()
    assert not page.use_buttons[made.id].isEnabled()
    wait(lambda: not window.routine_runner.running)
    assert controlled == [("open", "app!Steam")] and page.use_buttons[made.id].isEnabled()

    page.remove(made)
    window.findChild(ConfirmDialog).confirmed.emit()
    assert not service.routines() and page.empty.isVisible()


def test_what_failed_stays_on_the_page(window, monkeypatch):
    service = window.services.routine_service
    made = service.save(name="Jogar", programs=["app!Steam"])
    monkeypatch.setattr(control, "programs", lambda: PROGRAMS[:1])
    window._run_command(f"routine:{made.id}")
    wait(lambda: not window.routine_runner.running)
    assert window.routine_runner.problems[made.id] == ["Steam: não está mais instalado."]
    window.show_page("routines")
    shown = [item.text() for item in window.pages["routines"].findChildren(QLabel)]
    assert any("Steam: não está mais instalado." in text for text in shown)


def test_a_typed_wallpaper_must_be_in_the_list(window):
    service = window.services.routine_service
    give_wallpapers(service, is_open=True)
    made = service.save(name="Papel", wallpaper="w/2")
    window.pages["routines"].edit(made)
    dialog = form(window)
    assert dialog.values()["wallpaper"] == "w/2"
    dialog.wallpaper.setEditText("nada disso")
    dialog.submitted.emit()
    assert "da lista" in dialog.notice.text()
    dialog.wallpaper.setEditText("papel 1")
    dialog.submitted.emit()
    assert service.routines()[0].wallpaper == {"id": "w/1", "title": "Papel 1"}


# Other devices and the agent


def test_another_device_uses_and_changes(remote, controlled):  # noqa: F811
    window, _pc, _notebook, ask = remote
    settings = window.services.settings_service
    settings.set_bool(ALLOWED, False)
    with pytest.raises(LinkError):
        ask("GET", "/controle/rotinas")
    settings.set_bool(ALLOWED, True)
    options = ask("GET", "/controle/rotinas/opcoes")
    assert options["programs"] == PROGRAMS and options["wallpapers"] == [] and len(options["models"]) == 2
    save = {"action": "save", "name": "Jogar", "icon": "gamepad", "programs": ["app!Steam"], "volume": 30}
    [made] = ask("POST", "/controle/rotinas", save)["routines"]
    assert made["summary"] == "Abre Steam, volume em 30%"
    assert ask("POST", "/controle/rotinas", {"action": "run", "id": made["id"]}) == {"problems": []}
    assert controlled == [("open", "app!Steam")] and control.sound()["volume"] == 30
    for bad in (save | {"programs": ["cmd.exe"]}, save | {"programs": "x"}, save | {"volume": "x"}, {"action": "format"}):
        with pytest.raises(LinkError):
            ask("POST", "/controle/rotinas", bad)
    assert ask("POST", "/controle/rotinas", {"action": "remove", "id": made["id"]}) == {"routines": []}


def test_the_agent_uses_a_routine(window, controlled):
    window.services.routine_service.save(name="Modo jogo", programs=["app!Steam"])
    hands = window.agent_hands
    assert hands.listar_rotinas() == "Modo jogo: Abre Steam"
    assert hands.usar_rotina("jogo") == "Modo jogo: tudo pronto."
    assert controlled == [("open", "app!Steam")]
    with pytest.raises(NotFoundError):
        hands.usar_rotina("formatar")
