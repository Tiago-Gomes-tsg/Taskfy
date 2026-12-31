"""Another workout on one date, what is still missing, the streak and the tasks. Everything here is made up."""

from datetime import date, datetime, time, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.time_utils import local_day
from taskfy.integrations.agents.tools_server import ToolBox

MONDAY = date(2026, 3, 2)
TUESDAY, WEDNESDAY, THURSDAY, FRIDAY, SATURDAY = (MONDAY + timedelta(days=step) for step in range(1, 6))


class App:
    """Three workouts, on Tuesday, Thursday and Saturday, and a clock that the test moves."""

    def __init__(self, services, monkeypatch):
        from taskfy.core.services import gym_service, schedule_service, workout_days, workout_tasks

        self.services, self.gym, self.days = services, services.gym_service, services.workout_days
        self.today = MONDAY
        for module in (gym_service, schedule_service, workout_days, workout_tasks):
            monkeypatch.setattr(module, "local_today", lambda: self.today)
        monkeypatch.setattr(gym_service, "utc_now_iso", lambda: self.moment(self.today))
        self.ids = {}
        for name, weekday in (("Força", 1), ("Mobilidade", 3), ("Resistência", 5)):
            self.ids[name] = self.gym.save_workout(name, [weekday])
            self.gym.add_item(self.ids[name], self.gym.save_exercise(f"Exercício de {name}", "Outro", "reps"), 1, 10)
        with self.gym.gym.scope() as connection:
            connection.execute("UPDATE gym_workouts SET created_at = '2026-02-01T12:00:00+00:00'")
        services.schedule_service.sync_rules(MONDAY)

    @staticmethod
    def moment(day):
        return datetime.combine(day, time(12)).astimezone().isoformat(timespec="seconds")

    def train(self, name, workout=True):
        exercise = next(item.id for item in self.gym.exercises() if item.name.endswith(name))
        self.gym.log(exercise, 10, 0, self.ids[name] if workout else None)

    def shows(self, day):
        found = self.gym.workout_for(day)
        return found.name if found else None

    def missing(self):
        return [(item.workout.name, item.day) for item in self.days.missing()]

    def fire(self):
        return next(item for item in self.services.schedule_service.streaks(self.today) if item.key == "gym")

    def due(self, task_id):
        return local_day(self.services.task_service.get(task_id).due_datetime)


@pytest.fixture
def app(tmp_path, monkeypatch):
    return App(build_services(AppConfig.for_testing(tmp_path)), monkeypatch)


def test_a_swap_is_only_of_its_date_and_can_be_undone(app):
    app.days.swap(TUESDAY, app.ids["Resistência"])
    assert app.shows(TUESDAY) == "Resistência" and app.shows(TUESDAY + timedelta(days=7)) == "Força"
    assert [item.days for item in app.gym.workouts()] == [[1], [3], [5]]
    app.days.swap(TUESDAY, None)
    assert app.shows(TUESDAY) is None and app.days.mark(TUESDAY) == "Descanso no lugar de Treino Força"
    assert app.days.undo(TUESDAY) and app.shows(TUESDAY) == "Força"
    assert not app.days.undo(TUESDAY)
    app.days.swap(TUESDAY, app.ids["Força"])  # The usual one is not a change.
    assert app.gym.gym.days() == [] and app.missing() == []


def test_a_missed_workout_waits_until_it_is_made_up_for(app):
    app.today = TUESDAY
    assert app.missing() == []
    app.today = WEDNESDAY
    assert app.missing() == [("Força", TUESDAY)]
    app.days.swap(WEDNESDAY, app.ids["Força"])
    assert app.missing() == [] and app.days.mark() == "Reposição do Treino Força (terça)"
    app.days.undo(WEDNESDAY)
    assert app.missing() == [("Força", TUESDAY)]
    app.days.make_up(app.ids["Força"], TUESDAY, FRIDAY)
    app.today = SATURDAY  # The new date was missed too, and so was Thursday.
    assert app.missing() == [("Força", TUESDAY), ("Mobilidade", THURSDAY)]
    app.today = FRIDAY + timedelta(days=7)  # By now the usual one came again.
    assert ("Força", TUESDAY) not in app.missing()


def test_the_example_of_two_dates_in_a_row(app):
    """Tuesday is missed, its workout goes to Thursday and Thursday's goes to Friday."""
    app.today = THURSDAY
    app.days.swap(THURSDAY, app.ids["Força"])
    assert app.missing() == [("Mobilidade", THURSDAY)]
    app.days.swap(FRIDAY, app.ids["Mobilidade"])
    assert app.missing() == [] and app.fire().owed == 0
    assert app.days.mark(FRIDAY) == "Reposição do Treino Mobilidade (quinta)"
    for name, day in (("Força", THURSDAY), ("Mobilidade", FRIDAY), ("Resistência", SATURDAY)):
        app.today = day
        app.train(name)
    assert app.missing() == [] and (app.fire().count, app.fire().owed) == (3, 0)
    assert [line.title for line in app.days.week()][3:6] == ["Treino Força", "Treino Mobilidade", "Treino Resistência"]


def test_the_order_of_the_two_swaps_does_not_matter(app):
    app.today = THURSDAY
    app.days.swap(FRIDAY, app.ids["Mobilidade"])
    app.days.swap(THURSDAY, app.ids["Força"])
    assert app.missing() == [] and app.days.mark(FRIDAY) == "Reposição do Treino Mobilidade (quinta)"
    app.days.undo(THURSDAY)
    assert app.missing() == [("Força", TUESDAY)] and app.days.mark(FRIDAY) == "Só nesta data"


