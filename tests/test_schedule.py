from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import connection_scope
from taskfy.core.errors import ValidationError
from taskfy.core.services import schedule_service
from taskfy.core.services.schedule_service import minutes_of
from taskfy.core.time_utils import end_of_day, to_local
from taskfy.integrations.agents.tools_server import ToolBox

MONDAY = date(2026, 3, 2)


class Clock:
    """The day and the time that the schedule sees."""

    def __init__(self, monkeypatch):
        self.now = datetime.combine(MONDAY, time(7)).astimezone()
        monkeypatch.setattr(schedule_service, "local_now", lambda: self.now)
        monkeypatch.setattr(schedule_service, "local_today", lambda: self.now.date())
        monkeypatch.setattr(schedule_service, "utc_now_iso", lambda: self.now.isoformat(timespec="seconds"))
        monkeypatch.setattr("taskfy.integrations.agents.tools_schedule.local_today", lambda: self.now.date())
        monkeypatch.setattr("taskfy.core.repositories.study_repository.utc_now_iso", lambda: self.now.isoformat())
        monkeypatch.setattr("taskfy.core.repositories.task_repository.utc_now_iso", lambda: self.now.isoformat())

    def go(self, days=0, hour=7, minute=0):
        self.now = datetime.combine(self.now.date() + timedelta(days=days), time(hour, minute)).astimezone()


@pytest.fixture
def clock(monkeypatch):
    return Clock(monkeypatch)


@pytest.fixture
def services(tmp_path, clock):
    return build_services(AppConfig.for_testing(tmp_path))


@pytest.fixture
def plan(services):
    """Two subjects on different days, in a made-up routine."""
    schedule = services.schedule_service
    schedule.save_items(
        [
            {"kind": "sleep", "starts": "23:00", "ends": "07:00"},
            {"kind": "work", "weekdays": "0,1,2,3,4", "starts": "09:00", "ends": "17:00"},
            {"kind": "lunch", "starts": "12:00", "ends": "13:00"},
        ]
    )
    schedule.save_subjects(
        [{"name": "História", "focus": 4, "weekdays": "0,2"}, {"name": "Física", "weekdays": "1,3"}]
    )
    return schedule


def study(schedule, day):
    return [item for item in schedule.agenda(day) if item.kind == "study"]


def fire(schedule):
    return {item.key: item for item in schedule.streaks()}


def tasks(services):
    return [task for task in services.task_service.list_tasks() if task.status not in ("done", "archived")]


def test_times_are_read_as_people_write_them():
    assert [minutes_of(text) for text in ("07:30", "7h30", "7h", "7", 450)] == [450, 450, 420, 420, 450]
    for wrong in ("25:00", "x", "", None, 1440, True):
        with pytest.raises(ValidationError):
            minutes_of(wrong)


def test_the_interview_asks_only_what_is_missing(services):
    schedule = services.schedule_service
    assert [item["key"] for item in schedule.questions()][:3] == ["sleep", "work", "college"]
    schedule.answer_no("college")
    schedule.save_item({"kind": "sleep"})
    assert "college" not in [item["key"] for item in schedule.questions()]
    assert "sleep" not in [item["key"] for item in schedule.questions()]
    assert schedule.free_slots(MONDAY)
    schedule.remove_item(schedule.items()[0].id)
    assert "sleep" not in [item["key"] for item in schedule.questions()]
    assert schedule.free_slots(MONDAY) == []


def test_the_week_becomes_tasks_that_are_never_late_on_the_same_day(services, plan):
    today = tasks(services)
    assert {task.title for task in today} == {"Estudar História", "Estudar Física"}
    assert {to_local(task.due_datetime) for task in today} == {end_of_day(MONDAY), end_of_day(MONDAY + timedelta(1))}
    before = [task.id for task in today]
    plan.refresh()
    plan.rebuild()
    assert [task.id for task in tasks(services)] == before
    assert services.notification_service.scan_deadlines() == []


def test_a_new_week_moves_the_tasks_and_leaves_what_the_person_wrote(services, plan):
    mine = next(task for task in tasks(services) if task.title == "Estudar História")
    services.task_service.update_task(mine.id, {"notes": "Capítulo 3"})
    plan.save_routine(best_time="night")
    moved = services.task_service.get(mine.id)
    assert moved.notes == "Capítulo 3" and to_local(moved.start_datetime).hour >= 18
    plan.save_subject({"weekdays": "5"}, plan.subjects()[1].id)
    assert "Estudar Física" not in [task.title for task in tasks(services)]
    plan.save_subject({"weekdays": "5"}, plan.subjects()[0].id)
    assert services.task_service.get(mine.id).deleted_at is None


