from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from functools import wraps

from taskfy.core import planner
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import GymDay, GymWorkout
from taskfy.core.services.gym_service import GymService
from taskfy.core.services.schedule_service import ScheduleService
from taskfy.core.services.workout_tasks import WorkoutTasks, title_of
from taskfy.core.time_utils import local_today

NAMES = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
FARTHEST = 60  # Days from today.


@dataclass(frozen=True)
class Missing:
    """A workout without a day."""

    day: date  # When it should have been done.
    workout: GymWorkout

    @property
    def title(self) -> str:
        return f"{title_of(self.workout)} pendente ({day_name(self.day)})"


@dataclass(frozen=True)
class DayLine:
    """A date of the week, for the list."""

    day: date
    title: str
    notes: list[str]
    changed: bool  # There is something to undo.

    @property
    def when(self) -> str:
        return f"{NAMES[self.day.weekday()].capitalize()}, {self.day:%d/%m}"


def _followed(action):
    """The schedule goes with the dates that changed, once, after the whole change."""

    @wraps(action)
    def run(self, *values, **named):
        if self._changing:
            return action(self, *values, **named)
        before, self._changing, self.told = self._swaps(), True, []
        try:
            return action(self, *values, **named)
        finally:
            self._changing, now = False, self._swaps()
            for day in sorted(day for day in before.keys() | now.keys() if before.get(day) != now.get(day)):
                happens = self.gym.workout_for(day) is not None if day in now else None
                self.told += self.schedule.follow_workout(day, happens)

    return run


