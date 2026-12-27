from __future__ import annotations

import base64
import binascii
import json
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from pathlib import Path

from taskfy.app.config import project_root
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import GymExercise, GymItem, GymSet, GymWorkout
from taskfy.core.repositories.gym_repository import GymRepository
from taskfy.core.services.achievement_service import (
    Achievement,
    AchievementService,
    Fix,
    Measure,
    number_text,
)
from taskfy.core.text import fold
from taskfy.core.time_utils import local_day, local_today, utc_now_iso

# The phone reads the same file.
READY = project_root() / "taskfy" / "resources" / "academia.json"
DRAWINGS = project_root() / "taskfy" / "resources" / "exercicios"  # The list is in the .json of the same name.
NO_DRAWING = "-"
MUSCLES = (
    "Peito", "Costas", "Trapézio", "Ombros", "Ombro posterior", "Bíceps", "Tríceps", "Antebraço", "Pernas", "Panturrilha",
    "Glúteos", "Abdômen", "Cardio", "Outro",
)  # fmt: skip
# Groups that came later: where their exercises were kept before, and the words that tell them.
LATER = {
    "Antebraço": (("Bíceps", "Tríceps", "Outro"), ("punho", "antebraco")),
    "Trapézio": (("Costas", "Ombros", "Outro"), ("encolhimento", "trapezio")),
    "Panturrilha": (("Pernas", "Outro"), ("panturrilha", "gemeos")),
    "Ombro posterior": (("Ombros", "Costas", "Outro"), (
        "crucifixo inverso", "crucifixo invertido", "ombro posterior", "posterior de ombro", "deltoide posterior", "face pull",
    )),
}  # fmt: skip
KINDS = {"weight": "Carga e repetições", "reps": "Só repetições", "time": "Tempo"}
MAX_WEIGHT = 1000
MAX_REPS = {"weight": 1000, "reps": 1000, "time": 6 * 3600}
STEP = 2.5  # The usual next load, in kilos.
MOST = {"cardio": 300, "minutes": 600, "calories": 5000}  # Of what a workout plans.
MAX_REST = 900  # Seconds.
MAX_TEXT = 500  # Letters in the notes of an exercise and in what a workout is about.
MAX_PHOTO = 300_000  # Bytes. The screens make it smaller than this.
TRAINED = (1, 10, 25, 50, 100, 200, 300, 500, 1000)  # Days.
LIFTED = (1, 10, 50, 100, 250, 500, 1000)  # Tonnes.
LITTLE = {"de", "do", "da", "dos", "das", "no", "na", "nos", "nas", "com", "em", "o", "a", "os", "as", "e", "para", "c"}
RELIABLE_REPS = 12  # Above this the estimate of the greatest load is too far from reality.


@dataclass(frozen=True, slots=True)
class Drawing:
    """How an exercise is done, from the start to the end of the movement. A held one has a single position."""

    key: str
    name: str
    muscle: str
    about: str
    words: tuple[str, ...]  # Other names of the same exercise.
    turns: bool = False  # It alternates between two positions, with no start or end.

    @property
    def path(self) -> Path:
        return DRAWINGS / f"{self.key}.png"


@dataclass(frozen=True, slots=True)
class Day:
    """What was done of one exercise in one day."""

    day: date
    sets: list[GymSet]
    best: float  # Greatest load, or most repetitions or seconds.
    volume: float
    estimate: float  # Greatest load for a single repetition, by Epley. 0 when it cannot be told.


@dataclass(frozen=True, slots=True)
class Best:
    """The greatest load of an exercise in one day, done in a set or written by hand. Or repetitions, or seconds."""

    day: date
    value: float
    moment: str


@dataclass(frozen=True, slots=True)
class Week:
    days: int
    sets: int
    volume: float
    muscles: list[tuple[str, int]]