def test_done_in_the_task_or_in_the_schedule_is_the_same(services, plan):
    first, *rest = study(plan, MONDAY)
    services.task_service.complete_task(first.task_id)
    plan.refresh()
    assert study(plan, MONDAY)[0].done_at
    assert fire(plan)["study"].today == "done"
    plan.reopen(first.mark)
    assert services.task_service.get(first.task_id).status == "todo"
    assert fire(plan)["study"].today == "due"
    plan.finish(first.mark, 40)
    assert services.task_service.get(first.task_id).status == "done"
    plan.refresh()
    assert study(plan, MONDAY)[0].done_minutes == 40


def test_each_subject_has_its_fire_and_other_days_do_not_put_it_out(services, plan, clock):
    for _day in range(4):
        for item in study(plan, clock.now.date()):
            plan.finish(item.mark)
        clock.go(1)
    found = fire(plan)
    history, physics = (found[f"subject:{item.mark}"] for item in plan.subjects())
    assert (history.count, physics.count, found["study"].count) == (2, 2, 4)
    clock.go(2)  # Friday, Saturday and Sunday ask for nothing.
    assert fire(plan)["study"].count == 4
    clock.go(2)  # Tuesday, and Monday was forgiven.
    assert (fire(plan)["study"].count, fire(plan)["study"].grace) == (4, 0)
    clock.go(1)
    assert fire(plan)["study"].count == 0
    assert fire(plan)["study"].best == 4


def test_changing_the_schedule_does_not_break_the_past(services, plan, clock):
    plan.set_streak("study", grace=0)
    for item in study(plan, MONDAY):
        plan.finish(item.mark)
    clock.go(2)
    # Tuesday was missed, so the general one went out. The one of history did not.
    assert fire(plan)["study"].count == 0
    history = f"subject:{plan.subjects()[0].mark}"
    assert fire(plan)[history].count == 1
    plan.save_subject({"weekdays": "4"}, plan.subjects()[0].id)
    assert fire(plan)[history].count == 1
    assert fire(plan)[history].today == "free"
    # A day that becomes a day of study in the middle of it is not asked for today.
    clock.go(1)
    plan.save_subject({"weekdays": "3,4"}, plan.subjects()[0].id)
    assert fire(plan)[history].today == "free"


def test_moving_a_study_moves_the_task_and_the_fire(services, plan, clock):
    first = study(plan, MONDAY)[0]
    plan.move(first.mark, MONDAY + timedelta(5), "10:00")
    assert to_local(services.task_service.get(first.task_id).start_datetime).day == 7
    assert first.mark not in [item.mark for item in study(plan, MONDAY)]
    plan.rebuild()
    assert first.mark in [item.mark for item in study(plan, MONDAY + timedelta(5))]
    with pytest.raises(ValidationError):
        plan.move(first.mark, MONDAY + timedelta(5), "23:50")
    with pytest.raises(ValidationError):
        plan.move(first.mark, MONDAY - timedelta(1))


def test_a_task_dragged_in_the_calendar_moves_its_study(services, plan):
    first = study(plan, MONDAY)[0]
    services.task_service.reschedule(first.task_id, MONDAY + timedelta(2))
    plan.refresh()
    moved = plan.find(first.mark)
    assert (moved.day, moved.start) == ("2026-03-04", first.start)
    assert to_local(services.task_service.get(first.task_id).start_datetime).date() == MONDAY + timedelta(2)
    services.task_service.delete_task(first.task_id)
    plan.refresh()
    assert plan.find(first.mark).skipped_at
    plan.reopen(first.mark)
    assert services.task_service.get(first.task_id).deleted_at is None


def test_a_delay_pushes_what_comes_after(services, plan):
    plan.save_routine(best_time="night", busy_max=200)
    one, two = study(plan, MONDAY)[:2]
    told = plan.delay(one.mark, 30)
    assert plan.find(one.mark).start == one.start + 30
    assert plan.find(two.mark).start >= one.start + 30 + one.minutes
    assert told and "Estudar História foi para" in told[0]


