from __future__ import annotations

from datetime import date, datetime, time, timedelta

import pytest

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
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
    assert "18:20 a 22:30" in use("horarios_livres")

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
    use("pausar_cronograma", de="2026-03-09", ate="2026-03-10", motivo="Feriado")
    assert plan.paused(date(2026, 3, 10)) and not plan.paused(date(2026, 3, 11))
