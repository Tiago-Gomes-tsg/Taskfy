from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services.gym_service import MUSCLES, set_text
from taskfy.core.time_utils import local_today


@pytest.fixture
def gym(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path)).gym_service


def past_set(gym, exercise_id, days, reps, weight):
    moment = (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")
    gym.gym.save_set(None, exercise_id=exercise_id, workout_id=None, weight=weight, reps=reps, done_at=moment)


def test_ready_list_is_valid_and_leaves_out_what_the_person_has(gym):
    ready = gym.ready_exercises()
    for item in ready:
        gym.save_exercise(**item)
    assert len({item["name"] for item in ready}) == len(ready) == len(gym.exercises())
    # The screens group by muscle, so the list has to come in the same order.
    order = [MUSCLES.index(item["muscle"]) for item in ready]
    assert order == sorted(order)
    assert gym.ready_exercises() == []


def test_names_do_not_repeat_even_with_other_accents(gym):
    gym.save_exercise("Tríceps testa", "Tríceps")
    with pytest.raises(ValidationError):
        gym.save_exercise("triceps  TESTA", "Tríceps")


def test_exercise_with_history_is_kept_and_comes_back(gym):
    used, unused = gym.save_exercise("Supino", "Peito"), gym.save_exercise("Remada", "Costas")
    workout = gym.save_workout("A", [])
    gym.add_item(workout, used)
    gym.log(used, 10, 40, workout)
    assert gym.remove_exercise(used) is True
    assert gym.remove_exercise(unused) is False
    assert gym.exercises() == [] and gym.items(workout) == []
    assert gym.save_exercise("supino", "Peito") == used
    assert len(gym.history(used)) == 1


def test_the_kind_does_not_change_after_the_first_set(gym):
    exercise = gym.save_exercise("Prancha", "Abdômen", "time")
    gym.save_exercise("Prancha", "Abdômen", "reps", exercise_id=exercise)
    gym.log(exercise, 20)
    with pytest.raises(ValidationError):
        gym.save_exercise("Prancha", "Abdômen", "time", exercise_id=exercise)


def test_the_workout_of_the_day_and_the_order_of_its_exercises(gym):
    today = local_today()
    workout = gym.save_workout("A", [today.weekday()])
    gym.save_workout("B", [(today.weekday() + 1) % 7])
    assert gym.workout_for().id == workout
    assert gym.workout_for(today + timedelta(days=1)).name == "B"
    assert gym.workout_for(today + timedelta(days=2)) is None

    ids = [gym.save_exercise(name, "Peito") for name in ("Um", "Dois", "Três")]
    items = [gym.add_item(workout, key) for key in ids]
    gym.move_item(workout, items[2], -1)
    gym.move_item(workout, items[0], -1)  # Already the first.
    assert [exercise.name for _item, exercise in gym.items(workout)] == ["Um", "Três", "Dois"]
    with pytest.raises(ValidationError):
        gym.add_item(workout, ids[0])


def test_removing_a_workout_keeps_what_was_done(gym):
    exercise, workout = gym.save_exercise("Supino", "Peito"), gym.save_workout("A", [])
    gym.log(exercise, 10, 40, workout)
    gym.remove_workout(workout)
    assert gym.today()[exercise][0].workout_id is None


@pytest.mark.parametrize(("reps", "weight"), [(0, 40), (1001, 40), (10, -1), (10, 1001)])
def test_impossible_sets_are_refused(gym, reps, weight):
    with pytest.raises(ValidationError):
        gym.log(gym.save_exercise("Supino", "Peito"), reps, weight)


def test_progress_by_day(gym):
    exercise = gym.save_exercise("Supino", "Peito")
    past_set(gym, exercise, 7, 10, 40)
    past_set(gym, exercise, 7, 20, 30)
    gym.log(exercise, 1, 60)
    first, today = gym.history(exercise)
    assert (first.best, first.volume) == (40, 1000)
    assert first.estimate == pytest.approx(53.33, abs=0.01)  # The set of 20 is too long to tell.
    assert today.estimate == 60
    assert gym.last_time(exercise).day == first.day
    assert gym.week().sets == 1 and gym.week().muscles == [("Peito", 1)]


def test_corrected_and_removed_sets(gym):
    exercise = gym.save_exercise("Supino", "Peito")
    gym.log(exercise, 10, 22.5)
    [item] = gym.today()[exercise]
    gym.change_set(item, 12, 25)
    assert [(entry.reps, entry.weight) for entry in gym.today()[exercise]] == [(12, 25)]
    gym.remove_set(item.id)
    assert gym.today() == {}


def test_texts():
    assert set_text("weight", 22.5, 10) == "22,5 kg × 10"
    assert set_text("weight", 100, 5) == "100 kg × 5"
    assert set_text("time", 0, 90) == "1min 30s"


def test_page_logs_a_set_and_keeps_what_was_being_typed(gym, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from types import SimpleNamespace

    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from taskfy.ui.pages.gym_page import GymPage

    app = QApplication.instance() or QApplication([])
    first, second = gym.save_exercise("Supino", "Peito"), gym.save_exercise("Remada", "Costas")
    workout = gym.save_workout("A", [local_today().weekday()])
    gym.add_item(workout, first)
    gym.add_item(workout, second)
    page = GymPage(SimpleNamespace(gym_service=gym))
    page.refresh()
    page.inputs[second].reps.setValue(7)
    field = page.inputs[first].weight
    field.selectAll()
    QTest.keyClicks(field, "22.5")  # A point works like the comma.
    page.log(first, workout)
    [done] = gym.today()[first]
    assert (done.weight, done.reps, done.workout_id) == (22.5, 10, workout)
    assert page.inputs[first].values() == {"weight": 22.5, "reps": 10}
    assert page.inputs[second].values()["reps"] == 7
    for view in page.tabs:
        page.open_view(view)
    page.close()
    app.processEvents()