def test_a_commitment_can_change_only_one_day(services, plan):
    lunch = next(item for item in plan.items() if item.kind == "lunch")
    plan.change_date(lunch.id, MONDAY, "13:00")
    assert [(item.first, item.last) for item in plan.day_items(MONDAY) if item.kind == "lunch"] == [(780, 840)]
    tuesday = plan.day_items(MONDAY + timedelta(1))
    assert [(item.first, item.last) for item in tuesday if item.kind == "lunch"] == [(720, 780)]
    [changed] = [item.item for item in plan.day_items(MONDAY) if item.changed]
    plan.undo_date(changed.id)
    assert not [item for item in plan.day_items(MONDAY) if item.changed]
    work = next(item for item in plan.items() if item.kind == "work")
    plan.change_date(work.id, MONDAY)
    assert [item.title for item in plan.called_off(MONDAY)] == ["Trabalho"]
    assert any(slot.start.hour < 9 and slot.end.hour >= 12 for slot in plan.free_slots(MONDAY))


def test_something_that_appeared_takes_the_place_of_the_study(services, plan):
    first = study(plan, MONDAY)[0]
    told = plan.add_date("Dentista", MONDAY, first.start, first.start + 60)
    assert told
    moved = plan.find(first.mark)
    assert moved.day != "2026-03-02" or moved.start >= first.start + 60


def test_what_was_changed_by_hand_stays(services, plan):
    subject = plan.subjects()[0]
    plan.save_block({"weekday": 6, "start": "10:00", "minutes": 90, "subject_id": subject.id})
    plan.save_routine(per_day=1)
    assert [(b.weekday, b.start, b.minutes) for b in plan.blocks() if b.fixed] == [(6, 600, 90)]
    with pytest.raises(ValidationError):
        plan.save_block({"weekday": 6, "start": "11:00", "minutes": 30, "subject_id": subject.id})
    first = next(item for item in plan.blocks() if not item.fixed)
    plan.free_block(first.id)
    place = (first.weekday, first.start)
    assert place not in [(b.weekday, b.start) for b in plan.blocks() if b.kind != "free"]
    plan.rebuild(everything=True)
    assert not [item for item in plan.blocks() if item.fixed]


def test_holidays_ask_for_nothing(services, plan, clock):
    plan.set_streak("study", grace=0)
    for item in study(plan, MONDAY):
        plan.finish(item.mark)
    plan.add_pause(MONDAY + timedelta(1), MONDAY + timedelta(4), "Viagem")
    assert tasks(services) == []
    clock.go(3)
    assert fire(plan)["study"].count == 1
    plan.remove_pause(plan.pauses()[0].id)
    assert tasks(services)


def test_studies_that_passed_leave_the_list_and_can_still_be_told(services, plan, clock):
    first = study(plan, MONDAY)[0]
    clock.go(1, 2)
    plan.refresh()
    assert services.task_service.get(first.task_id).status == "todo"
    clock.go(0, 8)
    plan.refresh()
    assert services.task_service.get(first.task_id).status == "archived"
    plan.finish(first.mark)
    assert services.task_service.get(first.task_id).status == "done"
    found = fire(plan)["study"]
    assert found.recent[0] == {"date": "2026-03-02", "state": "done"}


def test_skipping_and_studying_more(services, plan):
    first = study(plan, MONDAY)[0]
    plan.skip(first.mark)
    assert services.task_service.get(first.task_id).status == "archived"
    plan.refresh()
    assert plan.find(first.mark).skipped_at
    plan.record(plan.subjects()[1].id, 30)
    found = fire(plan)
    assert found["study"].count == found[f"subject:{plan.subjects()[1].mark}"].count == 1
    extra = next(item for item in plan.agenda(MONDAY) if item.mark.startswith("x"))
    plan.reopen(extra.mark)
    assert fire(plan)["study"].count == 0


def test_the_gym_has_its_days_and_the_others_are_rest(services, plan, clock):
    assert "gym" not in fire(plan)
    plan.save_item({"kind": "gym", "weekdays": "0,2", "starts": "18:00", "ends": "19:00"})
    plan.record_gym()
    clock.go(1)
    assert (fire(plan)["gym"].count, fire(plan)["gym"].today) == (1, "free")
    clock.go(1)
    exercise = services.gym_service.save_exercise("Remada", "Costas")
    services.gym_service.gym.save_set(
        None, exercise_id=exercise, workout_id=None, weight=10, reps=10, done_at=clock.now.isoformat()
    )
    assert fire(plan)["gym"].count == 2
    plan.set_streak("gym", active=False)
    assert "gym" not in fire(plan)


