from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services.gym_service import (
    MUSCLES,
    NO_DRAWING,
    READY,
    drawing_by_name,
    drawing_of,
    drawings,
    goal_text,
    plan_text,
    rest_text,
    set_text,
)
from taskfy.core.time_utils import local_today


@pytest.fixture
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture
def gym(services):
    return services.gym_service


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


def test_a_greater_load_is_an_achievement_that_can_be_undone(gym):
    service = gym.achievements
    exercise = gym.save_exercise("Supino", "Peito")
    past_set(gym, exercise, 7, 10, 40)
    past_set(gym, exercise, 3, 10, 35)
    assert [item.title for item in service.earned("gym")] == ["Primeiro treino"]  # The first load is where it starts.
    service.fresh("gym")
    gym.log(exercise, 10, 42.5)
    gym.log(exercise, 8, 425)
    [record] = [item for item in service.fresh("gym") if item.undo]
    assert (record.title, record.detail) == ("Supino: 425 kg", "385 kg acima do recorde anterior, de 40 kg")
    service.undo(record, 45)
    assert [item.weight for item in gym.today()[exercise]] == [42.5, 45]
    [record] = [item for item in service.fresh("gym") if item.undo]
    service.undo(record)  # Back to the load of the previous day.
    assert [item.weight for item in gym.today()[exercise]] == [42.5, 35]
    assert [item.title for item in service.fresh("gym") if item.undo] == ["Supino: 42,5 kg"]
    with pytest.raises(ValidationError):
        service.undo(service.earned("gym")[-1])


def test_a_load_written_by_hand(gym):
    exercise = gym.save_exercise("Supino", "Peito")
    past_set(gym, exercise, 7, 10, 40)
    gym.set_load(exercise, 60)
    assert gym.guess(exercise) == (60, 10)
    gym.set_load(exercise, 62.5)  # The same day, the same line.
    [record] = [item for item in gym.achievements.earned("gym") if item.undo]
    assert record.title == "Supino: 62,5 kg"
    gym.achievements.undo(record)
    assert gym.guess(exercise) == (40, 10) and gym.gym.loads() == []
    gym.set_load(exercise, 60)
    gym.achievements.undo(next(item for item in gym.achievements.earned("gym") if item.undo), 50)
    assert [best.value for best in gym.bests()[exercise]] == [40, 50]
    with pytest.raises(ValidationError):
        gym.set_load(gym.save_exercise("Prancha", "Abdômen", "time"), 10)
    assert gym.remove_exercise(exercise) is True


def test_a_goal_of_load_follows_the_exercise(gym):
    exercise = gym.save_exercise("Supino", "Peito")
    gym.achievements.create("gym", "Supino com 60", measure="gym.load", target=60, subject="supino")
    gym.save_exercise("Supino reto", "Peito", exercise_id=exercise)
    past_set(gym, exercise, 2, 5, 45)
    assert gym.achievements.waiting()[0].progress_text == "45 de 60 kg"
    gym.set_load(exercise, 60)
    assert "Supino com 60" in [item.title for item in gym.achievements.earned()]
    gym.achievements.undo(next(item for item in gym.achievements.earned() if item.goal_id is None and item.undo))
    assert [item.title for item in gym.achievements.waiting()] == ["Supino com 60"]


def test_the_next_load_is_suggested_when_all_was_done(gym):
    exercise, workout = gym.save_exercise("Supino", "Peito"), gym.save_workout("A", [])
    gym.add_item(workout, exercise, 2, 10)
    [(item, _exercise)] = gym.items(workout)
    assert gym.suggestion(item) is None
    past_set(gym, exercise, 3, 10, 40)
    assert gym.suggestion(item) is None
    past_set(gym, exercise, 3, 11, 40)
    assert gym.suggestion(item) == 42.5


def test_a_range_of_repetitions_goes_up_at_its_end(gym):
    exercise, workout = gym.save_exercise("Supino", "Peito"), gym.save_workout("A", [])
    item_id = gym.add_item(workout, exercise, 1, 8, 12)
    past_set(gym, exercise, 3, 10, 40)
    [(item, _exercise)] = gym.items(workout)
    assert (item.reps, item.reps_max, gym.suggestion(item)) == (8, 12, None)
    past_set(gym, exercise, 3, 12, 40)
    assert gym.suggestion(item) == 42.5
    gym.plan_item(item_id, 3, 10, 10)  # The same number twice is no range.
    assert gym.items(workout)[0][0].reps_max == 0
    for ends in ((12, 8), (0, 0), (-1, 5)):
        with pytest.raises(ValidationError):
            gym.plan_item(item_id, 3, *ends)
    assert [goal_text(kind, 30, 60) for kind in ("weight", "reps", "time")] == ["30 a 60", "30 a 60 rep.", "30s a 1min"]


