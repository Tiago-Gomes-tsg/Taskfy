from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from taskfy.app.config import project_root
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import GymExercise, GymItem, GymSet, GymWorkout
from taskfy.core.repositories.gym_repository import GymRepository
from taskfy.core.text import fold
from taskfy.core.time_utils import local_day, local_today, utc_now_iso

# The phone reads the same file.
READY = project_root() / "taskfy" / "resources" / "academia.json"
MUSCLES = ("Peito", "Costas", "Ombros", "Bíceps", "Tríceps", "Pernas", "Glúteos", "Abdômen", "Cardio", "Outro")
KINDS = {"weight": "Carga e repetições", "reps": "Só repetições", "time": "Tempo"}
MAX_WEIGHT = 1000
MAX_REPS = {"weight": 1000, "reps": 1000, "time": 6 * 3600}
RELIABLE_REPS = 12  # Above this the estimate of the greatest load is too far from reality.


@dataclass(frozen=True, slots=True)
class Day:
    """What was done of one exercise in one day."""

    day: date
    sets: list[GymSet]
    best: float  # Greatest load, or most repetitions or seconds.
    volume: float
    estimate: float  # Greatest load for a single repetition, by Epley. 0 when it cannot be told.


@dataclass(frozen=True, slots=True)
class Week:
    days: int
    sets: int
    volume: float
    muscles: list[tuple[str, int]]


class GymService:
    """The rules here are repeated in celular/src/academia.js, for the phone."""

    def __init__(self, gym: GymRepository):
        self.gym = gym

    # Exercises

    def exercises(self, *, archived: bool = False) -> list[GymExercise]:
        return [item for item in self.gym.exercises() if bool(item.archived_at) == archived]

    def exercise(self, exercise_id: int) -> GymExercise:
        found = next((item for item in self.gym.exercises() if item.id == exercise_id), None)
        if not found:
            raise NotFoundError("Este exercício não existe mais.")
        return found

    def save_exercise(
        self, name: str, muscle: str, kind: str = "weight", rest_seconds: int = 90, exercise_id: int | None = None
    ) -> int:
        name = _name(name)
        if kind not in KINDS or muscle not in MUSCLES:
            raise ValidationError("Escolha o grupo muscular e o tipo de medida.")
        same = next((item for item in self.gym.exercises() if fold(item.name) == fold(name)), None)
        if same and same.id != exercise_id:
            if not same.archived_at or exercise_id is not None:
                raise ValidationError("Já existe um exercício com esse nome.")
            exercise_id = same.id  # It comes back with its history.
        if exercise_id is not None and self.exercise(exercise_id).kind != kind and self.gym.sets(exercise_id):
            raise ValidationError("O tipo de medida não muda depois de registrar séries. Crie outro exercício.")
        return self.gym.save_exercise(
            exercise_id,
            name=name,
            muscle=muscle,
            kind=kind,
            rest_seconds=max(0, min(900, int(rest_seconds))),
            archived_at=None,
        )

    def ready_exercises(self) -> list[dict]:
        """Common exercises that the person does not have yet."""
        mine = {fold(item.name) for item in self.exercises()}
        return [item for item in json.loads(READY.read_text("utf-8")) if fold(item["name"]) not in mine]

    def remove_exercise(self, exercise_id: int) -> bool:
        """Out of the list and of the workouts. True when it was kept hidden, because it has history."""
        used = bool(self.gym.sets(exercise_id))
        if used:
            for workout in self.gym.workouts():
                for item in self.gym.items(workout.id):
                    if item.exercise_id == exercise_id:
                        self.gym.delete_item(item.id)
            self.gym.save_exercise(exercise_id, archived_at=utc_now_iso())
        else:
            self.gym.delete_exercise(exercise_id)
        return used

    # Workouts

    def workouts(self) -> list[GymWorkout]:
        """In the order of the week."""
        return sorted(self.gym.workouts(), key=lambda item: (item.days or [7], fold(item.name)))

    def items(self, workout_id: int) -> list[tuple[GymItem, GymExercise]]:
        exercises = {item.id: item for item in self.gym.exercises()}
        return [
            (item, exercises[item.exercise_id]) for item in self.gym.items(workout_id) if item.exercise_id in exercises
        ]

    def save_workout(self, name: str, days: list[int], workout_id: int | None = None) -> int:
        name = _name(name)
        if any(fold(item.name) == fold(name) and item.id != workout_id for item in self.gym.workouts()):
            raise ValidationError("Já existe um treino com esse nome.")
        weekdays = ",".join(str(day) for day in sorted(set(days)) if 0 <= day <= 6)
        return self.gym.save_workout(workout_id, name=name, weekdays=weekdays)

    def remove_workout(self, workout_id: int) -> None:
        """The sets already done stay in the history."""
        self.gym.delete_workout(workout_id)

    def add_item(self, workout_id: int, exercise_id: int, sets: int = 3, reps: int = 10) -> int:
        items = self.gym.items(workout_id)
        if any(item.exercise_id == exercise_id for item in items):
            raise ValidationError("Este exercício já está no treino.")
        position = max((item.position for item in items), default=-1) + 1
        return self.gym.save_item(
            None, workout_id=workout_id, exercise_id=exercise_id, position=position, **_plan(sets, reps)
        )

    def plan_item(self, item_id: int, sets: int, reps: int) -> None:
        self.gym.save_item(item_id, **_plan(sets, reps))

    def move_item(self, workout_id: int, item_id: int, step: int) -> None:
        items = self.gym.items(workout_id)
        here = next((index for index, item in enumerate(items) if item.id == item_id), None)
        if here is None or not 0 <= here + step < len(items):
            return
        items.insert(here + step, items.pop(here))
        for position, item in enumerate(items):
            if item.position != position:
                self.gym.save_item(item.id, position=position)

    def remove_item(self, item_id: int) -> None:
        self.gym.delete_item(item_id)

    def workout_for(self, day: date | None = None) -> GymWorkout | None:
        weekday = (day or local_today()).weekday()
        return next((item for item in self.workouts() if weekday in item.days), None)

    # Doing it

    def log(self, exercise_id: int, reps: int, weight: float = 0, workout_id: int | None = None) -> int:
        kind = self.exercise(exercise_id).kind
        return self.gym.save_set(
            None,
            exercise_id=exercise_id,
            workout_id=workout_id,
            done_at=utc_now_iso(),
            **_result(kind, reps, weight),
        )

    def change_set(self, item: GymSet, reps: int, weight: float = 0) -> None:
        self.gym.save_set(item.id, **_result(self.exercise(item.exercise_id).kind, reps, weight))

    def remove_set(self, set_id: int) -> None:
        self.gym.delete_set(set_id)

    def today(self) -> dict[int, list[GymSet]]:
        """The sets of today, by exercise."""
        found: dict[int, list[GymSet]] = {}
        for item in self.gym.sets_since(_start_of(local_today())):
            found.setdefault(item.exercise_id, []).append(item)
        return found

    def last_time(self, exercise_id: int, before: date | None = None) -> Day | None:
        """The previous day of this exercise, which is what the person wants to beat."""
        limit = before or local_today()
        return next((item for item in reversed(self.history(exercise_id)) if item.day < limit), None)

    # Progress

    def history(self, exercise_id: int) -> list[Day]:
        kind, by_day = self.exercise(exercise_id).kind, {}
        for item in self.gym.sets(exercise_id):
            if day := local_day(item.done_at):
                by_day.setdefault(day, []).append(item)
        return [_day(day, kind, sets) for day, sets in sorted(by_day.items())]

    def week(self) -> Week:
        """From Monday until now."""
        today = local_today()
        done = self.gym.sets_since(_start_of(today - timedelta(days=today.weekday())))
        exercises, muscles = {item.id: item for item in self.gym.exercises()}, {}
        volume = 0.0
        for item in done:
            exercise = exercises[item.exercise_id]
            muscles[exercise.muscle] = muscles.get(exercise.muscle, 0) + 1
            if exercise.kind == "weight":
                volume += item.weight * item.reps
        ordered = sorted(muscles.items(), key=lambda pair: (-pair[1], pair[0]))
        return Week(len({local_day(item.done_at) for item in done}), len(done), volume, ordered)


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > 60:
        raise ValidationError("Escreva um nome de até 60 letras.")
    return name