def test_a_streak_can_ask_for_more(services, plan):
    first = study(plan, MONDAY)[0]
    plan.set_streak("study", minutes=60, weekdays=[0, 1, 2, 3, 4, 5, 6])
    plan.finish(first.mark, 50)
    assert fire(plan)["study"].today == "due"
    plan.record(plan.subjects()[0].id, 15)
    assert fire(plan)["study"].today == "done"
    plan.save_routine(rest_days="6")
    assert fire(plan)["study"].rule.weekdays == "0,1,2,3,4,5,6"
    plan.set_streak("study", follows=True)
    assert fire(plan)["study"].rule.weekdays == "0,1,2,3"


def test_focus_and_cards_also_count(services, plan, clock):
    first = study(plan, MONDAY)[0]
    from taskfy.core.database.connection import connection_scope

    with connection_scope(services.config.db_path) as db:
        db.execute(
            "INSERT INTO focus_sessions (task_id, started_at, ended_at, elapsed_seconds, state) VALUES (?, ?, ?, 1500, 'stopped')",
            (first.task_id, clock.now.isoformat(), clock.now.isoformat()),
        )
    assert fire(plan)["study"].today == "done"
    deck = services.flashcard_service.create_deck("Fórmulas")
    plan.save_subject({"deck_id": deck.id}, plan.subjects()[1].id)
    card = services.flashcard_service.create_card(deck.id, "a", "b")
    services.flashcard_service.review_card(card.id, "good")
    with connection_scope(services.config.db_path) as db:
        db.execute("UPDATE flashcard_reviews SET reviewed_at = ?", (clock.now.isoformat(),))
    assert fire(plan)[f"subject:{plan.subjects()[1].mark}"].count == 1


def test_a_subject_comes_back_with_its_history(services, plan):
    subject = plan.subjects()[0]
    plan.finish(study(plan, MONDAY)[0].mark)
    plan.remove_subject(subject.id)
    assert f"subject:{subject.mark}" not in fire(plan)
    plan.save_subject({"name": "historia"})
    assert fire(plan)[f"subject:{subject.mark}"].count == 1
    with pytest.raises(ValidationError):
        plan.save_subject({"name": "HISTÓRIA"})


def test_free_time_leaves_out_tasks_with_a_time(services, plan):
    saturday = MONDAY + timedelta(5)
    before = plan.free_slots(saturday)
    assert [slot.label for slot in before if slot.light] == ["Almoço"]
    start = datetime.combine(saturday, time(15)).astimezone()
    services.task_service.create_task(
        {
            "title": "Reunião",
            "due_type": "datetime",
            "start_datetime": start.isoformat(),
            "due_datetime": (start + timedelta(hours=2)).isoformat(),
        }
    )
    busy = [slot for slot in plan.free_slots(saturday) if slot.start < start + timedelta(hours=2) and slot.end > start]
    assert busy == []


def test_without_tasks_nothing_is_created(services, plan):
    plan.save_routine(make_tasks=False)
    before = len(tasks(services))
    plan.save_routine(days_ahead=7)
    assert len(tasks(services)) == before
    assert study(plan, MONDAY + timedelta(2))


def test_strange_values_from_another_device_do_not_stop_anything(services, plan):
    subject = plan.subjects()[0]
    plan.study.save("study_subjects", subject.id, minutes=-50, focus=99, weekly_minutes=-3)
    plan.study.save("study_blocks", None, mark="zzz", weekday=90, start=-4, minutes=0, subject_id=None, fixed=1)
    plan.study.save("study_sessions", None, mark="q", kind="?", planned_day="x", day="y", start=9, minutes=9)
    plan.study.save("streak_rules", None, mark="r", streak="study", since="nunca")
    plan.study.save("routine_items", None, mark="i", kind="??", title="", weekdays="9,a", starts=-9, ends=99999)
    plan.rebuild()
    plan.streaks()
    plan.agenda(MONDAY)
    plan.free_slots(MONDAY)


