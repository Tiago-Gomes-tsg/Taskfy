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
    sets_text,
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
    workout = gym.save_workout("Circuito", [1], about=" Foco em equilíbrio ", cardio=(5, 20), minutes=(40, 55), calories=(0, 310))
    gym.save_workout("Circuito", [6], workout)  # What is not told stays.
    [item] = gym.workouts()
    assert (item.about, item.days) == ("Foco em equilíbrio", [6])
    assert plan_text(item) == "Cardio de 5 a 20 min, duração de 40 a 55 min, gasto estimado de 310 kcal"
    gym.save_workout("Circuito", [6], workout, cardio=(0, 0), minutes=(0, 0), calories=(0, 0))
    assert plan_text(gym.workouts()[0]) == ""
    with pytest.raises(ValidationError):
        gym.save_workout("Circuito", [6], workout, cardio=(0, 301))
    with pytest.raises(ValidationError):
        gym.save_workout("Circuito", [6], workout, about="a" * 501)


def test_old_exercises_are_offered_their_new_group(gym):
    wrong = {"Flexão de punho": ("Bíceps", "Antebraço"), "Encolhimento com barra": ("Costas", "Trapézio"),
             "Panturrilha unilateral": ("Pernas", "Panturrilha"), "Face pull": ("Ombros", "Ombro posterior")}  # fmt: skip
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
    gym.add_item(gym.save_workout("A", [1]), gym.save_exercise("Supino", "Peito"), 4, 8)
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
    assert (workout.about, workout.days, item.sets, item.reps, item.reps_max) == ("", [1], 4, 8, 0)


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
        ("Agachamento ou no hack", "squat"),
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
    exercise = gym.save_exercise("Supino reto", "Peito", rest_seconds=80, rest_max=110)
    assert rest_text(gym.exercise(exercise)) == "1min 20s a 1min 50s"
    gym.save_exercise("Supino reto", "Peito", rest_seconds=60, exercise_id=exercise)  # The end stays.
    assert rest_text(gym.exercise(exercise)) == "1min a 1min 50s"
    gym.save_exercise("Supino reto", "Peito", rest_seconds=140, exercise_id=exercise)  # The end was already passed.
    assert rest_text(gym.exercise(exercise)) == "2min 20s"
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
    assert page.inputs[first].values() == {"weight": 22.5, "reps": 10, "drops": ()}
    assert page.inputs[second].values()["reps"] == 7
    services.body_service.save({"weight": 80, "height": 180})
    gym.set_photo(first, b"\xff\xd8\xffbroken")  # From another device, for example.
    gym.achievements.create("gym", "Meta")
    gym.save_workout("A", [local_today().weekday()], workout, "Foco em peito", cardio=(5, 20))
    gym.set_muscle(gym.save_exercise("Rosca inversa", "Peito"), "Bíceps")
    for view in page.tabs:
        page.open_view(view)
    page.edit_workout(gym.workouts()[0])
    [form] = page.findChildren(FormDialog)
    assert form.values()["cardio"] == (5, 20) and form.values()["about"] == "Foco em peito"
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


def test_make_up_a_workout_on_the_page(services):
    from PySide6.QtWidgets import QApplication, QComboBox, QPushButton

    from taskfy.ui.pages.gym_page import REST, GymPage

    app = QApplication.instance() or QApplication([])
    gym, today = services.gym_service, local_today()
    gym.save_exercise("Supino", "Peito")
    strength = gym.save_workout("Força", [(today - timedelta(days=2)).weekday()])
    mobility = gym.save_workout("Mobilidade", [today.weekday()])
    with gym.gym.scope() as connection:
        connection.execute("UPDATE gym_workouts SET created_at = '2026-01-01T12:00:00+00:00'")
    services.schedule_service.sync_rules(today - timedelta(days=7))
    page = GymPage(services)
    page.refresh()

    def press(text):
        next(item for item in page.findChildren(QPushButton) if item.text().strip() == text and item.isEnabled()).click()
        app.sendPostedEvents(None, 52)  # The deferred deletion of what was drawn before.

    press("Repor hoje")
    assert gym.workout_for(today).id == strength
    [open_one] = services.workout_days.missing()
    assert open_one.workout.id == mobility
    press("Dispensar")
    assert services.workout_days.missing() == []
    page.change_day(today)
    press("Voltar ao normal")
    assert gym.workout_for(today).id == mobility
    page.change_day(today)
    choice = next(item for item in page.findChildren(QComboBox) if item.accessibleName() == "Treino deste dia")
    choice.setCurrentIndex(choice.findData(REST))
    next(item for item in page.findChildren(QPushButton) if item.text().strip() == "Trocar").click()
    assert gym.workout_for(today) is None
    page.open_view("workouts")
    page.deleteLater()


