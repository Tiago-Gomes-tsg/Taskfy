from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import local_today, utc_now
from taskfy.integrations.agents.tools_server import ToolBox
from tests.test_workout_tasks import app, due, make, ticks, total  # noqa: F401


@pytest.fixture
def options(app):  # noqa: F811
    gym = app.gym_service
    app.other = gym.save_exercise("Exercício gama", "Peito")
    app.third = gym.save_exercise("Exercício delta", "Peito", "time")
    app.item = next(item for item, exercise in gym.items(app.workout) if exercise.id == app.bench)
    gym.set_options(app.item.id, [app.other, app.third])
    return app


def test_the_sets_of_an_option_count_as_the_planned_ones(options):
    app, gym = options, options.gym_service  # noqa: F811
    task = make(app, "Exercício alfa", "Exercício beta", **due())
    gym.log(app.bench, 10, 20, app.workout)
    gym.log(app.other, 10, 14, app.workout)
    assert ticks(app, task) == [True, False]
    assert app.workout_end.training().missing_text == "Exercício beta (0 de 1 séries)"
    gym.log(app.plank, 60, 0, app.workout)
    assert app.task_service.get(task.id).status == "done" and total(app) == 3
    assert {item.name for item in app.gym_report.report("day", local_today()).exercises} == {"Exercício alfa", "Exercício beta", "Exercício gama"}


def test_a_step_may_name_the_option(options):
    app = options  # noqa: F811
    task = make(app, "Exercício gama", "Exercício beta", **due())
    app.gym_service.log(app.bench, 10, 20, app.workout)
    app.gym_service.log(app.bench, 10, 20, app.workout)
    assert ticks(app, task) == [True, False]


def test_an_exercise_has_one_place_in_a_workout(options):
    app, gym = options, options.gym_service  # noqa: F811
    beta = next(item for item, exercise in gym.items(app.workout) if exercise.id == app.plank)
    for item, wanted in ((beta.id, [app.other]), (beta.id, [app.bench]), (app.item.id, [app.bench])):
        with pytest.raises(ValidationError):
            gym.set_options(item, wanted)
    with pytest.raises(ValidationError):
        gym.add_item(app.workout, app.other, 3, 10)
    gym.set_options(app.item.id, [app.third, app.other])
    assert [item.id for item in gym.options(app.workout)[app.bench]] == [app.third, app.other]
    # What two devices did at the same time does not count twice.
    gym.gym.save_option(None, item_id=beta.id, exercise_id=app.other, position=5)
    assert gym.places(app.workout)[app.other] == app.bench
    gym.remove_exercise(app.other)
    assert [item.id for item in gym.options(app.workout)[app.bench]] == [app.third]
    gym.remove_item(app.item.id)
    assert not gym.options(app.workout) and not gym.gym.options()


def ago(app, seconds):  # noqa: F811
    timer = app.cardio_service.now()
    app.cardio_service._keep(replace(timer, started_at=(utc_now() - timedelta(seconds=seconds)).isoformat(timespec="seconds")))


def test_the_timer_goes_on_alone_and_ends_as_a_set(app):  # noqa: F811
    gym, cardio = app.gym_service, app.cardio_service
    run = gym.save_exercise("Exercício ômega", "Cardio", "time")
    gym.save_workout("Fictício", [], app.workout, cardio=(20, 30))
    with pytest.raises(ValidationError):
        cardio.start(app.bench)
    cardio.start(run, 1200, app.workout)
    with pytest.raises(ValidationError):
        cardio.start(app.plank)
    ago(app, 700)
    assert 700 <= cardio.now().elapsed <= 702
    cardio.pause()
    assert cardio.now().paused_at
    cardio.pause()
    assert not cardio.now().paused_at
    assert 700 <= cardio.finish() <= 703 and cardio.now() is None
    training = app.workout_end.training()
    assert training.cardio == (11, 20) and "cardio (11 de 20 min)" in training.missing_text and training.minutes == 11
    cardio.start(run)
    cardio.discard()
    assert total(app) == 1