def test_the_start_of_a_study_and_the_fire_at_night_are_told_once(services, plan, clock):
    first = study(plan, MONDAY)[0]
    at = lambda minutes: datetime.combine(MONDAY, time()).astimezone() + timedelta(minutes=minutes)  # noqa: E731
    told = plan.reminders(at(first.start - 1), at(first.start))
    assert [title for title, _text in told] == [plan.title_of(first)]
    assert plan.reminders(at(first.start), at(first.start + 1)) == []
    plan.finish(first.mark)
    assert plan.reminders(at(first.start - 1), at(first.start)) == []


def test_overtime_leaves_room_and_a_late_exit_moves_the_study(plan, clock):
    work = next(item for item in plan.items() if item.kind == "work")
    plan.save_item({"spare": 60}, work.id)
    assert all(item.start >= 18 * 60 or item.start < 9 * 60 for item in study(plan, MONDAY))
    plan.save_item({"spare": 0}, work.id)
    plan.save_routine(best_time="night")
    mark = study(plan, MONDAY)[0].mark
    plan.move(mark, MONDAY, "17:10", 50)
    with pytest.raises(ValidationError, match="não começou"):
        plan.leave_late(work.id, "19:30")
    clock.go(hour=19)  # The hour of the study passed, but the person was still at work.
    assert plan.began_today()[0].title == "Trabalho"
    with pytest.raises(ValidationError, match="depois das 17:00"):
        plan.leave_late(work.id, "16:00")
    assert plan.leave_late(work.id, "19:30")
    moved = plan.find(mark)
    assert moved.day == MONDAY.isoformat() and moved.start >= 19 * 60 + 30
    # Later still, and there is no room today anymore.
    clock.go(hour=22)
    assert plan.leave_late(plan.began_today()[0].item.id, "22:40")
    assert plan.find(mark).day > MONDAY.isoformat()
    tuesday = plan.day_items(MONDAY + timedelta(days=1))
    assert next(item for item in tuesday if item.kind == "work").last == 17 * 60  # Only today changed.


def test_a_lunch_that_varies_and_a_night_without_a_time(plan):
    lunch = next(item for item in plan.items() if item.kind == "lunch")
    plan.save_item({"loose": 1, "starts": "11:30", "ends": "13:30"}, lunch.id)
    plan.save_items([{"kind": "sleep", "loose": 1, "weekdays": "1"}])
    night = next(item for item in plan.items() if item.loose and item.kind == "sleep")
    assert (night.title, night.starts, night.ends) == ("Noite sem hora", 22 * 60, 10 * 60)
    free = [(f"{slot.start:%H:%M}", f"{slot.end:%H:%M}") for slot in plan.free_slots(date(2026, 3, 7)) if not slot.light]
    assert free[0][1] == "11:15" and free[1][0] == "13:30"
    wednesday = plan.day_items(date(2026, 3, 4))
    assert [item.title for item in wednesday if item.kind == "sleep"] == ["Noite sem hora", "Dormir"]
    # An exact time on a date is exact.
    plan.change_date(lunch.id, MONDAY, "12:00", "12:30")
    assert next(item for item in plan.day_items(MONDAY) if item.kind == "lunch").item.loose == 0


def test_only_what_was_told_is_kept_and_the_margin_of_a_meal_can_be_used(plan):
    plan.save_items([
        {"kind": "work", "title": "Aula por vídeo", "weekdays": "6", "starts": "09:00", "ends": "11:00"},
        {"kind": "dinner", "loose": 1, "starts": "18:00", "ends": "20:00"},
    ])  # fmt: skip
    lesson = next(item for item in plan.items() if item.title == "Aula por vídeo")
    assert (lesson.ready, lesson.going, lesson.coming) == (0, 0, 0)
    # A study that ends when the dinner may begin is not in its way, so another change of the day leaves it there.
    subject_id = plan.subjects()[0].id
    plan.save_block({"weekday": 0, "start": "17:05", "minutes": 50, "subject_id": subject_id})
    plan.add_date("Dentista", MONDAY, "20:30", "21:00")
    assert 17 * 60 + 5 in [item.start for item in study(plan, MONDAY)]


