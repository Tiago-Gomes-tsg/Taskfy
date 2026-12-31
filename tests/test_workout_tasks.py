from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import local_today
from taskfy.integrations.agents.tools_server import ToolBox


@pytest.fixture
def app(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    gym = services.gym_service
    services.bench = gym.save_exercise("Exercício alfa", "Peito")
    services.plank = gym.save_exercise("Exercício beta", "Abdômen", "time")
    services.workout = gym.save_workout("Fictício", [])
    gym.add_item(services.workout, services.bench, 2, 8, 12)
    gym.add_item(services.workout, services.plank, 1, 60)
    return services


def due(days=0):
    moment = datetime.combine(local_today() + timedelta(days=days), time(23, 59)).astimezone()
    return {"due_type": "datetime", "due_datetime": moment.isoformat(timespec="seconds")}


def make(app, *steps, title="Treino fictício", **fields):
    return app.task_service.create_task({"title": title, "subtasks": list(steps), **fields})


def ticks(app, task):
    return [step.completed for step in app.task_service.list_subtasks(task.id)]


def total(app):
    return sum(len(sets) for sets in app.gym_service.today().values())


STEPS = ("1. Exercício alfa 2x8-12 reps", "Exercício beta: 60 s")


def test_the_sets_tick_the_steps_and_the_last_completes_the_task(app):
    task = make(app, *STEPS, **due())
    first = app.gym_service.log(app.bench, 10, 20, app.workout)
    assert ticks(app, task) == [False, False]
    app.gym_service.log(app.bench, 10, 20, app.workout)
    assert ticks(app, task) == [True, False]
    app.gym_service.remove_set(first)
    assert ticks(app, task) == [False, False]
    app.gym_service.log(app.bench, 10, 20, app.workout)
    app.gym_service.log(app.plank, 60, 0, app.workout)
    assert app.task_service.get(task.id).status == "done"
    assert total(app) == 3


def test_ticking_writes_the_planned_sets_once(app):
    app.gym_service.set_load(app.bench, 30)
    task = make(app, *STEPS, **due())
    step = app.task_service.list_subtasks(task.id)[0]
    for done in (True, False, True):
        app.task_service.set_subtask_completed(step.id, done)
    assert [(item.weight, item.reps) for item in app.gym_service.today()[app.bench]] == [(30, 8)] * 2
    assert app.task_service.get(task.id).status == "todo"
    app.gym_service.log(app.plank, 60, 0, app.workout)
    assert app.task_service.get(task.id).status == "done"


def test_without_a_known_load_nothing_is_made_up(app):
    task = make(app, *STEPS, **due())
    app.task_service.set_subtask_completed(app.task_service.list_subtasks(task.id)[0].id, True)
    assert total(app) == 0
    assert "Exercício alfa" in app.task_service.gym_note(task.id)


def test_completing_writes_everything_and_the_undo_takes_it_back(app):
    app.gym_service.set_load(app.bench, 30)
    task = make(app, *STEPS, recurrence_rule="semanal", **due())
    app.task_service.complete_task(task.id)
    assert total(app) == 3
    app.task_service.undo(task)
    assert total(app) == 0
    app.gym_service.log(app.bench, 5, 10)
    app.task_service.complete_task(task.id)
    assert total(app) == 1  # The person already told what was done.


def test_undoing_something_else_keeps_the_sets(app):
    app.gym_service.set_load(app.bench, 30)
    task = make(app, *STEPS, **due())
    app.task_service.set_subtask_completed(app.task_service.list_subtasks(task.id)[0].id, True)
    before = app.task_service.get(task.id)
    app.task_service.reschedule(task.id, None)
    app.task_service.undo(before)
    assert total(app) == 2


def test_a_late_task_is_fulfilled_by_its_workout_and_never_by_a_tick(app):
    app.gym_service.set_load(app.bench, 30)
    late = make(app, *STEPS, **due(-2))
    step = app.task_service.list_subtasks(late.id)[0]
    app.task_service.set_subtask_completed(step.id, True)
    assert total(app) == 0 and "outro dia" in app.task_service.gym_note(late.id)
    app.task_service.set_subtask_completed(step.id, False)
    for _ in range(2):
        app.gym_service.log(app.bench, 8, 30)  # Free training is not the workout of the late task.
    assert ticks(app, late) == [False, False]
    app.gym_service.log(app.bench, 8, 30, app.workout)
    assert ticks(app, late) == [True, False]


def test_one_more_set_does_not_reach_the_next_task(app):
    task = make(app, *STEPS, recurrence_rule="diaria", **due())
    for _ in range(2):
        app.gym_service.log(app.bench, 8, 30, app.workout)
    app.gym_service.log(app.plank, 60, 0, app.workout)
    following = app.task_service.follow_up(task.id)
    app.gym_service.log(app.bench, 8, 30, app.workout)
    assert ticks(app, following) == [False, False]


def test_other_tasks_are_left_alone(app):
    link = app.workout_tasks.link_of
    assert link(make(app, "Exercício alfa", "Comprar pão", title="Coisas").id) is None
    assert link(make(app, title="Texto fictício").id) is None
    assert link(make(app, "Exercício alfa inclinado", "Exercício beta com peso", title="Coisas").id) is None
    assert link(make(app, *STEPS, title="Hoje").id).workout.id == app.workout
    assert link(make(app, title="Treino: fictício").id).exercises == [app.bench, app.plank]


def test_the_agent_links_a_task_that_exists_without_making_another(app):
    box = ToolBox(app)
    task = make(app, "Alfa no banco", "Alongar", title="Malhar", **due())
    app.task_service.set_subtask_completed(app.task_service.list_subtasks(task.id)[0].id, True)
    told = box.ligar_treino("Fictício", task.id, [{"etapa": "alfa no banco", "exercicio": "Exercício alfa"}])
    steps = app.task_service.list_subtasks(task.id)
    assert [(step.title, step.completed) for step in steps] == [("Exercício alfa", True), ("Alongar", False), ("Exercício beta", False)]
    assert "Exercício beta" in told and len(app.task_service.list_tasks(search="Malhar")) == 1
    assert "Alongar" in box.ver_academia()
    with pytest.raises(ValidationError, match="Já existe"):
        box.ligar_treino("Fictício", prazo=local_today().isoformat())


def test_the_agent_makes_the_task_of_a_workout(app):
    app.gym_service.log(app.plank, 60)
    box = ToolBox(app)
    with pytest.raises(ValidationError, match="prazo"):
        box.ligar_treino("Fictício", repete="semanal")
    box.ligar_treino("Fictício", prazo=local_today().isoformat(), repete="semanal")
    task, link = app.workout_tasks.task_of(app.workout)
    assert (task.title, task.recurrence_rule, link.workout.id) == ("Treino Fictício", "semanal", app.workout)
    assert ticks(app, task) == [False, True]  # What was already trained today.
