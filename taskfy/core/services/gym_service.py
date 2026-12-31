from __future__ import annotations

import base64
import binascii
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, time, timedelta
from functools import cache
from itertools import groupby
from pathlib import Path

from taskfy.app.config import project_root
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import GymDay, GymEnd, GymExercise, GymItem, GymSet, GymWorkout
from taskfy.core.repositories.gym_repository import GymRepository
from taskfy.core.services.achievement_service import (
    Achievement,
    AchievementService,
    Fix,
    Measure,
    number_text,
)
from taskfy.core.text import fold
from taskfy.core.time_utils import local_day, local_today, to_local, utc_now_iso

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
# How a weight is told. Without a choice it is only a number: nothing is said about it, and it counts once.
ASSIST = "assist"
COUNTS = {
    "total": "Peso total", "side": "Peso de cada lado", "body": "Peso do corpo, com carga extra", ASSIST: "Ajuda da máquina",
    "": "Não informado",
}  # fmt: skip
COUNTS_HELP = {
    "total": "Barra ou máquina: o número é tudo o que você levanta", "side": "Halteres, ou um braço ou perna por vez: conta duas vezes no volume",
    "body": "Barra fixa ou paralelas: anote só a carga extra", ASSIST: "Máquina que ajuda na barra fixa ou nas paralelas: menos ajuda é melhor",
}  # fmt: skip
UNTOLD = "-"  # In a set or load: it was written before the person said how.
MAX_WEIGHT = 1000
MAX_DROPS = 9
Drops = Sequence[tuple[float, int]]
MAX_REPS = {"weight": 1000, "reps": 1000, "time": 6 * 3600}
STEP = 2.5  # The usual next load, in kilos.
MOST = {"cardio": 300, "minutes": 600, "calories": 5000}  # Of what a workout plans.
MAX_REST = 900  # Seconds.
MAX_OPTIONS = 5  # For each exercise of a workout.
CARDIO = "Cardio"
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
    best: float  # Greatest load, or most repetitions or seconds. Of `same`.
    volume: float
    estimate: float  # Greatest load for a single repetition, by Epley. 0 when it cannot be told.
    same: list[GymSet]  # The ones whose weight is told as the exercise tells it now: the others do not compare.


@dataclass(frozen=True, slots=True)
class Best:
    """The greatest load of an exercise in one day, done in a set or written by hand. Or repetitions, or seconds."""

    day: date
    value: float
    moment: str
    counted: str = ""  # How the weight was told.


@dataclass(frozen=True, slots=True)
class Week:
    days: int
    sets: int
    volume: float
    muscles: list[tuple[str, int]]


def is_cardio(exercise: GymExercise) -> bool:
    return exercise.muscle == CARDIO and exercise.kind == "time"


def as_option(item: GymItem, planned: GymExercise, option: GymExercise) -> GymItem:
    """The plan for an option: as many sets, and the same repetitions unless one of them is measured by time."""
    same = (planned.kind == "time") == (option.kind == "time")
    return replace(item, exercise_id=option.id, reps=item.reps if same else 0, reps_max=item.reps_max if same else 0)