def test_a_training_on_another_day_covers_the_miss(plan, clock):
    plan.save_items([{"kind": "gym", "weekdays": "0,2", "starts": "18:00", "ends": "19:00"}])
    plan.record_gym(MONDAY)
    clock.go(3)  # Thursday, and nothing was done on Wednesday.
    gym = lambda: next(item for item in plan.streaks() if item.key == "gym")  # noqa: E731
    assert (gym().count, gym().owed, gym().today) == (1, 1, "free")
    clock.go(2)
    plan.record_gym(clock.now.date())
    assert (gym().count, gym().owed) == (2, 0)
    plan.set_streak("gym", makeup=0, grace=0)
    assert gym().rule.makeup == 0


def test_one_day_or_another_moves_the_study_to_the_day_that_became_free(plan, clock):
    plan.save_items([{"kind": "sport", "weekdays": "2,5", "usual": 5, "starts": "17:00", "ends": "21:00", "closes": 1}])
    plan.save_subjects([{"name": "Música", "weekdays": "2"}])
    saturday, wednesday = date(2026, 3, 7), date(2026, 3, 4)
    one = plan.either(MONDAY)[0]
    assert (one.days, one.chosen) == ([wednesday, saturday], saturday)
    mine = [item for item in study(plan, wednesday) if plan.title_of(item).endswith("Música")]
    assert mine
    plan.save_block({"weekday": 2, "start": "19:00", "minutes": 50, "subject_id": mine[0].subject_id})
    assert any("amanhã" not in text for text in plan.choose(one.item.id, wednesday))
    assert plan.either(wednesday)[0].chosen == wednesday
    assert any(plan.title_of(item).endswith("Música") for item in study(plan, saturday))
    assert all(item.start < 17 * 60 for item in study(plan, wednesday))
    plan.choose(one.item.id, wednesday, happens=False)
    assert plan.either(MONDAY)[0].chosen is None
    plan.choose(one.item.id, saturday)
    assert plan.either(MONDAY)[0].chosen == saturday and not plan.called_off(saturday)
    assert plan.either(date(2026, 3, 14))[0].chosen == date(2026, 3, 14)  # The other weeks are the usual ones.
    with pytest.raises(ValidationError, match="não cai"):
        plan.choose(one.item.id, MONDAY)
    plan.save_item({"weekdays": "3,6"}, one.item.id)  # Only the days changed.
    assert plan.item(one.item.id).usual == 3
    with pytest.raises(ValidationError, match="mais comum"):
        plan.save_item({"usual": 5}, one.item.id)


def test_a_shift_changes_only_its_week_and_the_fire_follows(plan, clock):
    work = next(item for item in plan.items() if item.kind == "work")
    plan.save_subjects([{"name": "História", "weekdays": "0,1,2,3,4,5,6"}, {"name": "Física", "focus": 0}])
    usual = [(item.weekday, item.start) for item in plan.blocks()]
    plan.save_items([
        {"kind": "work", "title": "Plantão", "weekdays": "5,6", "starts": "07:00", "ends": "23:00", "every": 5, "since": "2026-03-11"},
        {"kind": "other", "title": "Folga", "weekdays": "2", "starts": 0, "ends": 0, "every": 5, "since": "2026-03-11", "cancels": work.mark},
    ])  # fmt: skip
    assert [(item.weekday, item.start) for item in plan.blocks()] == usual
    assert plan.special(MONDAY) == [] and plan.special(date(2026, 3, 9)) == ["Plantão", "Folga"]
    assert plan.days_off(date(2026, 3, 11)) == [("Folga", "Trabalho")] and plan.days_off(MONDAY) == []
    assert not study(plan, date(2026, 3, 14)) and study(plan, date(2026, 3, 7))
    assert not any(item.kind == "work" for item in plan.day_items(date(2026, 3, 11)))
    # The Saturday of the shift does not ask for study, also when nobody opened Taskfy in that week.
    clock.go(14)
    fire = next(item for item in plan.streaks() if item.key == "study")
    states = {day["date"]: day["state"] for day in fire.recent}
    assert states["2026-03-14"] == states["2026-03-15"] == "free" and states["2026-03-07"] != "free"
    assert "5" in fire.rule.weekdays  # And the usual week is back.
    # Without the work there is nothing to be off from.
    plan.remove_item(work.id)
    assert "Folga" not in [item.title for item in plan.items()]


