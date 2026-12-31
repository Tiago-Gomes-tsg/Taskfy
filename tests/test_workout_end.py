from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import local_now, local_today
from taskfy.integrations.agents.tools_server import ToolBox
from tests.test_workout_tasks import app, due, make, ticks, total  # noqa: F401


def test_finishing_completes_the_task_without_inventing_sets(app):  # noqa: F811
    task = make(app, "Exercício alfa", "Exercício beta", **due())
    end, gym = app.workout_end, app.gym_service
    with pytest.raises(ValidationError):
        end.finish(app.workout)
    gym.log(app.bench, 10, 22, app.workout)
    training = end.finish(app.workout)
    assert (training.finished, training.sets, training.volume, training.title) == (True, 1, 220, "Treino Fictício")
    assert training.missing_text == "Exercício alfa (1 de 2 séries); Exercício beta (0 de 1 séries)"
    assert app.task_service.get(task.id).status == "done" and ticks(app, task) == [False, False] and total(app) == 1
    assert end.finish(app.workout).said and len(gym.gym.ends()) == 1


def test_finished_can_be_corrected_and_reopened(app):  # noqa: F811
    end, gym = app.workout_end, app.gym_service
    gym.log(app.bench, 10, 22, app.workout)
    end.finish()
    [item] = gym.today()[app.bench]
    gym.change_set(item, 8, 24)
    assert end.training().volume == 192 and end.training().said
    assert end.reopen() and not end.training().finished and total(app) == 1
    assert not end.reopen()
    end.finish()
    gym.remove_set(item.id)  # Without a set there is no training.
    assert end.training() is None and gym.end_of(local_today()) is None


def test_the_day_that_ends_finishes_it(app):  # noqa: F811
    gym, yesterday = app.gym_service, local_today() - timedelta(days=1)
    for minute, reps in ((0, 10), (25, 9)):
        done = datetime.combine(yesterday, time(18, minute)).astimezone().isoformat(timespec="seconds")
        gym.gym.save_set(None, exercise_id=app.bench, workout_id=app.workout, weight=22, reps=reps, done_at=done)
    training = app.workout_end.training(yesterday)
    assert (training.finished, training.said, training.sets, training.minutes, training.missing) == (True, False, 2, 25, [])
    assert app.workout_end.training() is None
    tools = ToolBox(app)
    assert "finalizado" in tools.ver_academia(yesterday.isoformat())
    assert "corrigida: 24 kg × 9" in tools.corrigir_serie("Exercício alfa", 2, carga=24, dia=yesterday.isoformat())
    assert "Apagada a 1ª" in tools.apagar("serie", "Exercício alfa", 1, yesterday.isoformat())
    assert app.workout_end.training(yesterday).volume == 216


def test_the_agent_finishes_and_reopens(app):  # noqa: F811
    tools = ToolBox(app)
    with pytest.raises(ValidationError):
        tools.finalizar_treino()
    app.gym_service.log(app.bench, 10, 22, app.workout)
    assert "O treino de hoje está em aberto" in tools.ver_academia()
    said = tools.finalizar_treino("fictício")
    assert said.startswith("Treino Fictício finalizado.") and "Ficou faltando" in said
    assert "O treino de hoje está finalizado" in tools.ver_academia()
    app.gym_service.save_workout("Fictício", [local_today().weekday()], app.workout)
    assert "Você finalizou" in app.briefing_service._gym(local_now()).text
    assert "aberto de novo" in tools.finalizar_treino(reabrir=True)


def test_finishing_on_the_page(app):  # noqa: F811
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QPushButton

    from taskfy.ui.pages.gym_page import GymPage

    qt = QApplication.instance() or QApplication([])
    app.gym_service.save_workout("Fictício", [local_today().weekday()], app.workout)
    page = GymPage(app)
    page.refresh()

    def press(name):
        next(item for item in page.findChildren(QPushButton) if item.text() == name).click()

    assert not any(item.text() == "Finalizar treino" for item in page.findChildren(QPushButton))
    page.log(app.bench, app.workout)
    app.gym_service.log(app.bench, 10, 22, app.workout)
    page.refresh()
    press("Finalizar treino")
    press("Finalizar")
    assert app.workout_end.training().said
    qt.processEvents()
    press("Reabrir treino")
    assert not app.workout_end.training().said
    page.see_training(local_today())
    page.close()
    qt.processEvents()