class GymService:
    """The rules here are repeated in celular/src/academia.js, for the phone."""

    def __init__(self, gym: GymRepository, achievements: AchievementService):
        self.gym = gym
        self.achievements = achievements
        achievements.add_source("gym", self.earned, self.undo)
        for key, title, unit, value, kind in (
            ("gym.load", "Carga", "kg", self._record, "weight"),
            ("gym.reps", "Repetições em uma série", "", self._record, "reps"),
            ("gym.days", "Dias treinados", "dias", lambda _name: len({local_day(item.done_at) for item in gym.sets()}), ""),
            ("gym.sets", "Séries feitas", "séries", lambda _name: len(gym.sets()), ""),
            ("gym.volume", "Peso levantado, carga × repetições", "kg", lambda _name: _lifted(gym.sets()), ""),
        ):
            subjects = (lambda k=kind: [item.name for item in self.exercises() if item.kind == k]) if kind else None
            achievements.add_measure(Measure(key, "gym", title, unit, value, subjects))

    # Exercises

    def exercises(self, *, archived: bool = False) -> list[GymExercise]:
        return [item for item in self.gym.exercises() if bool(item.archived_at) == archived]

    def exercise(self, exercise_id: int) -> GymExercise:
        found = next((item for item in self.gym.exercises() if item.id == exercise_id), None)
        if not found:
            raise NotFoundError("Este exercício não existe mais.")
        return found

    def save_exercise(
        self,
        name: str,
        muscle: str,
        kind: str = "weight",
        rest_seconds: int = 90,
        exercise_id: int | None = None,
        notes: str | None = None,
        rest_max: int | None = None,
        drawing: str | None = None,
    ) -> int:
        """The notes, the end of the range of rest and the drawing stay as they were when they are not told."""
        name = _name(name)
        if kind not in KINDS or muscle not in MUSCLES:
            raise ValidationError("Escolha o grupo muscular e o tipo de medida.")
        same = next((item for item in self.gym.exercises() if fold(item.name) == fold(name)), None)
        if same and same.id != exercise_id:
            if not same.archived_at or exercise_id is not None:
                raise ValidationError("Já existe um exercício com esse nome.")
            exercise_id = same.id  # It comes back with its history.
        if notes is not None and len(notes.strip()) > MAX_TEXT:
            raise ValidationError(f"As observações podem ter até {MAX_TEXT} letras.")
        if exercise_id is not None:
            before = self.exercise(exercise_id)
            if before.kind != kind and self._used(exercise_id):
                raise ValidationError("O tipo de medida não muda depois de registrar séries ou cargas. Crie outro exercício.")
            if before.name != name:
                self.achievements.rename_subject("gym", before.name, name)
        if drawing and drawing != NO_DRAWING and drawing not in drawings():
            raise ValidationError("Este desenho não existe.")
        if rest_max is None:
            rest_max = self.exercise(exercise_id).rest_max if exercise_id is not None else 0
            rest_max = rest_max if rest_max > rest_seconds else 0
        more = {} if notes is None else {"notes": notes.strip()}
        if drawing is not None:
            more["drawing"] = drawing
        more["rest_seconds"], more["rest_max"] = _range(
            *(max(0, min(MAX_REST, int(value))) for value in (rest_seconds, rest_max)), MAX_REST
        )
        return self.gym.save_exercise(
            exercise_id,
            **more,
            name=name,
            muscle=muscle,
            kind=kind,
            archived_at=None,
        )

    def ready_exercises(self) -> list[dict]:
        """Common exercises that the person does not have yet."""
        mine = {fold(item.name) for item in self.exercises()}
        return [item for item in json.loads(READY.read_text("utf-8")) if fold(item["name"]) not in mine]

    def misplaced(self) -> list[tuple[GymExercise, str]]:
        """Exercises made before their group existed, with the group where they fit."""
        return [
            (item, muscle)
            for item in self.exercises()
            for muscle, (before, words) in LATER.items()
            if item.muscle in before and any(word in fold(item.name) for word in words)
        ]

    def set_muscle(self, exercise_id: int, muscle: str) -> None:
        if muscle not in MUSCLES:
            raise ValidationError("Escolha o grupo muscular.")
        self.gym.save_exercise(exercise_id, muscle=muscle)

    def remove_exercise(self, exercise_id: int) -> bool:
        """Out of the list and of the workouts. True when it was kept hidden, because it has history."""
        used = self._used(exercise_id)
        if used:
            for workout in self.gym.workouts():
                for item in self.gym.items(workout.id):
                    if item.exercise_id == exercise_id:
                        self.gym.delete_item(item.id)
            self.gym.save_exercise(exercise_id, archived_at=utc_now_iso())
        else:
            self.gym.delete_exercise(exercise_id)
        return used

    def _used(self, exercise_id: int) -> bool:
        return bool(self.gym.sets(exercise_id) or self.gym.loads(exercise_id))

    def photos(self) -> dict[int, bytes]:
        """By exercise. One that arrived broken from another device is left out."""
        found = {}
        for exercise_id, image in self.gym.photos().items():
            try:
                found[exercise_id] = base64.b64decode(image, validate=True)
            except (binascii.Error, ValueError):
                continue
        return found

    def set_photo(self, exercise_id: int, jpeg: bytes | None) -> None:
        if jpeg is None:
            self.gym.delete_photo(exercise_id)
            return
        if not jpeg.startswith(b"\xff\xd8\xff") or len(jpeg) > MAX_PHOTO:
            raise ValidationError("Não foi possível usar esta foto.")
        self.gym.save_photo(self.exercise(exercise_id).id, base64.b64encode(jpeg).decode())

    # Workouts

    def workouts(self) -> list[GymWorkout]:
        """In the order of the week."""
        return sorted(self.gym.workouts(), key=lambda item: (item.days or [7], fold(item.name)))

    def items(self, workout_id: int) -> list[tuple[GymItem, GymExercise]]:
        exercises = {item.id: item for item in self.gym.exercises()}
        return [
            (item, exercises[item.exercise_id]) for item in self.gym.items(workout_id) if item.exercise_id in exercises
        ]

    def save_workout(
        self, name: str, days: list[int], workout_id: int | None = None, about: str | None = None, **plan: tuple[int, int]
    ) -> int:
        """`plan` has `cardio`, `minutes` and `calories`, each with its two ends. What is not told stays as it was."""
        name = _name(name)
        if any(fold(item.name) == fold(name) and item.id != workout_id for item in self.gym.workouts()):
            raise ValidationError("Já existe um treino com esse nome.")
        weekdays = ",".join(str(day) for day in sorted(set(days)) if 0 <= day <= 6)
        more = {} if about is None else {"about": about.strip()}
        if len(more.get("about", "")) > MAX_TEXT:
            raise ValidationError(f"A descrição pode ter até {MAX_TEXT} letras.")
        for key, ends in plan.items():
            more[key], more[f"{key}_max"] = _range(*ends, MOST[key])
        return self.gym.save_workout(workout_id, name=name, weekdays=weekdays, **more)

    def remove_workout(self, workout_id: int) -> None:
        """The sets already done stay in the history."""
        self.gym.delete_workout(workout_id)

    def add_item(self, workout_id: int, exercise_id: int, sets: int = 3, reps: int = 10, reps_max: int = 0) -> int:
        items = self.gym.items(workout_id)
        if any(item.exercise_id == exercise_id for item in items):
            raise ValidationError("Este exercício já está no treino.")
        position = max((item.position for item in items), default=-1) + 1
        return self.gym.save_item(
            None, workout_id=workout_id, exercise_id=exercise_id, position=position, **_plan(sets, reps, reps_max)
        )

    def plan_item(self, item_id: int, sets: int, reps: int, reps_max: int = 0) -> None:
        self.gym.save_item(item_id, **_plan(sets, reps, reps_max))

    def move_item(self, workout_id: int, item_id: int, step: int) -> None:
        items = self.gym.items(workout_id)
        here = next((index for index, item in enumerate(items) if item.id == item_id), None)
        if here is None or not 0 <= here + step < len(items):
            return
        items.insert(here + step, items.pop(here))
        self._place(items)

    def order_items(self, workout_id: int, exercises: list[int]) -> None:
        """These exercises first, in this order."""
        places = {exercise_id: place for place, exercise_id in enumerate(dict.fromkeys(exercises))}
        self._place(sorted(self.gym.items(workout_id), key=lambda item: places.get(item.exercise_id, len(places))))

    def _place(self, items: list[GymItem]) -> None:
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

    def guess(self, exercise_id: int, plan_reps: int = 0) -> tuple[float, int]:
        """Load and repetitions to start the next set with."""
        if done := self.today().get(exercise_id):
            return done[-1].weight, done[-1].reps
        last = self.last_time(exercise_id)
        weight, reps = (last.sets[0].weight, last.sets[0].reps) if last else (0, plan_reps)
        loads = self.gym.loads(exercise_id)
        if loads and (not last or loads[-1].day > last.day.isoformat()):
            weight = loads[-1].weight
        return weight, reps

    def suggestion(self, item: GymItem) -> float | None:
        """A greater load, when everything that was planned was done the last time. In a range, up to its end."""
        last = self.last_time(item.exercise_id)
        if not last or self.exercise(item.exercise_id).kind != "weight" or not last.best:
            return None
        full = [done for done in last.sets if done.weight == last.best and done.reps >= (item.reps_max or item.reps)]
        if len(full) < item.sets or last.best + STEP > MAX_WEIGHT or self.guess(item.exercise_id)[0] > last.best:
            return None
        return last.best + STEP

    # Loads

    def set_load(self, exercise_id: int, weight: float) -> None:
        """Write the load of today by hand, without a set."""
        if self.exercise(exercise_id).kind != "weight":
            raise ValidationError("Este exercício não usa carga.")
        weight, today = _result("weight", 1, weight)["weight"], local_today().isoformat()
        if not weight:
            raise ValidationError("Informe a carga.")
        now = next((item for item in self.gym.loads(exercise_id) if item.day == today), None)
        self.gym.save_load(now.id if now else None, exercise_id=exercise_id, day=today, weight=weight)

    def bests(self) -> dict[int, list[Best]]:
        """The best of each day, by exercise, from the oldest to the newest."""
        kinds = {item.id: item.kind for item in self.gym.exercises()}
        found: dict[int, dict[date, Best]] = {key: {} for key in kinds}
        for item in self.gym.sets():
            day = local_day(item.done_at)
            value = item.weight if kinds[item.exercise_id] == "weight" else item.reps
            days = found[item.exercise_id]
            if day and (day not in days or value > days[day].value):
                days[day] = Best(day, value, item.done_at)
        for item in self.gym.loads():
            day, days = date.fromisoformat(item.day), found[item.exercise_id]
            if day not in days or item.weight > days[day].value:
                # Only the day matters when it was written later than that.
                moment = item.created_at if local_day(item.created_at) == day else _start_of(day)
                days[day] = Best(day, item.weight, moment)
        return {key: [days[day] for day in sorted(days)] for key, days in found.items() if days}

    def _record(self, name: str) -> float:
        found = next((item for item in self.gym.exercises() if fold(item.name) == fold(name)), None)
        return max((item.value for item in self.bests().get(found.id, [])), default=0) if found else 0

    # Achievements

    def earned(self) -> list[Achievement]:
        """Each day in which an exercise passed its record, and the round numbers of training."""
        exercises, found = {item.id: item for item in self.gym.exercises()}, []
        for exercise_id, days in self.bests().items():
            exercise, record, before = exercises[exercise_id], days[0].value, days[0].value
            for best in days[1:]:
                if best.value > record:
                    found.append(_new_record(exercise, best, record, before))
                    record = best.value
                before = best.value
        sets = self.gym.sets()
        days, lifted, steps, loads = set(), 0.0, list(TRAINED), list(LIFTED)
        for item in sets:
            days.add(local_day(item.done_at))
            lifted += item.weight * item.reps
            if steps and len(days) >= steps[0]:
                count = steps.pop(0)
                title = "Primeiro treino" if count == 1 else f"{number_text(count)} treinos"
                found.append(Achievement(f"gym.days.{count}", "gym", title, "Dias diferentes com séries feitas", item.done_at))
            while loads and lifted >= loads[0] * 1000:
                count = loads.pop(0)
                title = f"{number_text(count)} tonelada{'s' if count > 1 else ''}"
                found.append(Achievement(f"gym.lifted.{count}", "gym", title, "Peso levantado, somando todas as séries", item.done_at))
        return found

    def undo(self, item: Achievement, value: float | None = None) -> None:
        """Correct what made a record: every set and load of that day with the wrong value gets the right one."""
        _gym, _record, key, day = item.mark.split(".")
        exercise, day = self.exercise(int(key)), date.fromisoformat(day)
        wrong = next((best.value for best in self.bests().get(exercise.id, []) if best.day == day), None)
        value = item.fix.value if value is None else value
        weighs = exercise.kind == "weight"
        right = _result(exercise.kind, 1 if weighs else int(value), value if weighs else 0)
        for done in self.gym.sets(exercise.id):
            if local_day(done.done_at) == day and (done.weight if weighs else done.reps) == wrong:
                self.gym.save_set(done.id, **({"weight": right["weight"]} if weighs else {"reps": right["reps"]}))
        for load in self.gym.loads(exercise.id):
            if weighs and load.day == day.isoformat() and load.weight == wrong:
                if right["weight"] and right["weight"] != item.fix.value:
                    self.gym.save_load(load.id, weight=right["weight"])
                else:
                    self.gym.delete_load(load.id)  # Back to what it was, as if it had not been written.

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


