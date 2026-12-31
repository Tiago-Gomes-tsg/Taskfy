from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from taskfy.core.errors import ValidationError
from taskfy.core.models.entities import GymExercise, GymSet, GymWorkout
from taskfy.core.services.achievement_service import Achievement
from taskfy.core.services.gym_service import GymService, lifted, sets_text, weight_text
from taskfy.core.services.workout_tasks import WorkoutTasks, title_of
from taskfy.core.time_utils import local_today


@dataclass(frozen=True)
class Training:
    """What was trained on one date. Every number comes from the sets, so correcting one corrects this."""

    day: date
    workout: GymWorkout | None
    said: bool  # The person said that it was over.
    done: list[tuple[GymExercise, list[GymSet]]]
    missing: list[tuple[GymExercise, int, int]]  # Sets done and planned. Only of today: the workout may have changed since.
    minutes: int  # From the start of the first set to the end of the last one.
    volume: float
    records: list[Achievement]
    cardio: tuple[int, int] = (0, 0)  # Minutes done and planned, when some are missing. Only of today too.

    @property
    def finished(self) -> bool:
        """The day that ends finishes it too, so nothing depends on remembering the button."""
        return self.said or self.day < local_today()

    @property
    def title(self) -> str:
        return title_of(self.workout) if self.workout else "Treino livre"

    @property
    def sets(self) -> int:
        return sum(len(sets) for _exercise, sets in self.done)

    @property
    def numbers(self) -> list[tuple[str, str]]:
        """Each number of the summary with what it is."""
        found = [(str(self.sets), "série" if self.sets == 1 else "séries"), (str(len(self.done)), "exercício" if len(self.done) == 1 else "exercícios")]
        if self.volume:
            found.append((weight_text(round(self.volume, 1)), "levantados"))
        if self.minutes:
            found.append((f"{self.minutes} min", "da primeira à última série"))
        return found

    @property
    def missing_text(self) -> str:
        texts = [f"{exercise.name} ({made} de {planned} séries)" for exercise, made, planned in self.missing]
        if self.cardio[1]:
            texts.append(f"cardio ({self.cardio[0]} de {self.cardio[1]} min)")
        return "; ".join(texts)

    def lines(self) -> list[str]:
        lines = [", ".join(" ".join(pair) for pair in self.numbers)]
        lines += [f"{exercise.name}: {sets_text(exercise.kind, sets)}" for exercise, sets in self.done]
        if self.records:
            lines.append(f"Recordes: {'; '.join(item.title for item in self.records)}")
        if self.missing_text:
            lines.append(f"Ficou faltando: {self.missing_text}")
        return lines


class WorkoutEnd:
    """Says that the training of today is over. The rules are repeated in celular/src/treino_feito.js.

    The sets are saved when they are done, never here. Reopening only takes the mark away.
    """

    def __init__(self, gym: GymService, tasks: WorkoutTasks):
        self.gym, self.tasks = gym, tasks

    def training(self, day: date | None = None, workout_id: int | None = None) -> Training | None:
        """What was done on a date, or nothing. `workout_id` is for one that is still open."""
        day = day or local_today()
        done = self.gym.sets_on(day)
        if not done:
            return None
        end = self.gym.end_of(day)
        sets = [item for items in done.values() for item in items]
        if end:
            workout_id = end.workout_id
        elif workout_id is None:
            used = [item.workout_id for item in sets if item.workout_id]
            workout_id = max(sorted(set(used), key=used.index), key=used.count, default=None)
        exercises = {item.id: item for item in self.gym.gym.exercises()}
        workout = next((item for item in self.gym.gym.workouts() if item.id == workout_id), None)
        plan = self.gym.items(workout.id) if workout and day == local_today() else []
        made = self.gym.done_in(workout.id, done) if plan else {}
        cardio = self.gym.cardio_on(day) // 60 if workout and day == local_today() else 0
        return Training(
            day,
            workout,
            bool(end),
            [(exercises[key], items) for key, items in done.items()],
            [(exercise, len(made.get(exercise.id, [])), item.sets) for item, exercise in plan if len(made.get(exercise.id, [])) < item.sets],
            self.gym.minutes(sets),
            lifted(sets),
            self.gym.records_on(day),
            (cardio, workout.cardio) if workout and day == local_today() and cardio < workout.cardio else (0, 0),
        )

    def finish(self, workout_id: int | None = None) -> Training:
        """Completes the task of today too. A step that was not done stays open in it."""
        today = local_today()
        training = self.training(today, workout_id)
        if not training:
            raise ValidationError("Registre pelo menos uma série antes de finalizar o treino.")
        if not training.said:
            self.gym.gym.save_end(today.isoformat(), training.workout.id if training.workout else None)
            if training.workout:
                self.tasks.ended(training.workout.id)
        return self.training(today)

    def reopen(self) -> bool:
        """The task stays completed: opening it again could repeat its next date. False when it was not finished."""
        today = local_today()
        found = self.gym.end_of(today)
        self.gym.gym.delete_end(today.isoformat())
        return bool(found)
