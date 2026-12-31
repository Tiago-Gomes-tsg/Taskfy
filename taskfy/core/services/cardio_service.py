from __future__ import annotations

import json
from dataclasses import asdict, dataclass, replace

from taskfy.core.errors import ValidationError
from taskfy.core.models.entities import GymExercise
from taskfy.core.services.gym_service import MAX_REPS, GymService, time_text
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.time_utils import parse_iso, utc_now, utc_now_iso

KEY = "gym_timer"


@dataclass(frozen=True, slots=True)
class Timer:
    exercise_id: int
    workout_id: int | None
    goal: int  # Seconds, or 0 without one.
    started_at: str
    pause_seconds: int = 0
    paused_at: str | None = None

    @property
    def elapsed(self) -> int:
        end = parse_iso(self.paused_at) or utc_now()
        return max(0, int((end - parse_iso(self.started_at)).total_seconds()) - self.pause_seconds)


def clock(seconds: int) -> str:
    """5:03 or 1:05:03."""
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"


def goal_note(timer: Timer) -> str:
    if timer.paused_at:
        return "Em pausa"
    if not timer.goal:
        return "Sem meta"
    left = timer.goal - timer.elapsed
    return f"Faltam {clock(left)}" if left > 0 else f"Meta de {time_text(timer.goal)} alcançada"


class CardioService:
    """The timer of the cardio, and of any exercise measured by time. The rules are repeated in celular/src/cardio.js.

    Only the moment it started is kept, so it goes on with Taskfy closed. It belongs to this device: what the others
    receive is the set, written when it ends.
    """

    def __init__(self, gym: GymService, settings: SettingsService):
        self.gym, self.settings = gym, settings

    def now(self) -> Timer | None:
        try:
            timer = Timer(**json.loads(self.settings.get(KEY) or "null"))
        except (TypeError, ValueError):
            return None
        return timer if any(item.id == timer.exercise_id for item in self.gym.exercises()) else None

    def exercise(self) -> GymExercise | None:
        return self.gym.exercise(timer.exercise_id) if (timer := self.now()) else None

    def _keep(self, timer: Timer | None) -> None:
        self.settings.set(KEY, json.dumps(asdict(timer)) if timer else "")

    def start(self, exercise_id: int, goal: int = 0, workout_id: int | None = None) -> None:
        exercise = self.gym.exercise(exercise_id)
        if running := self.exercise():
            raise ValidationError(f"O cronômetro já está contando {running.name}. Termine ou descarte antes.")
        if exercise.kind != "time":
            raise ValidationError(f"{exercise.name} não é medido por tempo.")
        if not 0 <= goal <= MAX_REPS["time"]:
            raise ValidationError("A meta vai até 6 horas.")
        self._keep(Timer(exercise_id, workout_id, int(goal), utc_now_iso()))

    def pause(self) -> None:
        """Or go on, when it is already paused."""
        timer = self._running()
        if timer.paused_at:
            stopped = int((utc_now() - parse_iso(timer.paused_at)).total_seconds())
            self._keep(replace(timer, paused_at=None, pause_seconds=timer.pause_seconds + max(0, stopped)))
        else:
            self._keep(replace(timer, paused_at=utc_now_iso()))

    def finish(self) -> int:
        """Write the time as a set, and tell how many seconds it had."""
        timer = self._running()
        seconds = min(timer.elapsed, MAX_REPS["time"])
        if not seconds:
            raise ValidationError("O cronômetro acabou de começar.")
        workout = timer.workout_id if any(item.id == timer.workout_id for item in self.gym.workouts()) else None
        self.gym.log(timer.exercise_id, seconds, workout_id=workout)
        self._keep(None)
        return seconds

    def discard(self) -> None:
        self._keep(None)

    def _running(self) -> Timer:
        if not (timer := self.now()):
            raise ValidationError("O cronômetro não está contando.")
        return timer