def test_what_a_workout_plans(gym):
    workout = gym.save_workout("C", [4], about=" Foco em pernas ", cardio=(10, 15), minutes=(65, 85), calories=(0, 690))
    gym.save_workout("C", [5], workout)  # What is not told stays.
    [item] = gym.workouts()
    assert (item.about, item.days) == ("Foco em pernas", [5])
    assert plan_text(item) == "Cardio de 10 a 15 min, duração de 65 a 85 min, gasto estimado de 690 kcal"
    gym.save_workout("C", [5], workout, cardio=(0, 0), minutes=(0, 0), calories=(0, 0))
    assert plan_text(gym.workouts()[0]) == ""
    with pytest.raises(ValidationError):
        gym.save_workout("C", [5], workout, cardio=(0, 301))
    with pytest.raises(ValidationError):
        gym.save_workout("C", [5], workout, about="a" * 501)


def test_old_exercises_are_offered_their_new_group(gym):
    wrong = {"Rosca de punho": ("Bíceps", "Antebraço"), "Encolhimento": ("Costas", "Trapézio"),
             "Panturrilha sentado": ("Pernas", "Panturrilha"), "Crucifixo inverso": ("Ombros", "Ombro posterior")}  # fmt: skip
    for name, (before, _after) in wrong.items():
        gym.save_exercise(name, before, rest_seconds=60, notes="Leve")
    gym.save_exercise("Crucifixo na máquina", "Peito")
    gym.save_exercise("Encolhimento abdominal", "Abdômen")
    found = gym.misplaced()
    assert {item.name: muscle for item, muscle in found} == {name: after for name, (_before, after) in wrong.items()}
    assert gym.exercise(found[0][0].id).muscle in ("Bíceps", "Costas", "Pernas", "Ombros")  # Nothing moves by itself.
    for item, muscle in found:
        gym.set_muscle(item.id, muscle)
    assert gym.misplaced() == [] and {item.notes for item, _muscle in found} == {"Leve"}


def test_a_database_from_before_gets_the_new_columns(tmp_path):
    config = AppConfig.for_testing(tmp_path)
    gym = build_services(config).gym_service
    gym.add_item(gym.save_workout("A", [0]), gym.save_exercise("Supino", "Peito"), 4, 8)
    with closing(sqlite3.connect(config.db_path)) as db:
        for column in ("about", "cardio", "cardio_max", "minutes", "minutes_max", "calories", "calories_max"):
            db.execute(f"ALTER TABLE gym_workouts DROP COLUMN {column}")
        db.execute("ALTER TABLE gym_items DROP COLUMN reps_max")
        for column in ("rest_max", "drawing"):
            db.execute(f"ALTER TABLE gym_exercises DROP COLUMN {column}")
        db.commit()
    gym = build_services(config).gym_service
    [workout] = gym.workouts()
    [(item, exercise)] = gym.items(workout.id)
    assert (exercise.rest_seconds, exercise.rest_max, exercise.drawing) == (90, 0, "")
    assert (workout.about, workout.days, item.sets, item.reps, item.reps_max) == ("", [0], 4, 8, 0)


def test_photo_and_notes(gym):
    exercise = gym.save_exercise("Aparelho azul", "Peito", notes=" Banco no 4 ")
    gym.save_exercise("Aparelho azul", "Peito", exercise_id=exercise)  # What is not told stays.
    assert gym.exercise(exercise).notes == "Banco no 4"
    gym.set_photo(exercise, b"\xff\xd8\xffabc")
    assert gym.photos() == {exercise: b"\xff\xd8\xffabc"}
    gym.set_photo(exercise, None)
    assert gym.photos() == {}
    with pytest.raises(ValidationError):
        gym.set_photo(exercise, b"<svg>")


def test_every_drawing_is_there_and_no_name_means_two_of_them():
    names = {}
    for item in drawings().values():
        assert item.path.is_file() and item.muscle in MUSCLES and item.about, item.key
        for name in (item.name, *item.words):
            assert drawing_by_name(name) == item, f"{name}: {names.get(name)} e {item.key}"
            names[name] = item.key
    assert len(list(next(iter(drawings().values())).path.parent.glob("*.png"))) == len(drawings())
    assert all(drawing_by_name(item["name"]) for item in json.loads(READY.read_text("utf-8")))