def _new_record(exercise: GymExercise, best: Best, record: float, before: float) -> Achievement:
    weighs = exercise.kind == "weight"

    def text(value: float) -> str:
        return weight_text(value) if weighs else set_text(exercise.kind, 0, int(value))

    label = {"weight": "Carga certa", "reps": "Repetições certas", "time": "Tempo certo, em segundos"}[exercise.kind]
    return Achievement(
        mark=f"gym.record.{exercise.id}.{best.day.isoformat()}",
        area="gym",
        title=f"{exercise.name}: {text(best.value)}",
        detail=f"{text(best.value - record)} acima do recorde anterior, de {text(record)}",
        earned_at=best.moment,
        undo=f"O que foi anotado com {text(best.value)} em {best.day:%d/%m} passa para o valor certo.",
        fix=Fix(label, before, "kg" if weighs else ""),
    )


def _lifted(sets: list[GymSet]) -> float:
    return sum(item.weight * item.reps for item in sets)


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > 60:
        raise ValidationError("Escreva um nome de até 60 letras.")
    return name


def _range(low: int, high: int, most: int) -> tuple[int, int]:
    """Both ends as they are kept: a single number has no end."""
    low, high = int(low), int(high)
    if not 0 <= low <= most or not 0 <= high <= most:
        raise ValidationError(f"Use números de 0 a {most}.")
    if high and high < low:
        raise ValidationError("Em uma faixa, o segundo número é o maior.")
    return (low, high if high > low else 0) if low else (high, 0)


