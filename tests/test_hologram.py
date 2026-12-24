"""The hologram theme, the eye of the agents and the state it shows."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import numpy as np
import pytest
from PySide6.QtCore import QEventLoop, QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QWidget

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.ui import agent_state, motion
from taskfy.ui.agent_state import TEXTS, AgentState, follow
from taskfy.ui.components.agent_eye import AgentEye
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


def test_the_corner_eye_appears_only_away_from_the_agent_page(window):
    window.show_page("dashboard")
    window.agent_state.show("thinking", source="agent")
    assert not window.eye_corner.isVisible()  # Working is no reason to cover the page.
    window.agent_state.show("waiting", source="agent")
    assert window.eye_corner.isVisible()
    window.eye_corner.clicked.emit()
    assert window.stack.currentWidget() is window.pages["agent"]
    assert not window.eye_corner.isVisible()
    window.show_page("tasks")
    assert window.eye_corner.isVisible()
    window.agent_state.show("idle", source="agent")
    assert not window.eye_corner.isVisible()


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