def test_how_the_weight_is_told(gym):
    exercise = gym.save_exercise("Rosca com halter", "Bíceps")
    past_set(gym, exercise, 9, 10, 11)
    past_set(gym, exercise, 6, 10, 13)
    numbers = [(item.weight, item.reps) for item in gym.gym.sets()]
    assert gym.untold() == [(gym.exercise(exercise), "side")]
    assert gym.history(exercise)[-1].volume == 130
    before = [item.mark for item in gym.earned()]

    gym.set_counts(exercise, "side")  # The first choice also holds for the past.
    assert gym.history(exercise)[-1].volume == 260
    assert sets_text("weight", gym.gym.sets()) == "11 kg cada lado × 10 e 13 kg cada lado × 10"
    assert [item.mark for item in gym.earned()] == before  # The same records, not won again.
    assert gym.guess(exercise) == (13, 10)

    gym.set_counts(exercise, "total")  # A later one only from now on: 13 each side is not less than 24 in all.
    assert gym.guess(exercise) == (0, 0)
    assert gym.bests()[exercise][-1].counted == "side"
    gym.log(exercise, 10, 24)
    assert [item.value for item in gym.bests()[exercise]] == [24]
    assert sets_text("weight", gym.gym.sets()).endswith("13 kg cada lado × 10 e 24 kg total × 10")
    assert [item.mark for item in gym.earned()] == before
    assert gym.week().volume >= 240

    gym.set_counts(exercise, "side")  # Back to the first: its own records are there.
    assert [item.value for item in gym.bests()[exercise]] == [11, 13]
    gym.set_counts(exercise, "total", True)  # It was always so.
    assert [item.value for item in gym.bests()[exercise]] == [11, 13, 24]
    assert [(item.weight, item.reps) for item in gym.gym.sets()] == [*numbers, (24, 10)]
    with pytest.raises(ValidationError, match="não usa carga"):
        gym.set_counts(gym.save_exercise("Prancha", "Abdômen", "time"), "side")


def test_help_of_the_machine_and_weight_of_the_body(gym):
    helped, body = gym.save_exercise("Graviton", "Costas"), gym.save_exercise("Paralelas", "Tríceps")
    workout = gym.save_workout("Costas", [])
    for exercise, way in ((helped, "assist"), (body, "body")):
        gym.set_counts(exercise, way)
        gym.add_item(workout, exercise, 1, 10)
    past_set(gym, helped, 5, 10, 30)
    past_set(gym, helped, 3, 10, 22.5)
    past_set(gym, body, 3, 10, 0)
    plans = [item for item, _exercise in gym.items(workout)]
    assert [gym.suggestion(item) for item in plans] == [20, 2.5]
    [record] = [item for item in gym.earned() if "record" in item.mark]
    assert record.title == "Graviton: 22,5 kg de ajuda"
    assert record.detail == "7,5 kg a menos que o recorde anterior, de 30 kg de ajuda"
    assert [day.volume for day in gym.history(helped)] == [0, 0]
    assert sets_text("weight", gym.gym.sets(body)) == "peso do corpo × 10"
    gym.undo(record, 25)
    assert gym.bests()[helped][-1].value == 25