def test_moving_a_workout_that_is_still_to_come(app):
    app.today = THURSDAY
    app.days.move(THURSDAY, FRIDAY)
    assert (app.shows(THURSDAY), app.shows(FRIDAY)) == (None, "Mobilidade")
    app.days.move(FRIDAY, SATURDAY + timedelta(days=1))
    assert (app.shows(FRIDAY), app.shows(SATURDAY + timedelta(days=1))) == (None, "Mobilidade")
    assert app.missing() == [("Força", TUESDAY)]
    with pytest.raises(ValidationError):
        app.days.make_up(app.ids["Resistência"], SATURDAY, SATURDAY + timedelta(days=7))


def test_a_workout_let_go_is_a_miss_and_not_a_debt(app):
    app.today = TUESDAY
    app.train("Força")
    app.today = FRIDAY
    assert app.missing() == [("Mobilidade", THURSDAY)] and app.fire().owed == 1
    app.days.dismiss(THURSDAY)
    assert app.missing() == [] and (app.fire().owed, app.fire().grace) == (0, 0)
    with pytest.raises(NotFoundError):
        app.days.dismiss(THURSDAY)
    app.days.undo(THURSDAY)
    assert app.missing() == [("Mobilidade", THURSDAY)]


def test_the_streak_does_not_owe_what_already_has_a_date(app):
    app.today = TUESDAY
    app.train("Força")
    app.today = FRIDAY
    app.days.swap(SATURDAY, app.ids["Mobilidade"])  # Now the one of Saturday has no date.
    assert app.missing() == [("Resistência", SATURDAY)] and app.fire().owed == 1
    app.days.swap(SATURDAY + timedelta(days=1), app.ids["Resistência"])
    assert app.missing() == [] and app.fire().owed == 0


def test_training_on_a_free_day_without_a_swap_also_makes_up(app):
    app.today = WEDNESDAY
    app.train("Força", workout=False)
    assert app.missing() == [("Força", TUESDAY)]
    app.train("Força")
    assert app.missing() == []


def test_a_change_in_the_week_does_not_invent_a_miss(app):
    app.today = FRIDAY
    app.gym.save_workout("Força", [1, 2], app.ids["Força"])
    assert app.missing() == [("Força", TUESDAY), ("Mobilidade", THURSDAY)]


def test_a_removed_workout_leaves_the_date_as_usual(app):
    app.days.swap(TUESDAY, app.ids["Resistência"])
    app.gym.remove_workout(app.ids["Resistência"])
    assert app.shows(TUESDAY) == "Força" and app.days.mark(TUESDAY) == ""
    app.days.week()


def test_the_task_goes_with_its_workout_and_the_next_one_comes_back(app):
    tasks = app.services.task_service

    def make(name, day, **more):
        due = datetime.combine(day, time(19)).astimezone().isoformat(timespec="seconds")
        return tasks.create_task({"title": f"Treino {name}", "subtasks": [f"Exercício de {name}"], "due_type": "datetime", "due_datetime": due, **more}).id

    force, mobility = make("Força", TUESDAY, recurrence_rule="semanal"), make("Mobilidade", THURSDAY)
    app.today = THURSDAY
    app.days.swap(THURSDAY, app.ids["Força"])
    app.days.swap(FRIDAY, app.ids["Mobilidade"])
    assert (app.due(force), app.due(mobility)) == (THURSDAY, FRIDAY)
    app.days.undo(THURSDAY)
    assert (app.due(force), app.due(mobility)) == (TUESDAY, THURSDAY)
    app.days.swap(THURSDAY, app.ids["Força"])
    app.train("Força")
    assert tasks.get(force).status == "done" and tasks.get(mobility).status == "todo"
    assert app.due(tasks.follow_up(force).id).weekday() == 1


def test_the_agent_does_what_the_screen_does(app):
    app.today = THURSDAY
    box = ToolBox(app.services)
    assert "Treinos pendentes: Força, de 2026-03-03" in box.ver_academia()
    assert "Reposição do Treino Força" in box.trocar_treino_do_dia("2026-03-05", "força")
    assert "Pendentes: nenhum" in box.trocar_treino_do_dia("2026-03-06", "Mobilidade")
    seen = box.ver_academia()
    assert "Hoje é Reposição do Treino Força (terça)" in seen and "2026-03-06" in seen
    assert "Voltou ao normal" in box.trocar_treino_do_dia("2026-03-05", desfazer=True)
    assert "Dispensado" in box.trocar_treino_do_dia("2026-03-03", dispensar=True)
    box.trocar_treino_do_dia("2026-03-06", "descanso")
    box.trocar_treino_do_dia("2026-03-08", "Resistência", repoe="2026-03-07")
    assert (app.shows(FRIDAY), app.shows(SATURDAY)) == (None, None)
    for wrong in (("2026-13-01", "Força"), ("amanhã", "Força"), ("2026-03-06", ""), ("2027-03-06", "Força")):
        with pytest.raises(ValidationError):
            box.trocar_treino_do_dia(*wrong)
    with pytest.raises(NotFoundError):
        box.trocar_treino_do_dia("2026-03-06", "Natação")