class WorkoutDays:
    """Another workout on one date, without changing the week. The planner says what is still missing.

    Each date that is different is one row, so the sync carries it as a whole. The rules are repeated in
    celular/src/reposicao.js.
    """

    def __init__(self, gym: GymService, schedule: ScheduleService, tasks: WorkoutTasks):
        self.gym, self.schedule, self.tasks = gym, schedule, tasks
        self._changing = False
        self.told: list[str] = []  # What the last change did to the schedule, to show to the person.

    def _swaps(self) -> dict[date, tuple]:
        return {date.fromisoformat(row.day): (row.workout_id, row.rest) for row in self._rows() if row.workout_id or row.rest}

    # Reading

    def missing(self) -> list[Missing]:
        workouts = {item.id: item for item in self.gym.workouts()}
        return [Missing(day, workouts[key]) for day, key in self.schedule.open_workouts() if key in workouts]

    def mark(self, day: date | None = None) -> str:
        """What is different on this date, to write beside the workout."""
        day = day or local_today()
        swap = self.gym.swap_of(day)
        if not swap:
            return ""
        usual, now = self.gym.usual_workout(day), self.gym.workout_for(day)
        instead = f" no lugar de {title_of(usual)}" if usual else ""
        if swap.makes_up and now:
            return f"Reposição do {title_of(now)} ({day_name(date.fromisoformat(swap.makes_up))})"
        return f"Descanso{instead}" if swap.rest else f"Só nesta data{instead and ',' + instead}"

    def week(self) -> list[DayLine]:
        """From Monday to Sunday, and the later dates that are different."""
        today = local_today()
        monday = today - timedelta(days=today.weekday())
        rows = {date.fromisoformat(item.day): item for item in self._rows()}
        days = [monday + timedelta(days=step) for step in range(7)]
        days += [day for day in sorted(rows) if day > days[-1]]
        missing = {item.day: item for item in self.missing()}
        trained = self.schedule.activity()["gym"]
        found = []
        for day in days:
            workout, row = self.gym.workout_for(day), rows.get(day)
            notes = [self.mark(day)] if self.gym.swap_of(day) else []
            if day.isoformat() in trained:
                notes.append("finalizado" if self.gym.end_of(day) else "feito")
            if day in missing:
                notes.append(f"{title_of(missing[day].workout)} pendente")
            elif row and row.dismissed:
                notes.append("dispensado")
            title = title_of(workout) if workout else "Descanso" if row and row.rest else "Sem treino"
            found.append(DayLine(day, title, notes, bool(row)))
        return found

    def _rows(self) -> list[GymDay]:
        return [item for item in self.gym.gym.days() if _is_day(item.day)]

    def about(self, day: date) -> str:
        """The workout of a date in one line, for the schedule. Empty when there is none and nothing is missing."""
        line = next((item for item in self.week() if item.day == day), None)
        workout = self.gym.workout_for(day)
        notes = line.notes if line else [self.mark(day)]
        parts = [title_of(workout) if workout else "", *notes]
        found = [part for part in parts if part]
        return ", ".join([*found[:1], *(part[0].lower() + part[1:] for part in found[1:])])

    # Changing

    @_followed
    def swap(self, day: date, workout_id: int | None, makes_up: date | None = None) -> None:
        """Another workout on a date, or a rest with None. It makes up for the same workout when it is missing."""
        _check(day)
        if workout_id is not None and workout_id not in {item.id for item in self.gym.workouts()}:
            raise NotFoundError("Este treino não existe mais.")
        self.undo(day)
        usual = self.gym.usual_workout(day)
        if usual and usual.id == workout_id:
            return
        if workout_id is not None:
            makes_up = makes_up or next((item.day for item in self.missing() if item.workout.id == workout_id and item.day != day), None)
        if makes_up:
            self._forget(makes_up)
        self.gym.gym.save_day(
            day.isoformat(), workout_id=workout_id, rest=int(workout_id is None), makes_up=makes_up and makes_up.isoformat(), dismissed=0
        )
        if makes_up:
            self.tasks.move(workout_id, makes_up, day)
        if not usual:
            return
        # The workout that lost this date may already have another one.
        for item in self._rows():
            other = date.fromisoformat(item.day)
            if item.workout_id == usual.id and not item.makes_up and abs((other - day).days) <= planner.WINDOW:
                self.gym.gym.save_day(item.day, makes_up=day.isoformat())
                self.tasks.move(usual.id, day, other)
                return

    @_followed
    def make_up(self, workout_id: int, origin: date, day: date) -> None:
        """Do on `day` the workout of `origin`, which may be missing or still to come."""
        _check(day)
        usual = self.gym.usual_workout(day)
        if day == origin:
            self._forget(origin)
            self.undo(origin)
            return
        if usual and usual.id == workout_id:
            raise ValidationError(f"{NAMES[day.weekday()].capitalize()} já é dia de {title_of(usual)}. Escolha outra data.")
        now = self.gym.workout_for(origin)
        if origin >= local_today() and now and now.id == workout_id:
            self.swap(origin, None)
        elif any(item.day == origin.isoformat() and item.dismissed for item in self._rows()):
            self.gym.gym.save_day(origin.isoformat(), dismissed=0)
        self.swap(day, workout_id, origin)

    @_followed
    def move(self, day: date, to: date) -> None:
        """Do on another date the workout that a date shows."""
        workout = self.gym.workout_for(day)
        if not workout:
            raise NotFoundError("Não há treino nessa data.")
        swap = self.gym.swap_of(day)
        origin = date.fromisoformat(swap.makes_up) if swap and swap.makes_up else day
        if to != day:
            self.make_up(workout.id, origin, to)

    @_followed
    def undo(self, day: date) -> bool:
        """The date goes back to the usual. False when there was nothing different."""
        rows = self._rows()
        row = next((item for item in rows if item.day == day.isoformat()), None)
        if not row:
            return False
        self.gym.gym.delete_day(row.day)
        if row.workout_id and row.makes_up:
            self.tasks.move(row.workout_id, day, date.fromisoformat(row.makes_up))
        for item in rows:
            if item.makes_up == row.day and item.workout_id and day >= local_today():
                self.gym.gym.save_day(item.day, makes_up=None)  # Its workout is back on its own date.
                self.tasks.move(item.workout_id, date.fromisoformat(item.day), day)
        return True

    def _forget(self, origin: date) -> None:
        """The dates that would make up for this one."""
        for item in self._rows():
            if item.makes_up == origin.isoformat():
                self.undo(date.fromisoformat(item.day))

    @_followed
    def dismiss(self, day: date) -> Missing:
        """Stop waiting for the workout of this date."""
        found = next((item for item in self.missing() if item.day == day), None)
        if not found:
            raise NotFoundError(f"Não há treino pendente em {day:%d/%m/%Y}.")
        self.gym.gym.save_day(day.isoformat(), dismissed=1)
        return found


def day_name(day: date) -> str:
    """The weekday when it is near, or the date."""
    return NAMES[day.weekday()] if abs((local_today() - day).days) <= planner.WINDOW else f"{day:%d/%m}"


def _check(day: date) -> None:
    if abs((day - local_today()).days) > FARTHEST:
        raise ValidationError(f"Escolha uma data a até {FARTHEST} dias de hoje.")


def _is_day(text: str) -> bool:
    try:
        return bool(date.fromisoformat(text))
    except (TypeError, ValueError):
        return False
