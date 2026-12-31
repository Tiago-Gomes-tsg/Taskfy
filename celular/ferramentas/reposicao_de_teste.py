"""A troca de treino por data do PC nos testes do celular: os mesmos passos feitos nos dois têm de dar no mesmo."""

from datetime import datetime, time, timedelta

from taskfy.core.database.connection import connection_scope
from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import local_day, local_today
from taskfy.integrations.agents.tools_server import ToolBox

TABLES = ("gym_days", "gym_sets", "gym_items", "gym_workouts", "gym_exercises", "streak_rules", "tasks")
STUDY = ("study_sessions", "study_blocks", "routine_items", "study_subjects", "study_routine")


def _day(offset: int):
    return local_today() + timedelta(days=offset)


def _noon(day) -> str:
    return datetime.combine(day, time(12)).astimezone().isoformat(timespec="seconds")


def fill(services, workouts: list, since: int, sets: list, tasks: list, routine: list | None = None) -> None:
    gym = services.gym_service
    with connection_scope(services.config.db_path) as database:
        for table in (*STUDY, *TABLES):
            database.execute(f"DELETE FROM {table}")
    ids = {}
    for name, weekdays in workouts:
        ids[name] = gym.save_workout(name, weekdays)
        gym.add_item(ids[name], gym.save_exercise(f"Exercício de {name}", "Outro", "reps"), 1, 10)
    with connection_scope(services.config.db_path) as database:
        database.execute("UPDATE gym_workouts SET created_at = ?", (_noon(_day(-30)),))
    exercises = {item.name: item.id for item in gym.exercises()}
    for name, offset, told in sets:
        gym.gym.save_set(
            None, exercise_id=exercises[f"Exercício de {name}"], workout_id=ids[name] if told else None, weight=0, reps=10, done_at=_noon(_day(offset))
        )
    services.schedule_service.sync_rules()
    with connection_scope(services.config.db_path) as database:
        database.execute("UPDATE streak_rules SET since = ?, mark = ?", (_day(since).isoformat(), f"gym|{_day(since)}"))
    for name, offset in tasks:
        services.task_service.create_task(
            {"title": f"Treino {name}", "subtasks": [f"Exercício de {name}"], "due_type": "datetime", "due_datetime": _noon(_day(offset))}
        )
    if routine:
        _routine(services, routine)


def _routine(services, routine: list) -> None:
    schedule = services.schedule_service
    schedule.save_items(routine)
    schedule.save_subject({"name": "Matéria", "weekly_minutes": 600})
    schedule.refresh()


def step(services, name: str, *values) -> object:
    days, ids = services.workout_days, {item.name: item.id for item in services.gym_service.workouts()}
    if name == "swap":
        return days.swap(_day(values[0]), ids.get(values[1]))
    if name == "study":
        found = schedule_first(services, _day(values[0]))
        return found and bool(services.schedule_service.move(found.mark, _day(values[0]), values[1]))
    if name == "make_up":
        return days.make_up(ids[values[0]], _day(values[1]), _day(values[2]))
    if name == "move":
        return days.move(_day(values[0]), _day(values[1]))
    if name == "undo":
        return days.undo(_day(values[0]))
    if name == "train":
        [(item, exercise)] = services.gym_service.items(ids[values[0]])
        services.gym_service.log(exercise.id, 10, 0, item.workout_id)
        return None
    if name == "makeup":
        return services.schedule_service.set_streak("gym", makeup=values[0])
    days.dismiss(_day(values[0]))
    return None


def schedule_first(services, day):
    return next((item for item in services.schedule_service.agenda(day) if not item.done_at and not item.skipped_at), None)


def picture(services) -> dict:
    days, names = services.workout_days, {item.id: item.name for item in services.gym_service.workouts()}
    schedule = services.schedule_service
    return {
        "told": days.told,
        "days": [
            [
                [[item.title, item.first, item.last] for item in schedule.day_items(_day(step))],
                [[item.start, item.minutes] for item in schedule.agenda(_day(step))],
                days.about(_day(step)),
            ]
            for step in range(8)
        ],
        "week": [[item.day.isoformat(), item.when, item.title, item.notes, item.changed] for item in days.week()],
        "missing": [[item.day.isoformat(), item.title] for item in days.missing()],
        "mark": days.mark(),
        "rows": [[row.day, names.get(row.workout_id), row.rest, row.makes_up, row.dismissed] for row in services.gym_service.gym.days()],
        "tasks": sorted([task.title, task.status, str(local_day(task.due_datetime))] for task in services.task_service.list_tasks()),
        "streak": [
            [item.count, item.best, item.today, item.grace, item.owed, item.recent] for item in services.schedule_service.streaks() if item.key == "gym"
        ],
    }


def answer(services, value: list) -> object:
    name, *values = value
    if name == "fill":
        return fill(services, *values)
    if name == "picture":
        return picture(services)
    if name == "tool":
        try:
            return ToolBox(services).trocar_treino_do_dia(**values[0])
        except TaskfyError as error:
            return {"error": str(error)}
    try:
        return step(services, name, *values)
    except TaskfyError as error:
        return {"error": str(error)}