def test_lowering_the_weight_in_the_middle_of_a_set(gym):
    exercise = gym.save_exercise("Remada baixa", "Costas")
    workout = gym.save_workout("Costas", [])
    item = gym.add_item(workout, exercise, 2, 12)
    gym.log(exercise, 7, 35, workout, [(27.5, 3), (20, 2)])
    gym.log(exercise, 12, 30, workout)  # Lighter from one set to the next is only another weight.
    first, second = gym.gym.sets()
    assert first.drops == "27.5x3 20x2" and first.parts == [(35, 7), (27.5, 3), (20, 2)]
    assert sets_text("weight", [first, second]) == "35 kg × 7 + 27,5 kg × 3 + 20 kg × 2 e 30 kg × 12"
    [day] = gym.history(exercise)
    assert (len(day.sets), day.best, day.volume) == (2, 35, 35 * 7 + 27.5 * 3 + 40 + 360)
    assert day.estimate == pytest.approx(max(35 * (1 + 7 / 30), 30 * (1 + 12 / 30)))
    # Seven, three and two are not twelve with 35 kg.
    with gym.gym.scope() as connection:
        moment = (datetime.now(UTC) - timedelta(days=2)).isoformat(timespec="seconds")
        connection.execute("UPDATE gym_sets SET done_at = ?, weight = 35, reps = 7, drops = '20x5'", (moment,))
    plan = next(plan for plan, _exercise in gym.items(workout) if plan.id == item)
    assert gym.suggestion(plan) is None
    gym.log(exercise, 7, 35, workout, [(27.5, 3)])
    last = gym.gym.sets()[-1]
    gym.change_set(last, 8, 35)
    assert gym.gym.sets()[-1].drops == "27.5x3"
    gym.change_set(last, 8, 35, [])
    assert gym.gym.sets()[-1].drops == ""
    with pytest.raises(ValidationError, match="mais leve"):
        gym.log(exercise, 7, 35, workout, [(35, 3)])


def test_weight_on_the_page_and_by_the_agent(services, gym):
    from PySide6.QtWidgets import QApplication, QPushButton

    from taskfy.integrations.agents.tools_server import ToolBox
    from taskfy.ui.pages.gym_page import GymPage

    app = QApplication.instance() or QApplication([])
    press, row_ = gym.save_exercise("Supino com halteres", "Peito"), gym.save_exercise("Remada na máquina", "Costas")
    workout = gym.save_workout("Superior", [local_today().weekday()])
    gym.add_item(workout, press, 3, 12)
    page = GymPage(services)
    page.refresh()
    page.tell_counts()
    save = [item for item in page.findChildren(QPushButton) if item.text().strip() == "Salvar"][-1]
    save.click()  # Only what the name suggests was chosen.
    app.sendPostedEvents(None, 52)
    assert (gym.exercise(press).counts, gym.exercise(row_).counts) == ("side", "")
    entry = page.inputs[press]
    entry.set_values(17.5, 8)
    entry.drop()
    assert entry.values() == {"weight": 17.5, "reps": 8, "drops": ((15, 4),)}  # What was left of the twelve.
    page.refresh()  # Something else changed in the middle of the set.
    entry = page.inputs[press]
    assert entry.values()["drops"] == ((15, 4),)
    entry.drop()
    entry.undo_drop()
    page.log(press, workout)
    [done] = gym.today()[press]
    assert done.parts == [(17.5, 8), (15, 4)] and page.inputs[press].values() == {"weight": 17.5, "reps": 8, "drops": ()}
    page.edit_set(gym.exercise(press), done)
    page.edit_counts(gym.exercise(press))
    page.edit_load(gym.exercise(press))
    for view in page.tabs:
        page.open_view(view)
    page.see_progress(press)

    tools = ToolBox(services)
    assert "cada lado" in tools.ver_academia() and "Sem dizer como o peso é contado: Remada na máquina" in tools.ver_academia()
    told = [{"nome": "Remada na máquina", "peso": "total"}, {"nome": "Supino com halteres", "peso": "corpo"}]
    tools.contar_peso(told, False)
    assert gym.exercise(row_).counts == "total" and gym.today()[press][0].counted == "side"
    said = tools.registrar_serie("Remada na máquina", 6, 33, [{"carga": 26, "repeticoes": 5}])
    assert said == "Registrado em Remada na máquina: 33 kg total × 6 + 26 kg × 5"
    assert tools.corrigir_serie("Remada na máquina", reducoes=[]).endswith("33 kg total × 6")
    with pytest.raises(ValidationError, match="contado como"):
        tools.contar_peso([{"nome": "Remada na máquina", "peso": "metade"}])
    tools.montar_treino("Superior", exercicios=[{"nome": "Puxador", "peso": "total"}])
    tools.editar_exercicio("Puxador", peso="nao_informado")
    page.deleteLater()
