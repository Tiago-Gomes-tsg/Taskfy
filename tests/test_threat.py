"""The threat mode: the game, the moment it comes and what must keep it away."""

from __future__ import annotations

import time
import wave

import numpy as np
import pytest
from PySide6.QtCore import QObject, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.ui import motion
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.widgets import open_modal
from taskfy.ui.holo import eye
from taskfy.ui.threat import game as rules
from taskfy.ui.threat import mode, sounds
from taskfy.ui.windows.main_window import MainWindow


def until(check, seconds: float = 15) -> None:
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture()
def window(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(mode, "seconds_away", lambda: 0)
    motion._state.update(on=True)
    services = build_services(AppConfig.for_testing(tmp_path))
    services.settings_service.set("threat.volume", "0")  # A test never makes noise.
    services.settings_service.set("threat.game", "ship")
    created = MainWindow(services)
    created.threat._timer.stop()
    created.show()
    created.activateWindow()
    app.processEvents()
    yield created
    created.threat.stop()
    created.close()
    created.deleteLater()
    app.processEvents()
    close_connections()


# The game


def play(game, seconds: float, **how) -> None:
    for _ in range(int(seconds / rules.STEP)):
        game.step(how.get("move", 0), how.get("fire", False), how.get("goal"))


def test_the_game_can_be_won():
    won = 0
    for seed in range(1, 6):
        game = rules.Game(178, 100, seed)
        for _ in range(60 * 300):
            if game.over:
                break
            near = min((minion.x for minion in game.minions), key=lambda x: abs(x - game.x), default=game.eye_x)
            for shot in game.spits:
                if abs(shot.x - game.x) < 5 and game.y - shot.y < 22:
                    near = game.x + (9 if shot.x < game.x else -9)
            if game.beam_at >= 0 and abs(game.beam_x - game.x) < 8:
                near = game.beam_x + (10 if game.beam_x < 89 else -10)
            game.step(0, True, near)
        won += game.over == "won"
    assert won >= 2


def test_who_does_nothing_loses():
    game = rules.Game(178, 100, 3)
    play(game, 240)
    assert game.over == "lost" and game.lives >= 0


def test_the_ship_stays_inside_and_shoots():
    game = rules.Game(120, 100, 1)
    play(game, 3, move=1, fire=True)
    assert game.x == 116 and "shot" in game.said
    play(game, 1, goal=60)
    assert abs(game.x - 60) < 1


def test_the_beam_warns_before_it_hurts():
    game = rules.Game(120, 100, 1)
    game.beam_wait = 0
    game.step(0, False)
    game.step(0, False)
    game.spits.clear()
    game._spit = 99
    play(game, rules.CHARGE - 0.1)
    assert game.lives == rules.LIVES
    play(game, 0.3)
    assert game.lives == rules.LIVES - 1
    play(game, 0.3)
    assert game.lives == rules.LIVES - 1  # Safe for a moment after being hurt.


def test_the_eye_only_suffers_when_it_is_open():
    game = rules.Game(120, 100, 1)
    game.wave = rules.WAVES - 1
    game._next_wave()
    game.eye_clock = 3.0
    shot = rules.Shot(game.eye_x, game.eye_y, 0, 0)
    assert game._hits_enemy(shot) and game.eye_life == rules.BOSS_LIFE
    game.eye_clock = 1.0
    assert game._hits_enemy(shot) and game.eye_life == rules.BOSS_LIFE - 1


def test_the_drawings_have_the_size_that_is_hit():
    for rows in (rules.SHIP, *(frame for pair in rules.MINIONS for frame in pair)):
        assert {len(row) for row in rows} == {7}


def test_the_furious_eye_is_drawn():
    light, signs, warm = eye.EyeDrawing(60, 24, (8, 14)).draw(eye.RAGE, eye.MENACE, 2.0, 1.0, (0, 0), 1.0, 0.3)
    assert light.shape == signs.shape == warm.shape and np.isfinite(light).all() and light.max() >= 1


# The sounds


def test_the_sounds_are_made_and_never_too_loud(tmp_path):
    files = sounds.write_all(tmp_path)
    assert set(files) == set(sounds.RECIPES)
    for name, file in files.items():
        with wave.open(str(file)) as sound:
            data = np.frombuffer(sound.readframes(sound.getnframes()), "<i2") / 32768
            assert abs(sound.getnframes() / sounds.RATE - sounds.RECIPES[name]["long"]) < 0.01
        assert 0.1 < np.abs(data).max() <= 0.91
    loop = sounds.make("drone")
    assert abs(loop[0] - loop[-1]) < 0.1  # It starts again without a click.


# When it comes


def start(window) -> QWidget:
    window.threat.call(asked=True)
    assert window.threat.show
    return window.threat.show


def test_esc_brings_back_the_page_as_it_was(window):
    window.show_page("tasks")
    field = window.pages["tasks"].search_input
    field.setText("meia fra")
    field.setFocus()
    show = start(window)
    QTest.keyClicks(show, "abc")
    assert field.text() == "meia fra"
    QTest.keyClick(show, Qt.Key.Key_Escape)
    assert not window.threat.active()
    assert field.text() == "meia fra" and window.focusWidget() is field
    assert window.stack.currentWidget() is window.pages["tasks"]


def test_the_button_leaves_and_shortcuts_rest_during_the_game(window):
    show = start(window)
    window.quick_command()
    window.create_task()
    assert not window.centralWidget().findChildren(ModalOverlay)
    show.leave.click()
    assert not window.threat.active()


def test_it_says_that_it_is_a_game_and_plays(window):
    show = start(window)
    assert "jogo" in show.accessibleName()
    QTest.keyClick(show, Qt.Key.Key_Space)  # Whoever knows it can skip the beginning.
    assert show.phase == "play"
    QTest.keyPress(show, Qt.Key.Key_Left)
    before = show.game.x
    until(lambda: show.game.x < before)
    show.grab()
    show.game._lose()
    until(lambda: show.phase == "lost")
    assert show.again.isVisible()
    show.again.click()
    assert show.phase == "play" and not show.game.over


def test_a_real_notice_pauses_it_and_a_dialog_closes_it(window):
    show = start(window)
    window.notify("Tarefa", "Vence agora")
    assert show.paused and window._toast.isVisible()
    QTest.keyClick(show, Qt.Key.Key_Space)
    assert not show.paused
    dialog = open_modal(window, QWidget())
    window.threat.look()
    assert not window.threat.active()
    dialog.close()


def test_another_page_closes_it(window):
    start(window)
    window.show_page("calendar")
    assert not window.threat.active()


def test_it_comes_by_itself_only_after_some_use(window):
    threat = window.threat
    window.show_page("dashboard")
    window.setFocus()
    fewest = mode.PACES["normal"][2]
    threat.chance.random = lambda: 0.0
    threat.pass_time(fewest - 1)
    assert not threat.due
    threat.pass_time(2)
    assert threat.due
    threat.look()
    assert threat.active()
    threat.show.finish()
    assert window._toast.action.text() == "Não aparecer mais"
    window._toast.action.click()
    assert not threat.random_on()
    threat.due = True
    threat.look()
    assert not threat.active()


def test_the_average_time_is_the_one_promised(window):
    threat = window.threat
    threat.chance.seed(5)
    waits = []
    for _ in range(300):
        threat.minutes, threat.due, count = 0.0, False, 0
        while not threat.due:
            threat.pass_time(0.5)
            count += 0.5
        waits.append(count)
    assert min(waits) >= mode.PACES["normal"][2]
    assert abs(sum(waits) / len(waits) - mode.PACES["normal"][1]) < 12


@pytest.mark.parametrize("page", ["focus", "study", "workshop", "security", "agent", "gym"])
def test_it_stays_away_from_what_matters_and_says_so(window, page):
    window.show_page(page)
    window.threat.due = True
    window.threat.look()
    assert not window.threat.active()
    notice = window.threat.notice
    assert notice.isVisible() and "desativado enquanto" in notice.text.text()
    window.show_page("calendar")
    window.threat.due = False
    window.threat.look()
    assert not notice.isVisible()


def test_every_page_it_avoids_exists(window):
    assert all(key in window.pages for key in mode.BUSY_PAGES)


def test_a_running_focus_keeps_it_away_on_any_page(window):
    window.show_page("tasks")
    session = window.services.focus_service.start(None, 25)
    assert "foco" in window.threat.reason()
    window.services.focus_service.pause(session.id)
    assert window.threat.reason() == ""


def test_it_waits_while_something_is_being_written(window):
    window.show_page("tasks")
    field = window.pages["tasks"].search_input
    field.setText("algo")
    field.setFocus()
    window.threat.due = True
    window.threat.look()
    assert not window.threat.active() and window.threat.due
    field.clear()
    window.threat.look()
    assert window.threat.active()


def test_without_animations_it_only_comes_when_called(window):
    motion._state.update(on=False)
    window.show_page("focus")
    window.threat.due = True
    window.threat.look()
    assert not window.threat.active() and not window.threat.notice.isVisible()
    show = start(window)
    assert show.phase == "play"  # Without the page being torn.
    show.grab()


def test_nobody_there_nothing_happens(window, monkeypatch):
    monkeypatch.setattr(mode, "seconds_away", lambda: 999)
    window.show_page("calendar")
    window.threat.due = True
    window.threat.look()
    assert not window.threat.active()


def test_silence_does_not_open_the_sound(window):
    from taskfy.ui.threat.voice import Noise

    noise = Noise(window.services.voice_service, QObject(window))
    called = []
    noise.prepare(0, lambda: called.append(True))
    noise.play("scream")
    noise.say("oi")
    noise.stop()
    assert called and not noise._effects


def test_it_never_starts_while_she_tells_the_day(window, monkeypatch):
    teller, threat = window.day_teller, window.threat
    hushed = []
    monkeypatch.setattr(teller.speaker, "hush", lambda: (hushed.append(True), teller._speaking(False)))
    window.show_page("dashboard")
    window.setFocus()
    teller._speaking(True)
    threat.due = True
    threat.look()
    assert not threat.active() and threat.due and "dia" in threat.reason()
    start(window)  # Whoever asks for it hears one voice at a time.
    assert hushed and not teller.speaking
    window.services.settings_service.set("briefing.told", "")
    assert teller._quiet()  # And the summary does not talk over the game.


def test_the_page_below_never_mixes_with_the_name_of_the_game(window):
    show = start(window)
    show._timer.stop()
    show.mute.hide()
    show._clock = 0.3  # The page is still almost whole.
    show.pause("Pausado")
    seen = []
    for color in (Qt.GlobalColor.white, Qt.GlobalColor.black):
        show._below.fill(color)
        picture = show.grab().toImage()
        plate = show._plate("MODO AMEAÇA · é só um jogo").toAlignedRect().adjusted(2, 2, -2, -2)
        seen.append(picture.copy(plate))
        assert plate.width() > 150
    assert seen[0] == seen[1]
