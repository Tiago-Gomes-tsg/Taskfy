"""The hologram theme, the eye of the agents and the state it shows."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QEventLoop, QObject, QPoint, Qt, QTimer, Signal
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QPushButton, QWidget

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.core.persona import DEFAULT_NAME
from taskfy.ui import agent_state, motion
from taskfy.ui.agent_state import TEXTS, AgentState, follow
from taskfy.ui.components.agent_eye import AgentEye
from taskfy.ui.components.companion import EVERYWHERE, TALKING, Companion
from taskfy.ui.holo import ascii, eye
from taskfy.ui.themes import theme
from taskfy.ui.windows.main_window import MainWindow


def wait(milliseconds: int) -> None:
    loop = QEventLoop()
    QTimer.singleShot(milliseconds, loop.quit)
    loop.exec()


@pytest.fixture()
def app():
    yield QApplication.instance() or QApplication([])
    theme.use("dark")
    motion._state.update(on=True)


@pytest.fixture()
def window(app, tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    created = MainWindow(services)
    created.show()
    app.processEvents()
    yield created
    created.close()
    created.deleteLater()
    app.processEvents()
    close_connections()


def choose(window, name: str) -> None:
    window.services.profile_service.update_profile(theme_preference=name)
    window.apply_theme()


# State


def test_the_state_that_matters_most_shows(app):
    state = AgentState()
    state.show("thinking", agent="hermes", source="agent")
    state.show("listening", source="voice")
    assert (state.state, state.source) == ("listening", "voice")
    state.show("idle", source="voice")
    assert (state.state, state.agent) == ("thinking", "hermes")
    with pytest.raises(ValueError):
        state.show("dormindo")


def test_the_state_can_be_told_from_a_thread(app):
    state = AgentState()
    where = []
    state.changed.connect(lambda: where.append(threading.current_thread()))
    teller = threading.Thread(target=lambda: state.show("speaking", agent="claude"))
    teller.start()
    teller.join()
    wait(30)
    assert state.state == "speaking"
    assert where == [threading.main_thread()]


def test_an_error_goes_away_by_itself(app):
    state = AgentState()
    state._calm.setInterval(20)
    state.show("error", source="voice")
    assert state.state == "error"
    wait(80)
    assert state.state == "idle"


class FakeRunner(QObject):
    state_changed = Signal(int)
    text_changed = Signal(int, str)
    message_added = Signal(object)

    def __init__(self):
        super().__init__()
        self.live = []

    def open_conversations(self):
        return self.live


def test_the_conversations_tell_the_state(app):
    state, runner = AgentState(), FakeRunner()
    follow(state, runner)
    one = SimpleNamespace(engine="codex", busy=True, asked=[], text="")
    runner.live = [one]
    seen = []
    for change in ({}, {"text": "Oi"}, {"asked": ["apagar?"]}, {"asked": [], "busy": False}):
        vars(one).update(change)
        runner.state_changed.emit(1)
        seen.append((state.state, state.agent))
    assert seen == [("thinking", "codex"), ("speaking", "codex"), ("waiting", "codex"), ("idle", "codex")]
    runner.message_added.emit(SimpleNamespace(role="error"))
    assert state.state == "error"
    runner.state_changed.emit(1)  # The end of the conversation does not hide the error.
    assert state.state == "error"


# Eye


@pytest.mark.parametrize("agent", ["claude", "hermes", "codex", "grok", "desconhecido"])
def test_each_agent_and_state_has_its_own_drawing(app, agent):
    cell = ascii.cell_of(9)
    drawing = eye.EyeDrawing(60, 22, cell)
    shapes = set()
    for state in TEXTS:
        light, signs, warm = drawing.draw(eye.POSES[state], eye.variation_for(agent), 1.0, 0.7, (0, 0), 1, 0.5)
        assert np.isfinite(light).all() and light.shape == signs.shape == warm.shape == (22, 60)
        shapes.add(light.tobytes())
        assert not ascii.compose(light, ascii.rgb("#FF79A8"), cell, signs).isNull()
    assert len(shapes) == len(TEXTS)


def test_the_agents_differ_by_shape_and_not_only_by_colour(app):
    drawing = eye.EyeDrawing(60, 22, ascii.cell_of(9))
    shapes = {
        drawing.draw(eye.POSES["idle"], eye.VARIATIONS[agent], 1.0, 0.7, (0, 0), 1, 0)[0].tobytes()
        for agent in ("claude", "hermes", "codex", "grok")
    }
    assert len(shapes) == 4


def test_the_eye_rests_when_nobody_sees_it(app):
    place = QWidget()
    place.resize(300, 200)
    seen = AgentEye(AgentState(), parent=place)
    seen.resize(260, 150)
    place.show()
    wait(150)
    assert seen._timer.isActive() and seen._picture is not None
    place.hide()
    assert not seen._timer.isActive()


def test_without_animations_the_eye_only_changes_with_the_state(app):
    motion._state.update(on=False)
    state = AgentState()
    still = AgentEye(state)
    still.resize(260, 150)
    still.show()
    wait(60)
    assert not still._timer.isActive()
    before = still.grab().toImage()
    wait(120)
    assert still.grab().toImage() == before
    state.show("waiting")
    assert still.grab().toImage() != before
    assert "confirmação" in still.accessibleName()


# Window


def settled(window) -> Companion:
    wait(120)
    window.companion._stop()
    window.companion.move(window.companion._goal)
    return window.companion


def test_the_eye_goes_with_the_user_to_every_page_without_covering_controls(window):
    window.resize(1280, 760)
    for number in range(14):
        window.services.task_service.create_task({"title": f"Tarefa {number}"})
    for key in window.pages:
        window.show_page(key)
        eye = settled(window)
        page = window.stack.currentWidget()
        shown = [found for found in page.findChildren(AgentEye) if found.isVisible()]
        assert eye.isVisible() != bool(shown), key
        assert window.stack.geometry().contains(eye.geometry()), key
        for control in page.findChildren(QAbstractButton) if eye.isVisible() else ():
            if control.isVisible() and not control.visibleRegion().isEmpty():
                seen = control.visibleRegion().boundingRect().translated(control.mapTo(window.centralWidget(), QPoint()))
                assert not seen.intersects(eye.geometry()), f"{key}: {control.text()}"


def test_the_eye_moves_away_from_what_appears_below_it(window):
    window.show_page("music")
    eye = settled(window)
    before = eye.geometry()
    late = QPushButton("Novo", window.stack.currentWidget())
    late.setGeometry(before.translated(-window.stack.pos()))
    late.show()
    window.activateWindow()
    wait(900)
    settled(window)
    assert not eye.geometry().intersects(before)


def test_without_a_free_place_the_eye_lets_the_mouse_through(window):
    window.show_page("music")
    page = window.stack.currentWidget()
    cover = QPushButton("Tudo", page)
    cover.setGeometry(page.rect())
    cover.show()
    window.companion.review()
    assert window.companion.eye.faint
    assert window.companion.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    cover.hide()
    window.companion.review()
    assert not window.companion.eye.faint


def test_the_user_drags_the_eye_and_it_stays_there(window):
    window.show_page("music")
    eye = settled(window)
    area = eye._area()
    QTest.mousePress(eye, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    QTest.mouseMove(eye, QPoint(20, 20) + QPoint(area.left(), area.center().y()) - eye.pos())
    QTest.mouseRelease(eye, Qt.MouseButton.LeftButton, pos=QPoint(20, 20))
    assert window.stack.currentWidget() is window.pages["music"]  # It was not a click.
    assert settled(window).x() < area.center().x()
    window.show_page("focus")
    assert settled(window).x() < area.center().x()
    QTest.mouseClick(eye, Qt.MouseButton.LeftButton)
    assert window.stack.currentWidget() is window.pages["agent"]


def test_the_eye_grows_to_ask_and_can_be_hidden(window):
    window.show_page("dashboard")
    settled(window)
    window.agent_state.show("waiting", source="agent")
    assert window.companion.size() == TALKING
    window.agent_state.show("idle", source="agent")
    assert window.companion.size() != TALKING
    window.services.settings_service.set_bool(EVERYWHERE, False)
    window.companion.review()
    assert not window.companion.isVisible()
    window.agent_state.show("waiting", source="agent")  # Who waits for an answer is always seen.
    assert window.companion.isVisible()


def test_the_name_changes_everywhere(window):
    window.show_page("settings")
    page = window.pages["settings"]
    assert page.agent_name.text() == window.agent_state.name == DEFAULT_NAME == "Irmã Olho"
    page.agent_name.setText("  Lua   Nova ")
    page.agent_name.editingFinished.emit()
    assert window.agent_state.name == window.services.agent_service.name() == "Lua Nova"
    assert "Lua Nova" in window.companion.toolTip()
    page.agent_name.setText(" ")
    page.agent_name.editingFinished.emit()
    assert window.agent_state.name == DEFAULT_NAME


def test_every_page_opens_in_the_hologram_theme(window, app):
    choose(window, "hologram")
    assert theme.is_hologram()
    for key in ("dashboard", "agent", "tasks", "focus", "music", "games", "spotify", "wallpapers", "trash", "settings"):
        window.show_page(key)
        app.processEvents()
        assert not window.grab().isNull()


def test_other_pages_get_the_theme_when_they_open(window):
    window.show_page("focus")
    window.show_page("dashboard")
    choose(window, "ocean")
    focus = window.pages["focus"]
    assert window.pages["dashboard"].styleSheet() == window.sidebar.styleSheet() == theme.sheet()
    assert focus.styleSheet() != theme.sheet()
    window.show_page("focus")
    assert focus.styleSheet() == theme.sheet()


def test_the_accent_also_colours_the_lines(app):
    theme.use("hologram")
    pink = theme.color("border")
    theme.use("hologram", accent="#7FD7FF")
    assert theme.color("border") != pink
    assert theme.color("primary") == "#7FD7FF"


def test_states_and_texts_match():
    assert set(agent_state.ORDER) == set(TEXTS) == set(eye.POSES)
