from __future__ import annotations

import os
import urllib.request

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.cyber import lessons, rooms, tools_guide
from taskfy.integrations.cyber.practice import query_problem
from taskfy.ui.components.training_rooms import RoomView
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


def test_both_sides_have_rooms_and_every_goal_can_be_reached():
    assert {task.challenge for room in rooms.ROOMS for task in room.tasks} - {""} == {item.key for item in lessons.CHALLENGES}
    assert sum(room.side == rooms.DEFENSE for room in rooms.ROOMS) == 5
    for room in rooms.ROOMS:
        for task in room.tasks:
            assert task.guide and task.hints and task.explain
            assert sum(map(bool, (task.answers, task.challenge, task.check))) == 1


def test_every_room_explains_itself_before_beginning():
    for room in rooms.ROOMS:
        before = dict(room.before)
        assert room.what and room.start and len(room.words) >= 3
        assert all(task.goal in before["O que você vai fazer"] for task in room.tasks)
        assert ("faixa verde" in before["Como saber que terminou"]) == any(task.challenge for task in room.tasks)
        assert all(isinstance(task.guide, tuple) and len(task.guide) >= 2 for task in room.tasks)


def test_the_guide_only_points_to_official_pages_and_teaches_the_first_ones():
    first = [tool.key for tool in tools_guide.TOOLS if tool.install]
    assert first[:3] == ["nmap", "wireshark", "harvester"]
    for tool in tools_guide.TOOLS:
        assert tool.page.startswith("https://") and tool.system
        assert bool(tool.install) == bool(tool.first) == bool(tool.defense) == bool(tool.manual) != bool(tool.later)


def test_study_and_protection_are_apart_and_lead_to_each_other(services):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    window.show_page("cyber")
    page, security = window.pages["cyber"], window.pages["security"]
    page.set_mode("guide")
    _title, steps, toggle = page.guide.tools["nmap"]
    toggle.click()
    assert not steps.isHidden()
    page.practise("lab")
    assert window.stack.currentWidget() is page and page.mode == "lab"
    page.practise("protection")
    assert window.stack.currentWidget() is security and security.mode == "protection"
    page.practise("ports")
    assert security.mode == "pentest" and security.pentest.stack.currentWidget() is security.pentest.panels["ports"][2]
    security.navigate_requested.emit("cyber")
    assert window.stack.currentWidget() is page
    window.force_quit = True
    window.close()
    app.processEvents()


def test_the_answers_are_in_the_files():
    text = rooms.by_key("logs").text
    attacker = [line for line in text.splitlines() if "203.0.113.45" in line]
    assert sum("FALHOU" in line for line in attacker) == 40
    assert "conta=caixa" in next(line for line in attacker if "ENTROU" in line) and "clientes.csv" in attacker[-1]
    for key in ("mail", "startup", "ports"):
        room = rooms.by_key(key)
        assert room.tasks[0].answers[0] in room.text


def test_answers_forgive_case_accents_and_spaces():
    task = rooms.by_key("startup").tasks[2]
    assert rooms.right(task, "  Desligar  a REDE. ") and not rooms.right(task, "formatar") and not rooms.right(task, " ")
    assert rooms.right(rooms.by_key("sqli").tasks[1], "Ponto de interrogação")


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        ("SELECT nome FROM usuarios WHERE nome = ? AND senha = ?", ""),
        ("SELECT nome FROM usuarios WHERE nome = '{nome}' AND senha = '{senha}'", "aspa"),
        ("SELECT nome FROM usuarios WHERE nome = ? AND senha = '{senha}'", "não entendeu"),
        ("SELECT nome FROM usuarios WHERE nome = ? OR senha = ?", "senha errada"),
        ("SELECT nome FROM usuarios WHERE senha = ? AND nome = ?", "ordem"),
        ("DROP TABLE usuarios", "não entendeu"),
        ("oi", "não entendeu"),
    ],
)
def test_a_command_written_by_the_person(command, problem):
    found = query_problem(command)
    assert problem in found and bool(problem) == bool(found)


def test_hints_open_one_by_one_and_the_progress_is_kept(services):
    app = QApplication.instance() or QApplication([])
    service, room = services.security_service, rooms.by_key("logs")
    view = RoomView(service, room, lambda: None, lambda: None)
    first = view.cards[0]
    assert not first.guide.isHidden() and view.defend.isHidden()
    view.set_mode(False)
    assert first.guide.isHidden() and all(hint.isHidden() for hint in first.hints)
    for shown in range(1, len(first.hints) + 1):
        first.help.click()
        assert [hint.isHidden() for hint in first.hints].count(False) == shown and first.explain.isHidden()
    first.help.click()
    assert not first.explain.isHidden() and not first.done
    first.field.setText("192.168.0.10")
    first.confirm.click()
    assert not first.done and service.room_steps(room) == set()
    for item in view.cards:
        item.field.setText(item.task.answers[0])
        item.confirm.click()
        assert item.done and not item.explain.isHidden()
    assert not view.defend.isHidden() and service.room_steps(room) == {0, 1, 2, 3}
    view.filter.setText("203.0.113.45")
    assert len(view.viewer.toPlainText().splitlines()) == 42
    view.deleteLater()
    app.processEvents()


def test_the_training_site_fulfils_a_goal(services, monkeypatch):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(services)
    page = window.pages["cyber"]
    monkeypatch.setattr(page, "open_practice", lambda: None)
    page.service.practice.port = 0
    page.set_mode("lab")
    page.rooms.enter["recon"].click()
    page.room.site.click()
    urllib.request.urlopen(page.service.practice.address + "/painel-antigo", timeout=5).close()
    page._show_practice()
    assert page.room.cards[0].done and not page.room.cards[1].done
    page.close_room()
    assert page.rooms.enter["recon"].text() == "Continuar"
    page.toggle_practice()
    window.force_quit = True
    window.close()
    app.processEvents()