@pytest.mark.parametrize(
    ("name", "drawing"),
    [
        ("Supino reto com halteres", "dumbbell-bench-press"),
        ("SUPINO RETO HALTER", "dumbbell-bench-press"),
        ("Remada curvada ou na máquina", "barbell-row"),
        ("Supino", "bench-press"),
        ("Supino guilhotina", None),  # Alike is not enough.
        ("Aparelho azul", None),
        ("", None),
    ],
)
def test_a_drawing_only_for_a_known_name(name, drawing):
    assert getattr(drawing_by_name(name), "key", None) == drawing


def test_the_drawing_follows_the_name_until_the_person_chooses(gym):
    exercise = gym.save_exercise("Supino reto", "Peito")
    gym.set_photo(exercise, b"\xff\xd8\xffabc")
    assert drawing_of(gym.exercise(exercise)).key == "bench-press"
    gym.save_exercise("Aparelho azul", "Peito", exercise_id=exercise)
    assert drawing_of(gym.exercise(exercise)) is None
    gym.save_exercise("Aparelho azul", "Peito", exercise_id=exercise, drawing="pec-deck")
    gym.save_exercise("Aparelho verde", "Peito", exercise_id=exercise)  # What is not told stays.
    assert drawing_of(gym.exercise(exercise)).key == "pec-deck"
    gym.save_exercise("Supino reto", "Peito", exercise_id=exercise, drawing=NO_DRAWING)
    assert drawing_of(gym.exercise(exercise)) is None
    assert gym.photos() == {exercise: b"\xff\xd8\xffabc"}  # The photo is of the person.
    with pytest.raises(ValidationError):
        gym.save_exercise("Supino reto", "Peito", exercise_id=exercise, drawing="../segredo")


def test_a_range_of_rest(gym):
    exercise = gym.save_exercise("Supino reto", "Peito", rest_seconds=90, rest_max=120)
    assert rest_text(gym.exercise(exercise)) == "1min 30s a 2min"
    gym.save_exercise("Supino reto", "Peito", rest_seconds=60, exercise_id=exercise)  # The end stays.
    assert rest_text(gym.exercise(exercise)) == "1min a 2min"
    gym.save_exercise("Supino reto", "Peito", rest_seconds=150, exercise_id=exercise)  # The end was already passed.
    assert rest_text(gym.exercise(exercise)) == "2min 30s"
    with pytest.raises(ValidationError):
        gym.save_exercise("Supino reto", "Peito", rest_seconds=120, rest_max=90, exercise_id=exercise)


def test_page_logs_a_set_and_keeps_what_was_being_typed(services, gym, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication

    from taskfy.ui.components.exercise_drawing import show_drawing
    from taskfy.ui.components.form_dialog import FormDialog
    from taskfy.ui.pages.gym_page import GymPage

    app = QApplication.instance() or QApplication([])
    first, second = gym.save_exercise("Supino", "Peito"), gym.save_exercise("Remada", "Costas")
    workout = gym.save_workout("A", [local_today().weekday()])
    gym.add_item(workout, first)
    gym.add_item(workout, second)
    page = GymPage(services)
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
    services.body_service.save({"weight": 80, "height": 180})
    gym.set_photo(first, b"\xff\xd8\xffbroken")  # From another device, for example.
    gym.achievements.create("gym", "Meta")
    gym.save_workout("A", [local_today().weekday()], workout, "Foco em peito", cardio=(10, 15))
    gym.set_muscle(gym.save_exercise("Rosca de punho", "Peito"), "Bíceps")
    for view in page.tabs:
        page.open_view(view)
    page.edit_workout(gym.workouts()[0])
    [form] = page.findChildren(FormDialog)
    assert form.values()["cardio"] == (10, 15) and form.values()["about"] == "Foco em peito"
    page.edit_exercise(gym.exercise(first))
    form = page.findChildren(FormDialog)[-1]
    assert form.values()["rest"] == (90, 0) and form.values()["drawing"] == ""
    assert form.inputs["drawing"].choice.itemText(0) == "Pelo nome: Supino reto"
    form.inputs["name"].setText("Aparelho azul")
    assert form.inputs["drawing"].view is None and form.inputs["drawing"].choice.itemText(0) == "Pelo nome: nenhum"
    show_drawing(page, drawing_of(gym.exercise(first)), "Supino")
    page.fix_groups()
    page.close()
    app.processEvents()