def test_an_older_routine_gets_the_new_columns_with_the_old_behaviour(services, plan):
    before = [(item.weekday, item.start, item.minutes) for item in plan.blocks()]
    with connection_scope(services.config.db_path) as database:
        for table, column in (("routine_items", "spare"), ("routine_items", "loose"), ("routine_items", "every"), ("routine_items", "usual"), ("streak_rules", "makeup")):
            database.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
    again = build_services(services.config).schedule_service
    assert {(item.spare, item.loose, item.every, item.usual) for item in again.items()} == {(0, 0, 1, -1)}
    assert [(item.weekday, item.start, item.minutes) for item in again.blocks()] == before


def test_the_focus_opens_a_task_even_when_the_schedule_makes_none(services, plan):
    plan.save_routine(make_tasks=0)
    first = study(plan, MONDAY)[0]
    task = plan.task_for(first.mark)
    assert next(item.title for item in services.task_service.list_tasks() if item.id == task) == plan.title_of(first)
    assert plan.task_for(first.mark) == task


# The tools of the agents


def test_the_agent_interviews_and_builds_the_schedule(services, clock):
    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    assert "Ainda falta perguntar: dormir, trabalho" in use("ver_cronograma")
    assert "ainda não contou" in use("horarios_livres")
    answer = use(
        "guardar_rotina",
        compromissos=[
            {"tipo": "dormir", "comeca": "23:00", "termina": "07:00"},
            {"tipo": "trabalho", "dias": ["segunda", "terca"], "comeca": "09:00", "termina": "17:00", "ida": 20},
            {"tipo": "almoco", "comeca": "12:00", "termina": "13:00", "revisar_cartoes": True},
        ],
        nao_tem=["faculdade"],
    )
    assert "Ainda falta perguntar" in answer and "trabalho" not in answer and "faculdade" not in answer
    use("guardar_materias", materias=[{"nome": "História", "foco": "foco"}, {"nome": "Física", "dias": ["terca"]}])
    schedule = services.schedule_service
    assert {item.name: item.focus for item in schedule.subjects()} == {"História": 4, "Física": 2}
    shown = use("ver_cronograma")
    assert "20 min de ida" in shown and "História" in shown and "pode cair em terca" in shown
    assert "cartões de" in shown, "the lunch accepts some cards"
    assert "17:50 a 22:30" in use("horarios_livres")
    assert "Sem tempo de ida e volta" not in answer
    more = use("guardar_rotina", compromissos=[{"tipo": "curso ou aula particular", "nome": "Aula de canto", "dias": ["sabado"]}])
    assert "Sem tempo de ida e volta: Aula de canto" in more
    schedule.remove_item(next(item for item in schedule.items() if item.title == "Aula de canto").id)
    assert "acorda em segunda" in use("ver_cronograma")

    with pytest.raises(ValidationError):  # One wrong value leaves everything as it was.
        use("guardar_rotina", compromissos=[{"tipo": "jantar"}, {"tipo": "outra coisa", "nome": "Violão", "comeca": "99:00"}])
    assert len(schedule.items()) == 3
    with pytest.raises(ValidationError):
        use("guardar_materias", materias=[{"nome": "Física", "caderno": "Não existe"}])
    use("ajustar_estudo", minutos_por_estudo=30, dias_de_descanso=["domingo"], melhor_hora="manha")
    routine = schedule.routine()
    assert (routine.block_minutes, routine.rest_days, routine.best_time) == (30, "6", "morning")


