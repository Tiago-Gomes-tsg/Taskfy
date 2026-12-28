"""O cronograma do PC nos testes do celular: os mesmos passos feitos nos dois têm de dar no mesmo."""

import json
from datetime import timedelta

from taskfy.core import planner
from taskfy.core.database.connection import connection_scope
from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import local_today, to_local

TABLES = ("study_sessions", "study_blocks", "study_subjects", "study_routine", "routine_items", "streak_rules", "study_pauses")


def plan(name: str, values: list) -> object:
    return getattr(planner, name)(*values)


def clean(services) -> None:
    with connection_scope(services.config.db_path) as database:
        for table in (*TABLES, "tasks"):
            database.execute(f"DELETE FROM {table}")


def step(schedule, name: str, *values) -> object:
    today = local_today()

    def day(offset):
        return today + timedelta(days=offset)

    def session(offset, index):
        found = schedule.agenda(day(offset))
        return found[index % len(found)].mark if found else "nada|2000-01-01"

    def subject(text):
        return next((item.id for item in schedule.subjects() if item.name == text), 0)

    if name == "change":
        kind, offset, *times = values
        item = next(item for item in schedule.items() if item.kind == kind)
        return schedule.change_date(item.id, day(offset), *times)
    if name == "undo":
        item = next(item.item for item in schedule.day_items(day(values[0])) if item.changed)
        return schedule.undo_date(item.id)
    if name == "item":
        return schedule.save_item(values[1], next(item for item in schedule.items() if item.kind == values[0]).id)
    if name == "choose":
        one = next(iter(schedule.either(today)))
        return schedule.choose(one.item.id, one.days[values[0]], values[1])
    if name == "late":
        found = schedule.began_today()
        return schedule.leave_late(found[values[0]].item.id, values[1]) if found else {"error": ""}
    if name == "drop":
        return schedule.remove_item(next(item for item in schedule.items() if item.kind == values[0]).id)
    if name == "block":
        return schedule.save_block(values[0] | {"subject_id": subject(values[1])})
    if name in ("free_block", "release_block"):
        blocks = schedule.blocks()
        return getattr(schedule, name)(blocks[values[0] % len(blocks)].id)
    if name == "change_block":
        blocks = schedule.blocks()
        return schedule.save_block(values[1], blocks[values[0] % len(blocks)].id)
    if name == "move":
        offset, index, to, *rest = values
        return schedule.move(session(offset, index), day(to), *rest)
    if name in ("delay", "finish", "skip", "reopen"):
        offset, index, *rest = values
        told = getattr(schedule, name)(session(offset, index), *rest)
        return told if name == "delay" else None
    if name == "record":
        return schedule.record(subject(values[0]), values[1], day(values[2]))
    if name == "gym":
        return schedule.record_gym(day(values[0]))
    if name == "add_date":
        return schedule.add_date(values[0], day(values[1]), *values[2:])
    if name == "pause":
        return schedule.add_pause(day(values[0]), day(values[1]))
    if name == "remove_subject":
        return schedule.remove_subject(subject(values[0]))
    if name == "subject":
        return schedule.save_subject(values[0], subject(values[1]))
    if name == "rebuild":
        return schedule.rebuild(everything=values[0])
    if name == "routine":
        return schedule.save_routine(**values[0])
    if name == "streak":
        return schedule.set_streak(values[0], **values[1])
    if name == "old_rules":  # Como se as sequências já existissem há um tempo.
        if any(rule.since < today.isoformat() for rule in schedule.rules()):
            return None
        rows = [(rule.id, {"since": day(-values[0]).isoformat(), "mark": f"{rule.streak}|{day(-values[0])}"}) for rule in schedule.rules()]
        schedule.study.save_all("streak_rules", rows)
        return None
    if name == "refresh":
        schedule.refresh()
        return None
    return {"items": schedule.save_items, "subjects": schedule.save_subjects, "no": schedule.answer_no}[name](*values)


def _mark(mark: str) -> str:
    return mark if mark[0] in "ag" else mark[0] + mark[33:]


def _iso(value) -> str:
    return to_local(value).isoformat(timespec="seconds") if value else ""


def picture(services) -> dict:
    schedule, today = services.schedule_service, local_today()
    names = {item.id: item.name for item in schedule.subjects()}
    days = [today + timedelta(days=step) for step in range(-3, 9)]
    return {
        "blocks": sorted([_mark(b.mark), b.weekday, b.start, b.minutes, b.kind, b.fixed, names.get(b.subject_id, "")] for b in schedule.blocks()),
        "agenda": [
            sorted([_mark(s.mark), schedule.title_of(s), s.start, s.minutes, bool(s.done_at), s.done_minutes, bool(s.skipped_at)] for s in schedule.agenda(day))
            for day in days
        ],
        "either": [[one.item.title, [day.isoformat() for day in one.days], one.chosen and one.chosen.isoformat()] for one in schedule.either(today)],
        "weeks": [
            [
                schedule.special(today + timedelta(days=offset)),
                sorted(
                    ([_mark(b.mark), b.weekday, b.start, b.minutes, b.kind] for b in schedule.week_blocks(today + timedelta(days=offset))),
                    key=lambda row: json.dumps(row, separators=(",", ":")),
                ),
            ]
            for offset in (0, 7, 14)
        ],
        "began": [item.title for item in schedule.began_today()],
        "routine": [[[item.title, item.start, item.end, item.first, item.last, item.changed] for item in schedule.day_items(day)] for day in days],
        "tasks": sorted(
            [t.title, t.status, _iso(t.start_datetime), _iso(t.end_datetime), _iso(t.due_datetime), t.estimated_minutes]
            for t in services.task_service.list_tasks()
        ),
        "slots": [
            [[_iso(slot.start.isoformat()), _iso(slot.end.isoformat()), slot.label, slot.light] for slot in schedule.free_slots(day)] for day in days[4:]
        ],
        "streaks": [
            [s.key, s.title, s.color, s.count, s.best, s.today, s.grace, s.owed, s.recent, s.rule.weekdays, s.rule.since] for s in schedule.streaks(hidden=True)
        ],
        "summary": schedule.summary(),
        "questions": [item["key"] for item in schedule.questions()],
    }


def answer(services, value) -> object:
    name, *values = value
    if name == "plan":
        return [plan(*item) for item in values[0]]
    if name == "clean":
        return clean(services)
    if name == "categories":
        return [item.name for item in services.category_service.list_categories()]
    if name == "picture":
        return picture(services)
    try:
        return step(services.schedule_service, name, *values)
    except (TaskfyError, StopIteration, ZeroDivisionError) as error:
        return {"error": str(error) if isinstance(error, TaskfyError) else ""}