def _plan(sets: int, reps: int) -> dict:
    if not 1 <= int(sets) <= 20 or not 1 <= int(reps) <= MAX_REPS["time"]:
        raise ValidationError("Use de 1 a 20 séries e pelo menos 1 repetição.")
    return {"sets": int(sets), "reps": int(reps)}


def _result(kind: str, reps: int, weight: float) -> dict:
    if not 1 <= int(reps) <= MAX_REPS[kind]:
        raise ValidationError("Informe o tempo." if kind == "time" else "Informe as repetições.")
    if not 0 <= float(weight) <= MAX_WEIGHT:
        raise ValidationError(f"A carga vai de 0 a {MAX_WEIGHT} kg.")
    return {"reps": int(reps), "weight": round(float(weight), 2) if kind == "weight" else 0}


def _start_of(day: date) -> str:
    """The dates are kept in UTC, always in the same format, so they compare as text."""
    return datetime.combine(day, time()).astimezone().astimezone(UTC).isoformat(timespec="seconds")


def _day(day: date, kind: str, sets: list[GymSet]) -> Day:
    if kind != "weight":
        return Day(day, sets, max(item.reps for item in sets), sum(item.reps for item in sets), 0)
    estimates = [
        item.weight * (1 + item.reps / 30) if item.reps > 1 else item.weight
        for item in sets
        if item.reps <= RELIABLE_REPS
    ]
    return Day(
        day,
        sets,
        max(item.weight for item in sets),
        sum(item.weight * item.reps for item in sets),
        max(estimates, default=0),
    )


def weight_text(weight: float) -> str:
    return f"{weight:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"


def time_text(seconds: int) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}min {seconds}s" if minutes and seconds else f"{minutes}min" if minutes else f"{seconds}s"


def set_text(kind: str, weight: float, reps: int) -> str:
    if kind == "time":
        return time_text(reps)
    return f"{weight_text(weight)} × {reps}" if kind == "weight" else f"{reps} rep."