def _plan(sets: int, reps: int, reps_max: int) -> dict:
    reps, reps_max = _range(reps, reps_max, MAX_REPS["time"])
    if not 1 <= int(sets) <= 20 or not reps:
        raise ValidationError("Use de 1 a 20 séries e pelo menos 1 repetição.")
    return {"sets": int(sets), "reps": reps, "reps_max": reps_max}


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


@cache
def drawings() -> dict[str, Drawing]:
    listed = json.loads(DRAWINGS.with_suffix(".json").read_text("utf-8"))
    return {item["key"]: Drawing(**item | {"words": tuple(item["words"])}) for item in listed}


@cache
def _drawings_by_name() -> dict[tuple[str, ...], Drawing]:
    return {_plain(name): item for item in drawings().values() for name in (item.name, *item.words)}


def _plain(name: str) -> tuple[str, ...]:
    """The words that tell an exercise, in any order: "Supino reto com halteres" and "Supino reto halter" are the same."""
    words = (word[:-1] if len(word) > 3 and word.endswith("s") else word for word in re.findall(r"[a-z0-9]+", fold(name)))
    return tuple(sorted({"halter" if word == "haltere" else word for word in words} - LITTLE))


def drawing_by_name(name: str) -> Drawing | None:
    """Only when the name is one of the known ones, never by resemblance. In "Remada curvada ou na máquina", the first."""
    known = _drawings_by_name()
    return known.get(_plain(name)) or known.get(_plain(re.split(r"\s+ou\s+", name, flags=re.I)[0]))