def test_the_agent_changes_a_study_a_day_and_a_streak(services, plan, clock):
    use = lambda name, **fields: ToolBox(services).call(name, fields)  # noqa: E731
    first = study(plan, MONDAY)[0]
    assert first.mark in use("ver_cronograma")
    begin = first.start
    use("remarcar_estudo", id=first.mark, acao="atrasar", minutos=15)
    assert plan.find(first.mark).start >= begin + 15
    use("remarcar_estudo", id=first.mark, acao="passar", dia="2026-03-04", comeca="20:00")
    assert (plan.find(first.mark).day, plan.find(first.mark).start) == ("2026-03-04", 20 * 60)
    use("remarcar_estudo", id=first.mark, acao="passar", dia="2026-03-02")
    use("remarcar_estudo", id=first.mark, acao="feito")
    assert plan.find(first.mark).done_at
    with pytest.raises(ValidationError):
        use("remarcar_estudo", id=first.mark, acao="apagar")

    use("mudar_dia", dia="2026-03-03", compromisso="almoço", comeca="14:00", termina="15:00")
    lunch = lambda: next(part for part in plan.day_items(MONDAY + timedelta(days=1)) if part.item.kind == "lunch")  # noqa: E731
    assert lunch().first == 14 * 60
    use("mudar_dia", dia="2026-03-03", compromisso="Almoço", voltar=True)
    assert lunch().first == 12 * 60
    use("mudar_dia", dia="2026-03-03", compromisso="Trabalho", nao_tem=True)
    assert [item.title for item in plan.called_off(MONDAY + timedelta(days=1))] == ["Trabalho"]
    use("mudar_dia", dia="2026-03-03", compromisso="Dentista", comeca="10:00", termina="11:00")
    assert "Dentista" in [part.title for part in plan.day_items(MONDAY + timedelta(days=1))]

    use("mudar_semana_de_estudo", acao="por", materia="física", dia="sexta", comeca="20:00", minutos=40)
    mine = next(block for block in plan.blocks() if block.fixed)
    assert (mine.weekday, mine.start, mine.minutes) == (4, 20 * 60, 40)
    use("mudar_semana_de_estudo", acao="mudar", id=mine.id, comeca="20:30")
    assert next(block for block in plan.blocks() if block.fixed).start == 20 * 60 + 30
    use("mudar_semana_de_estudo", acao="tirar", id=mine.id)
    use("montar_cronograma", refazer_tudo=True)

    assert "Física: 1 dias" in use("registrar_estudo", materia="Física", minutos=25)
    use("registrar_estudo", treino=True)
    use("configurar_sequencia", sequencia="Física", dias=["terca", "quinta"], perdoa=2, minimo=20)
    rule = next(item.rule for item in plan.streaks() if item.title == "Física")
    assert (rule.weekdays, rule.grace, rule.minutes) == ("1,3", 2, 20)
    use("guardar_rotina", compromissos=[
        {"tipo": "jantar", "comeca": "19:00", "termina": "21:00", "horario_varia": True},
        {"tipo": "dormir", "dias": ["domingo"], "horario_varia": True},
        {"tipo": "academia", "dias": ["segunda"], "comeca": "18:00", "termina": "19:00", "folga_depois": 20},
    ])  # fmt: skip
    shown = use("ver_cronograma")
    for part in ("em algum momento desse horário", "noite sem hora", "20 min de folga depois"):
        assert part in shown
    use("configurar_sequencia", sequencia="Academia", compensa=False)
    assert next(item for item in plan.streaks(hidden=True) if item.key == "gym").rule.makeup == 0
    assert "cobre a falta: desligado" in use("ver_cronograma") and "noites de domingo" in shown
    assert "cobre a falta: ligado" in use("configurar_sequencia", sequencia="Academia", compensa=True)
    assert "cobre a falta" not in use("configurar_sequencia", sequencia="Estudo", perdoa=1)
    use("guardar_rotina", compromissos=[
        {"tipo": "esporte ou caminhada", "dias": ["quarta", "sabado"], "um_so_dia": "sabado", "sem_estudo_depois": True},
        {"tipo": "outra coisa", "folga": True, "no_lugar_de": "Trabalho", "dias": ["quarta"], "a_cada_semanas": 5, "desde": "2026-03-04"},
    ])  # fmt: skip
    use("mudar_dia", dia="2026-03-04", compromisso="Esporte ou caminhada", e_neste_dia=True)
    shown = use("ver_cronograma", dia="2026-03-04", dias=5)
    for part in ("quase sempre sábado", "sem estudo depois", "a cada 5 semanas, contando da semana de 04/03/2026", "Folga: não tem Trabalho", "diferente das outras: Folga"):
        assert part in shown
    assert plan.either(date(2026, 3, 7))[0].chosen == date(2026, 3, 4)
    use("mudar_dia", dia="2026-03-04", compromisso="Esporte ou caminhada", nao_tem=True)
    assert plan.either(date(2026, 3, 7))[0].chosen is None
    use("mudar_dia", dia="2026-03-03", compromisso="Trabalho", termina="18:30")
    assert next(item for item in plan.day_items(date(2026, 3, 3)) if item.kind == "work").last == 18 * 60 + 30
    use("pausar_cronograma", de="2026-03-09", ate="2026-03-10", motivo="Feriado")
    assert plan.paused(date(2026, 3, 10)) and not plan.paused(date(2026, 3, 11))