def test_the_agent_makes_the_options_and_uses_the_timer(app):  # noqa: F811
    tools, gym = ToolBox(app), app.gym_service
    tools.montar_treino("Fictício", exercicios=[{"nome": "Exercício alfa", "opcoes": ["Exercício novo", "Esteira"]}])
    names = [(item.name, item.muscle, item.kind) for item in gym.options(app.workout)[app.bench]]
    assert names == [("Exercício novo", "Peito", "weight"), ("Esteira", "Cardio", "time")]
    seen = tools.ver_academia()
    assert "Opções no lugar dele: Exercício novo; Esteira." in seen and "Fora dos treinos" not in seen
    tools.montar_treino("Fictício", exercicios=[{"nome": "Exercício alfa", "series": 2}])
    assert len(gym.options(app.workout)[app.bench]) == 2
    tools.montar_treino("Fictício", exercicios=[{"nome": "Exercício alfa", "opcoes": ["Esteira"]}])
    assert [item.name for item in gym.options(app.workout)[app.bench]] == ["Esteira"]
    gym.save_workout("Fictício", [local_today().weekday()], app.workout)
    with pytest.raises(ValidationError):
        tools.registrar_serie("Exercício alfa")
    with pytest.raises(ValidationError):
        tools.registrar_serie("Esteira", cronometro="pausar")
    assert "meta de 20min" in tools.registrar_serie("Esteira", 1200, cronometro="comecar")
    ago(app, 65)
    assert "em pausa" in tools.registrar_serie("Esteira", cronometro="pausar")
    assert "Cronômetro contando agora: Esteira" in tools.ver_academia()
    assert "em pausa" not in tools.registrar_serie("Esteira", cronometro="continuar")
    assert "Registrado em Esteira: 1:0" in tools.registrar_serie("Esteira", cronometro="terminar")
    assert gym.sets_on(local_today()).popitem()[1][0].workout_id == app.workout
    tools.montar_treino("Fictício", exercicios=[{"nome": "Exercício alfa", "opcoes": []}])
    assert not gym.options(app.workout)


def test_switching_and_timing_on_the_page(options):
    pytest.importorskip("PySide6")
    from PySide6.QtWidgets import QApplication, QPushButton

    from taskfy.ui.pages.gym_page import GymPage

    app = options  # noqa: F811
    qt = QApplication.instance() or QApplication([])
    app.gym_service.save_workout("Fictício", [local_today().weekday()], app.workout, cardio=(20, 0))
    page = GymPage(app)
    page.refresh()

    def press(name):
        next(item for item in page.findChildren(QPushButton) if name in (item.text(), item.toolTip()) and item.isEnabled()).click()
        qt.processEvents()

    press("Próxima opção")
    assert app.other in page.inputs and app.bench not in page.inputs
    page.inputs[app.other].reps.setValue(10)
    page.log(app.other, app.workout)
    page.instead.clear()
    page.refresh()
    assert app.other in page.inputs  # What was done last stays in front.
    press("Começar cardio")
    press("Continuar")
    assert app.cardio_service.now().goal == 1200
    told = []
    page.time_up.connect(told.append)
    ago(app, 1201)
    page.show_big()
    assert told == ["20min de Esteira."] and page.time_labels[0].text().startswith("20:0") and page.big.time.text.startswith("20:0")
    press("Pausar")
    page.finish_timer()
    qt.processEvents()
    assert not app.cardio_service.now() and app.gym_service.cardio_on(local_today()) >= 1200
    page.edit_options(app.item.id, app.gym_service.exercise(app.bench))
    press("Tirar Exercício gama")
    assert [item.id for item in app.gym_service.options(app.workout)[app.bench]] == [app.third]
    page.close()
    qt.processEvents()