class GymService:
    """The rules here are repeated in celular/src/academia.js, for the phone."""

    def __init__(self, gym: GymRepository, achievements: AchievementService):
        self.gym = gym
        self.achievements = achievements
        self.followed = None  # Told of each set done or removed by the person. See workout_tasks.py.
        achievements.add_source("gym", self.earned, self.undo)
        for key, title, unit, value, kind in (
            ("gym.load", "Carga", "kg", self._record, "weight"),
            ("gym.reps", "Repetições em uma série", "", self._record, "reps"),
            ("gym.days", "Dias treinados", "dias", lambda _name: len({local_day(item.done_at) for item in gym.sets()}), ""),
            ("gym.sets", "Séries feitas", "séries", lambda _name: len(gym.sets()), ""),
            ("gym.volume", "Peso levantado, carga × repetições", "kg", lambda _name: lifted(gym.sets()), ""),
        ):
            subjects = (lambda k=kind: [item.name for item in self.exercises() if item.kind == k and item.counts != ASSIST]) if kind else None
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
            for option in self.gym.options():
                if option.exercise_id == exercise_id:
                    self.gym.delete_option(option.id)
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
        if exercise_id in self.places(workout_id):
            raise ValidationError("Este exercício já é uma opção de outro neste treino. Tire de lá antes.")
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

    # Options: what can be done in the place of an exercise. The sets of any of them count as the ones of the planned exercise.

    def options(self, workout_id: int) -> dict[int, list[GymExercise]]:
        """By planned exercise, in the order to try them."""
        exercises = {item.id: item for item in self.exercises()}
        planned = {item.id: item.exercise_id for item in self.gym.items(workout_id)}
        seen, found = set(planned.values()), {}
        for option in self.gym.options():
            # Two devices may have put the same exercise in two places: the first one stays.
            if option.item_id in planned and option.exercise_id in exercises and option.exercise_id not in seen:
                seen.add(option.exercise_id)
                found.setdefault(planned[option.item_id], []).append(exercises[option.exercise_id])
        return found

    def places(self, workout_id: int) -> dict[int, int]:
        """Each option with the planned exercise that it can replace."""
        return {option.id: planned for planned, options in self.options(workout_id).items() for option in options}

    def set_options(self, item_id: int, exercises: list[int]) -> None:
        """These options, in this order, and no other."""
        wanted = list(dict.fromkeys(exercises))
        workout = next((item.workout_id for one in self.workouts() for item in self.gym.items(one.id) if item.id == item_id), None)
        if workout is None:
            raise NotFoundError("Este exercício não está mais no treino.")
        if len(wanted) > MAX_OPTIONS:
            raise ValidationError(f"Cada exercício tem até {MAX_OPTIONS} opções.")
        planned = {item.exercise_id: item.id for item in self.gym.items(workout)}
        places = self.places(workout)
        for exercise_id in wanted:
            name = self.exercise(exercise_id).name
            if exercise_id in planned:
                raise ValidationError(f"{name} já está neste treino.")
            if exercise_id in places and planned[places[exercise_id]] != item_id:
                raise ValidationError(f"{name} já é opção de {self.exercise(places[exercise_id]).name} neste treino.")
        before = {}
        for option in self.gym.options():
            if option.item_id != item_id:
                continue
            if option.exercise_id in wanted and option.exercise_id not in before:
                before[option.exercise_id] = option
            else:
                self.gym.delete_option(option.id)
        for position, exercise_id in enumerate(wanted):
            now = before.get(exercise_id)
            if not now:
                self.gym.save_option(None, item_id=item_id, exercise_id=exercise_id, position=position)
            elif now.position != position:
                self.gym.save_option(now.id, position=position)

    def done_in(self, workout_id: int | None, done: dict[int, list[GymSet]]) -> dict[int, list[GymSet]]:
        """Sets by exercise, with the ones of an option under the planned exercise."""
        places, found = self.places(workout_id) if workout_id else {}, {}
        for exercise_id, sets in done.items():
            found.setdefault(places.get(exercise_id, exercise_id), []).extend(sets)
        return {key: sorted(sets, key=lambda item: (item.done_at, item.id)) for key, sets in found.items()}

    def cardio_on(self, day: date) -> int:
        """Seconds of cardio on a date."""
        cardio = {item.id for item in self.gym.exercises() if is_cardio(item)}
        return sum(item.reps for key, sets in self.sets_on(day).items() if key in cardio for item in sets)

    def minutes(self, sets: list[GymSet]) -> int:
        """From the start of the first set to the end of the last one, in one date. Only a timed one tells when it started."""
        timed = {item.id for item in self.gym.exercises() if item.kind == "time"}
        starts = [to_local(item.done_at) - timedelta(seconds=item.reps if item.exercise_id in timed else 0) for item in sets]
        return int((max(to_local(item.done_at) for item in sets) - min(starts)).total_seconds() // 60)

    def usual_workout(self, day: date) -> GymWorkout | None:
        """The one of the weekday, without looking at what changed on the date."""
        return next((item for item in self.workouts() if day.weekday() in item.days), None)

    def swap_of(self, day: date) -> GymDay | None:
        """What takes the place of the usual workout on this date. See workout_days.py."""
        return next((item for item in self.gym.days() if item.day == day.isoformat() and (item.rest or item.workout_id)), None)

    def workout_for(self, day: date | None = None) -> GymWorkout | None:
        day = day or local_today()
        if swap := self.swap_of(day):
            return next((item for item in self.workouts() if item.id == swap.workout_id), None)
        return self.usual_workout(day)

    # Doing it

    def log(self, exercise_id: int, reps: int, weight: float = 0, workout_id: int | None = None, drops: Drops = ()) -> int:
        """`drops` has the weight and the repetitions of each part done after lowering the weight, without resting."""
        set_id = self.record(exercise_id, reps, weight, workout_id, drops)
        if self.followed:
            self.followed(exercise_id, workout_id)
        return set_id

    def record(self, exercise_id: int, reps: int, weight: float = 0, workout_id: int | None = None, drops: Drops = ()) -> int:
        exercise = self.exercise(exercise_id)
        return self.gym.save_set(
            None,
            exercise_id=exercise_id,
            workout_id=workout_id,
            done_at=utc_now_iso(),
            **_result(exercise.kind, reps, weight),
            drops=_drops(exercise.kind, exercise.counts, weight, drops),
        )

    def change_set(self, item: GymSet, reps: int, weight: float = 0, drops: Drops | None = None) -> None:
        """The parts after lowering the weight stay as they were when they are not told."""
        kind = self.exercise(item.exercise_id).kind
        drops = item.parts[1:] if drops is None else drops
        self.gym.save_set(item.id, **_result(kind, reps, weight), drops=_drops(kind, item.counted, weight, drops))

    def remove_set(self, set_id: int) -> None:
        item = next((one for sets in self.today().values() for one in sets if one.id == set_id), None)
        self.gym.delete_set(set_id)
        if item and self.followed:
            self.followed(item.exercise_id, item.workout_id, removed=True)

    def today(self) -> dict[int, list[GymSet]]:
        """The sets of today, by exercise."""
        return self.sets_on(local_today())

    def sets_on(self, day: date) -> dict[int, list[GymSet]]:
        found: dict[int, list[GymSet]] = {}
        for item in self.gym.sets_since(_start_of(day)):
            if local_day(item.done_at) == day:
                found.setdefault(item.exercise_id, []).append(item)
        return found

    def end_of(self, day: date) -> GymEnd | None:
        """The person said that the training of this date was over. See workout_end.py. Without a set there is no training."""
        found = next((item for item in self.gym.ends() if item.day == day.isoformat()), None)
        return found if found and self.sets_on(day) else None

    def records_on(self, day: date) -> list[Achievement]:
        return [item for item, _exercise, best in self.records() if best.day == day]

    def last_time(self, exercise_id: int, before: date | None = None) -> Day | None:
        """The previous day of this exercise, which is what the person wants to beat."""
        limit = before or local_today()
        return next((item for item in reversed(self.history(exercise_id)) if item.day < limit), None)

    def last_same(self, exercise_id: int) -> Day | None:
        """The previous day with the weight told as now."""
        return next((item for item in reversed(self.history(exercise_id)) if item.day < local_today() and item.same), None)

    def guess(self, exercise_id: int, plan_reps: int = 0) -> tuple[float, int]:
        """Load and repetitions to start the next set with."""
        exercise = self.exercise(exercise_id)
        way = exercise.counts if exercise.kind == "weight" else ""
        if done := [item for item in self.today().get(exercise_id, []) if item.counted == way or exercise.kind != "weight"]:
            return done[-1].weight, done[-1].reps
        last = self.last_same(exercise_id)
        weight, reps = (last.same[0].weight, last.same[0].reps) if last else (0, plan_reps)
        loads = [item for item in self.gym.loads(exercise_id) if item.counted == way]
        if loads and (not last or loads[-1].day > last.day.isoformat()):
            weight = loads[-1].weight
        return weight, reps

    def suggestion(self, item: GymItem) -> float | None:
        """A greater load, or less help, when all that was planned was done the last time. In a range, up to its end."""
        exercise, last = self.exercise(item.exercise_id), self.last_same(item.exercise_id)
        if not last or not item.reps or exercise.kind != "weight" or (not last.best and exercise.counts != "body"):
            return None
        full = [done for done in last.same if done.weight == last.best and done.reps >= (item.reps_max or item.reps)]
        if len(full) < item.sets or _beats(self.guess(item.exercise_id)[0], last.best, exercise.counts):
            return None
        if exercise.counts == ASSIST:
            return max(0, last.best - STEP)
        return last.best + STEP if last.best + STEP <= MAX_WEIGHT else None

    # Loads

    def set_load(self, exercise_id: int, weight: float) -> None:
        """Write the load of today by hand, without a set."""
        if self.exercise(exercise_id).kind != "weight":
            raise ValidationError("Este exercício não usa carga.")
        weight, today = _result("weight", 1, weight)["weight"], local_today().isoformat()
        if not weight:
            raise ValidationError("Informe a carga.")
        now = next((item for item in self.gym.loads(exercise_id) if item.day == today), None)
        self.gym.save_load(now.id if now else None, exercise_id=exercise_id, day=today, weight=weight, counts="")

    def set_counts(self, exercise_id: int, counts: str, earlier: bool | None = None) -> None:
        """How the weight of an exercise is told. No number changes.

        `earlier` says that what is already written was told this way too. Without it, the first choice also holds for
        the past, and a later one only from now on.
        """
        exercise = self.exercise(exercise_id)
        if exercise.kind != "weight":
            raise ValidationError(f"{exercise.name} não usa carga.")
        if counts not in COUNTS:
            raise ValidationError("Escolha como o peso é contado.")
        if earlier is None:
            earlier = not exercise.counts or exercise.counts == counts and not self._told_apart(exercise)
        if earlier:
            self.gym.mark_weights(exercise_id, "", only_loose=False)
        elif counts != exercise.counts:
            self.gym.mark_weights(exercise_id, exercise.counts or UNTOLD, only_loose=True)
        self.gym.save_exercise(exercise_id, counts=counts)

    def _told_apart(self, exercise: GymExercise) -> bool:
        return any(item.counts for item in [*self.gym.sets(exercise.id), *self.gym.loads(exercise.id)])

    def has_weights(self, exercise_id: int) -> bool:
        """Something was already written, so changing how it is told asks about the past."""
        return self._used(exercise_id)

    def untold(self) -> list[tuple[GymExercise, str]]:
        """Exercises that do not say how the weight is told, with what the name suggests, for the person to check."""
        return [(item, counts_by_name(item.name)) for item in self.exercises() if item.kind == "weight" and not item.counts]

    def _bests_by_way(self) -> dict[int, dict[str, list[Best]]]:
        """The best of each day, by exercise and by how the weight is told: they are never compared with each other."""
        kinds = {item.id: item.kind for item in self.gym.exercises()}
        found: dict[int, dict[str, dict[date, Best]]] = {}

        def see(exercise_id: int, way: str, best: Best) -> None:
            days = found.setdefault(exercise_id, {}).setdefault(way, {})
            if best.day not in days or _beats(best.value, days[best.day].value, way):
                days[best.day] = best

        for item in self.gym.sets():
            if day := local_day(item.done_at):
                weighs = kinds[item.exercise_id] == "weight"
                way = item.counted if weighs else ""
                see(item.exercise_id, way, Best(day, item.weight if weighs else item.reps, item.done_at, way))
        for item in self.gym.loads():
            day = date.fromisoformat(item.day)
            # Only the day matters when it was written later than that.
            moment = item.created_at if local_day(item.created_at) == day else _start_of(day)
            see(item.exercise_id, item.counted, Best(day, item.weight, moment, item.counted))
        return {key: {way: [days[day] for day in sorted(days)] for way, days in ways.items()} for key, ways in found.items()}

    def bests(self) -> dict[int, list[Best]]:
        """The best of each day, by exercise, from the oldest to the newest.

        Only the weights told as the exercise tells them now, or as in the last time when there is none yet.
        """
        exercises, found = {item.id: item for item in self.gym.exercises()}, {}
        for key, ways in self._bests_by_way().items():
            found[key] = ways.get(exercises[key].counts) or max(ways.values(), key=lambda days: days[-1].moment)
        return found

    def _record(self, name: str) -> float:
        found = next((item for item in self.gym.exercises() if fold(item.name) == fold(name)), None)
        if not found or found.counts == ASSIST:
            return 0
        return max((item.value for item in self._bests_by_way().get(found.id, {}).get(found.counts, [])), default=0)

    # Achievements

    def records(self) -> list[tuple[Achievement, GymExercise, Best]]:
        """Each day in which an exercise passed its record."""
        exercises, found, marks = {item.id: item for item in self.gym.exercises()}, [], set()
        for exercise_id, ways in self._bests_by_way().items():
            for days in sorted(ways.values(), key=lambda item: item[0].moment):
                record = before = days[0].value
                for best in days[1:]:
                    if _beats(best.value, record, best.counted):
                        item = _new_record(exercises[exercise_id], best, record, before)
                        if item.mark in marks:  # Two ways in the same day.
                            item = replace(item, mark=f"{item.mark}.{best.counted}")
                        marks.add(item.mark)
                        found.append((item, exercises[exercise_id], best))
                        record = best.value
                    before = best.value
        return found

    def earned(self) -> list[Achievement]:
        """Each day in which an exercise passed its record, and the round numbers of training."""
        found = [item for item, _exercise, _best in self.records()]
        sets = self.gym.sets()
        days, total, steps, loads = set(), 0.0, list(TRAINED), list(LIFTED)
        for item in sets:
            days.add(local_day(item.done_at))
            total += lifted([item])
            if steps and len(days) >= steps[0]:
                count = steps.pop(0)
                title = "Primeiro treino" if count == 1 else f"{number_text(count)} treinos"
                found.append(Achievement(f"gym.days.{count}", "gym", title, "Dias diferentes com séries feitas", item.done_at))
            while loads and total >= loads[0] * 1000:
                count = loads.pop(0)
                title = f"{number_text(count)} tonelada{'s' if count > 1 else ''}"
                found.append(Achievement(f"gym.lifted.{count}", "gym", title, "Peso levantado, somando todas as séries", item.done_at))
        return found

    def undo(self, item: Achievement, value: float | None = None) -> None:
        """Correct what made a record: every set and load of that day with the wrong value gets the right one."""
        found = next(((exercise, best) for known, exercise, best in self.records() if known.mark == item.mark), None)
        if not found:
            return
        exercise, best = found
        value = item.fix.value if value is None else value
        weighs = exercise.kind == "weight"
        right = _result(exercise.kind, 1 if weighs else int(value), value if weighs else 0)
        for done in self.gym.sets(exercise.id):
            mine = done.weight == best.value and done.counted == best.counted if weighs else done.reps == best.value
            if mine and local_day(done.done_at) == best.day:
                self.gym.save_set(done.id, **({"weight": right["weight"]} if weighs else {"reps": right["reps"]}))
        for load in self.gym.loads(exercise.id):
            if weighs and load.day == best.day.isoformat() and load.weight == best.value and load.counted == best.counted:
                if right["weight"] and right["weight"] != item.fix.value:
                    self.gym.save_load(load.id, weight=right["weight"])
                else:
                    self.gym.delete_load(load.id)  # Back to what it was, as if it had not been written.

    # Progress

    def history(self, exercise_id: int) -> list[Day]:
        exercise, by_day = self.exercise(exercise_id), {}
        for item in self.gym.sets(exercise_id):
            if day := local_day(item.done_at):
                by_day.setdefault(day, []).append(item)
        return [_day(day, exercise, sets) for day, sets in sorted(by_day.items())]

    def week(self) -> Week:
        """From Monday until now."""
        today = local_today()
        done = self.gym.sets_since(_start_of(today - timedelta(days=today.weekday())))
        exercises, muscles = {item.id: item for item in self.gym.exercises()}, {}
        volume = 0.0
        for item in done:
            exercise = exercises[item.exercise_id]
            muscles[exercise.muscle] = muscles.get(exercise.muscle, 0) + 1
            volume += lifted([item])
        ordered = sorted(muscles.items(), key=lambda pair: (-pair[1], pair[0]))
        return Week(len({local_day(item.done_at) for item in done}), len(done), volume, ordered)


def _new_record(exercise: GymExercise, best: Best, record: float, before: float) -> Achievement:
    weighs = exercise.kind == "weight"

    def text(value: float) -> str:
        return weight_text(value, best.counted) if weighs else set_text(exercise.kind, 0, int(value))

    change = abs(best.value - record)
    more = f"{weight_text(change) if weighs else text(change)} {'a menos que o' if best.counted == ASSIST else 'acima do'}"
    label = {"weight": "Carga certa", "reps": "Repetições certas", "time": "Tempo certo, em segundos"}[exercise.kind]
    return Achievement(
        mark=f"gym.record.{exercise.id}.{best.day.isoformat()}",
        area="gym",
        title=f"{exercise.name}: {text(best.value)}",
        detail=f"{more} recorde anterior, de {text(record)}",
        earned_at=best.moment,
        undo=f"O que foi anotado com {text(best.value)} em {best.day:%d/%m} passa para o valor certo.",
        fix=Fix(label, before, "kg" if weighs else ""),
    )


def lifted(sets: list[GymSet]) -> float:
    """Both sides are lifted. The help of a machine is not, and the weight of the body is not known."""
    return sum(
        sum(weight * reps for weight, reps in item.parts) * {"side": 2, ASSIST: 0}.get(item.counted, 1) for item in sets
    )


def _beats(value: float, other: float, way: str) -> bool:
    return value < other if way == ASSIST else value > other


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


def _drops(kind: str, way: str, weight: float, drops: Drops) -> str:
    """As they are kept."""
    if drops and kind != "weight":
        raise ValidationError("Só um exercício com carga tem redução de peso.")
    if len(drops) > MAX_DROPS:
        raise ValidationError(f"Uma série tem até {MAX_DROPS} reduções de peso.")
    parts = [_result(kind, reps, weight) for weight, reps in drops]
    before = float(weight)
    for part in parts:
        if not _beats(before, part["weight"], way):
            raise ValidationError(
                "A cada trecho a ajuda da máquina aumenta." if way == ASSIST else "Cada trecho tem de ser mais leve que o anterior."
            )
        before = part["weight"]
    return " ".join(f"{part['weight']:.2f}".rstrip("0").rstrip(".") + f"x{part['reps']}" for part in parts)


def _start_of(day: date) -> str:
    """The dates are kept in UTC, always in the same format, so they compare as text."""
    return datetime.combine(day, time()).astimezone().astimezone(UTC).isoformat(timespec="seconds")


def _day(day: date, exercise: GymExercise, sets: list[GymSet]) -> Day:
    if exercise.kind != "weight":
        return Day(day, sets, max(item.reps for item in sets), sum(item.reps for item in sets), 0, sets)
    way = exercise.counts
    same = [item for item in sets if item.counted == way]
    weights = [item.weight for item in same]
    estimates = [
        item.weight * (1 + item.reps / 30) if item.reps > 1 else item.weight
        for item in same
        if item.reps <= RELIABLE_REPS and way not in ("body", ASSIST)
    ]
    return Day(
        day,
        sets,
        (min if way == ASSIST else max)(weights, default=0),
        lifted(sets),
        max(estimates, default=0),
        same,
    )


@cache
def drawings() -> dict[str, Drawing]:
    listed = json.loads(DRAWINGS.with_suffix(".json").read_text("utf-8"))
    return {item["key"]: Drawing(**item | {"words": tuple(item["words"])}) for item in listed}


@cache
def _drawings_by_name() -> dict[tuple[str, ...], Drawing]:
    return {plain_words(name): item for item in drawings().values() for name in (item.name, *item.words)}


def plain_words(name: str) -> tuple[str, ...]:
    """The words that tell an exercise, in any order: "Supino reto com halteres" and "Supino reto halter" are the same."""
    words = (word[:-1] if len(word) > 3 and word.endswith("s") else word for word in re.findall(r"[a-z0-9]+", fold(name)))
    return tuple(sorted({"halter" if word == "haltere" else word for word in words} - LITTLE))


def drawing_by_name(name: str) -> Drawing | None:
    """Only when the name is one of the known ones, never by resemblance. In "Agachamento ou no hack", the first."""
    known = _drawings_by_name()
    return known.get(plain_words(name)) or known.get(plain_words(re.split(r"\s+ou\s+", name, flags=re.I)[0]))


def drawing_of(exercise: GymExercise) -> Drawing | None:
    return drawings().get(exercise.drawing) if exercise.drawing else drawing_by_name(exercise.name)


def rest_text(exercise: GymExercise) -> str:
    """1min 20s a 1min 50s, or nothing."""
    # An older version on another device changes only the first number.
    return goal_text("time", exercise.rest_seconds, exercise.rest_max if exercise.rest_max > exercise.rest_seconds else 0)


def counts_by_name(name: str) -> str:
    """What the name suggests, or nothing. It is only a suggestion: the person says it."""
    words = set(plain_words(name))
    if words & {"graviton", "assistido", "assistida"}:
        return ASSIST
    if "halter" in words:
        return "side"
    return "total" if "barra" in words and not words & {"fixa", "paralela"} else ""


def weight_text(weight: float, way: str = "") -> str:
    """40 kg, 40 kg total, 12 kg cada lado, corpo + 5 kg or 15 kg de ajuda."""
    text = f"{weight:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " kg"
    if way == "body":
        return f"corpo + {text}" if weight else "peso do corpo"
    if way == ASSIST:
        return f"{text} de ajuda" if weight else "sem ajuda"
    return text + {"total": " total", "side": " cada lado"}.get(way, "")


def time_text(seconds: int) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    return f"{minutes}min {seconds}s" if minutes and seconds else f"{minutes}min" if minutes else f"{seconds}s"


def set_text(kind: str, weight: float, reps: int, way: str = "") -> str:
    if kind == "time":
        return time_text(reps)
    return f"{weight_text(weight, way)} × {reps}" if kind == "weight" else f"{reps} rep."


def done_text(kind: str, item: GymSet) -> str:
    """A set as it was done: 14 kg cada lado × 8 + 9 kg × 4."""
    first, *drops = item.parts
    return " + ".join([set_text(kind, *first, item.counted), *(f"{weight_text(weight)} × {reps}" for weight, reps in drops)])


def sets_text(kind: str, sets: list[GymSet]) -> str:
    """Repeated loads are written once: 40 kg × 10, 10, 8 e 42,5 kg × 6."""
    if kind != "weight":
        return ", ".join(done_text(kind, item) for item in sets)
    groups = groupby(sets, key=lambda item: (item.weight, item.counted, item.drops))
    return " e ".join(
        f"{weight_text(weight, way)} × {', '.join(str(item.reps) for item in group)}" if not drops else ", ".join(done_text(kind, item) for item in group)
        for (weight, way, drops), group in groups
    )


def next_drop(weight: float, reps: int, goal: int, way: str = "") -> tuple[float, int]:
    """A lighter weight to go on with, about a fifth less, and what is left of the goal. The person changes both."""
    step = max(STEP, round(weight * 0.2 / STEP) * STEP)
    return min(MAX_WEIGHT, weight + step) if way == ASSIST else max(0, weight - step), max(1, goal - reps)


def goal_text(kind: str, reps: int, reps_max: int = 0) -> str:
    """What is planned for each set: 10, 8 a 12, 8 a 12 rep. or 30s a 1min."""
    if kind == "time":
        return " a ".join(time_text(item) for item in (reps, reps_max) if item)
    return range_text(reps, reps_max) + (" rep." if kind == "reps" else "")


def range_text(low: int, high: int = 0) -> str:
    return f"{low} a {high}" if high else str(low)


def plan_text(workout: GymWorkout) -> str:
    """Cardio de 5 a 20 min, duração de 40 a 55 min, gasto estimado de 200 a 310 kcal."""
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