def drawing_of(exercise: GymExercise) -> Drawing | None:
    return drawings().get(exercise.drawing) if exercise.drawing else drawing_by_name(exercise.name)


def rest_text(exercise: GymExercise) -> str:
    """1min 30s a 2min, or nothing."""
    # An older version on another device changes only the first number.
    return goal_text("time", exercise.rest_seconds, exercise.rest_max if exercise.rest_max > exercise.rest_seconds else 0)


def weight_text(weight: float) -> str:
    return f"{weight:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"


def time_text(seconds: int) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}min {seconds}s" if minutes and seconds else f"{minutes}min" if minutes else f"{seconds}s"


def set_text(kind: str, weight: float, reps: int) -> str:
    if kind == "time":
        return time_text(reps)
    return f"{weight_text(weight)} × {reps}" if kind == "weight" else f"{reps} rep."


def goal_text(kind: str, reps: int, reps_max: int = 0) -> str:
    """What is planned for each set: 10, 8 a 12, 8 a 12 rep. or 30s a 1min."""
    if kind == "time":
        return " a ".join(time_text(item) for item in (reps, reps_max) if item)
    return range_text(reps, reps_max) + (" rep." if kind == "reps" else "")


def range_text(low: int, high: int = 0) -> str:
    return f"{low} a {high}" if high else str(low)


def plan_text(workout: GymWorkout) -> str:
    """Cardio de 10 a 15 min, duração de 65 a 85 min, gasto estimado de 390 a 690 kcal."""
    parts = [
        f"{title} de {range_text(low, high)} {unit}"
        for title, low, high, unit in (
            ("cardio", workout.cardio, workout.cardio_max, "min"),
            ("duração", workout.minutes, workout.minutes_max, "min"),
            ("gasto estimado", workout.calories, workout.calories_max, "kcal"),
        )
        if low
    ]
    text = ", ".join(parts)
    return text[:1].upper() + text[1:]
