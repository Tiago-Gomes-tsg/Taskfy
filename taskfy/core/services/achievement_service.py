"""Achievements of every area of the app, and undoing them.

There are two kinds. A source works them out from the data of its area, as the records of load at the gym do, and
nothing is kept: correcting the data corrects them. The others are goals, made by the person or by the AI, which are
won by themselves when a measure reaches the target, or by hand when they have no measure.

An area takes part with `add_measure`, for what goals can count, and `add_source`, for what its data tells.
The rules here are repeated in celular/src/conquistas.js, for the phone.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import AchievementGoal
from taskfy.core.repositories.achievement_repository import AchievementRepository
from taskfy.core.text import fold
from taskfy.core.time_utils import utc_now_iso

AREAS = {"study": "Estudo", "gym": "Academia", "tasks": "Tarefas", "life": "Vida"}
MOST = 1_000_000_000


@dataclass(frozen=True, slots=True)
class Measure:
    """Something that a goal can count. `value` gets the subject, which is empty when there is none to choose."""

    key: str  # Equal on the PC and on the phone, such as gym.load.
    area: str
    title: str
    unit: str
    value: Callable[[str], float]
    subjects: Callable[[], list[str]] | None = None


@dataclass(frozen=True, slots=True)
class Fix:
    """What undoing can correct in the data: the person tells the right value."""

    label: str
    value: float
    unit: str = ""


@dataclass(frozen=True, slots=True)
class Achievement:
    mark: str  # Names it among all of them.
    area: str
    title: str
    detail: str = ""
    earned_at: str | None = None
    progress: float = 1  # From 0 to 1.
    progress_text: str = ""
    undo: str = ""  # What undoing does, in words. Empty when it cannot be undone.
    fix: Fix | None = None
    goal_id: int | None = None
    by_hand: bool = False


@dataclass(frozen=True, slots=True)
class Source:
    earned: Callable[[], list[Achievement]]
    undo: Callable[[Achievement, float | None], None]


class AchievementService:
    def __init__(self, repository: AchievementRepository):
        self.repository = repository
        self._measures: dict[str, Measure] = {}
        self._sources: dict[str, Source] = {}
        self._seen: dict[str, set[str]] = {}

    # What each area brings

    def add_measure(self, measure: Measure) -> None:
        self._measures[measure.key] = measure

    def add_source(
        self,
        area: str,
        earned: Callable[[], list[Achievement]],
        undo: Callable[[Achievement, float | None], None],
    ) -> None:
        self._sources[area] = Source(earned, undo)

    def measures(self, area: str | None = None) -> list[Measure]:
        return [item for item in self._measures.values() if area in (None, item.area)]

    # Reading

    def goals(self) -> list[AchievementGoal]:
        return self.repository.goals()

    def earned(self, area: str | None = None) -> list[Achievement]:
        """From the newest to the oldest."""
        found = [self._shown(goal) for goal in self._check(area) if goal.earned_at]
        for name, source in self._sources.items():
            if area in (None, name):
                found += source.earned()
        return sorted(found, key=lambda item: item.earned_at or "", reverse=True)

    def waiting(self, area: str | None = None) -> list[Achievement]:
        """The goals not won yet, starting with the closest one."""
        found = [self._shown(goal) for goal in self._check(area) if not goal.earned_at]
        return sorted(found, key=lambda item: -item.progress)

    def fresh(self, area: str) -> list[Achievement]:
        """Those won since the last time this was asked, to celebrate after something was done.

        Ask once when the page opens, so that what came from another device is not taken as new.
        """
        before = self._seen.get(area)
        waiting = {goal.id for goal in self.goals() if goal.area == area and not goal.earned_at}
        earned = self.earned(area)
        self._seen[area] = {item.mark for item in earned}
        if before is None:
            return [item for item in earned if item.goal_id in waiting]
        return [item for item in earned if item.mark not in before]

    # Goals

    def create(
        self,
        area: str,
        title: str,
        detail: str = "",
        measure: str = "",
        target: float = 1,
        subject: str = "",
        *,
        from_now: bool = False,
        earned: bool = False,
    ) -> int:
        title, detail, subject = " ".join(title.split()), detail.strip(), subject.strip()
        if area not in AREAS:
            raise ValidationError("Escolha a área da conquista.")
        if not title or len(title) > 80 or len(detail) > 300:
            raise ValidationError("Escreva um nome de até 80 letras e uma descrição de até 300.")
        if any(goal.area == area and fold(goal.title) == fold(title) for goal in self.goals()):
            raise ValidationError("Já existe uma conquista com esse nome.")
        start = 0.0
        if measure:
            subject, now = self._measured(measure, area, subject)
            if not math.isfinite(target) or not 0 < target <= MOST:
                raise ValidationError("A meta precisa ser maior que zero.")
            start = now if from_now else 0.0
            if now - start >= target and not earned:
                raise ValidationError(f"Você já passou dessa meta: hoje está em {number_text(now)}.")
        return self.repository.add(
            area=area,
            title=title,
            detail=detail,
            measure=measure,
            subject=subject,
            target=round(float(target), 2),
            start=start,
            earned_at=utc_now_iso() if earned else None,
        )

    def _measured(self, key: str, area: str, subject: str) -> tuple[str, float]:
        measure = self._measures.get(key)
        if not measure or measure.area != area:
            known = ", ".join(item.key for item in self.measures(area)) or "nenhuma"
            raise ValidationError(f"Medidas desta área: {known}.")
        if not measure.subjects:
            return "", measure.value("")
        found = next((name for name in measure.subjects() if fold(name) == fold(subject)), None)
        if found is None:
            raise ValidationError(f"Escolha do que contar em {measure.title}.")
        return found, measure.value(found)

    def give(self, goal_id: int) -> None:
        """Won by hand."""
        if self._goal(goal_id).measure:
            raise ValidationError("Esta conquista é ganha sozinha, quando a meta é alcançada.")
        self.repository.change(goal_id, earned_at=utc_now_iso())

    def remove(self, goal_id: int) -> None:
        self.repository.remove(goal_id)

    def rename_subject(self, area: str, old: str, new: str) -> None:
        """What the goals count changed its name."""
        self.repository.rename_subject(area, old, new)

    def undo(self, item: Achievement, value: float | None = None) -> None:
        """Take back one that was won by mistake. `value` is the right one, when `item.fix` asks for it."""
        if not item.undo:
            raise ValidationError("Esta conquista não pode ser desfeita.")
        self._seen.get(item.area, set()).discard(item.mark)  # Winning it again is news again.
        if item.goal_id is None:
            self._sources[item.area].undo(item, value)
            for goal in self.goals():  # Those that the same mistake had given.
                if goal.area == item.area and goal.earned_at and goal.measure in self._measures and self._value(goal) < goal.target:
                    self.repository.change(goal.id, earned_at=None)
                    self._seen.get(item.area, set()).discard(f"goal.{goal.id}")
            return
        goal = self._goal(item.goal_id)
        self.repository.change(goal.id, earned_at=None, held=self._value(goal) if goal.measure else None)

    def _goal(self, goal_id: int) -> AchievementGoal:
        found = next((goal for goal in self.goals() if goal.id == goal_id), None)
        if not found:
            raise NotFoundError("Esta conquista não existe mais.")
        return found

    def _value(self, goal: AchievementGoal) -> float:
        measure = self._measures.get(goal.measure)
        return measure.value(goal.subject) - goal.start if measure else 0.0

    def _check(self, area: str | None) -> list[AchievementGoal]:
        """The goals of the area, after giving those that have reached their target."""
        goals = [goal for goal in self.goals() if area in (None, goal.area)]
        for goal in goals:
            if goal.earned_at or not goal.measure:
                continue
            value = self._value(goal)
            if goal.held is not None and value < goal.held:
                goal.held = None if value < goal.target else value  # What was wrong has been corrected.
                self.repository.change(goal.id, held=goal.held)
            if value >= goal.target and (goal.held is None or value > goal.held):
                goal.earned_at = utc_now_iso()
                self.repository.change(goal.id, earned_at=goal.earned_at, held=None)
        return goals

    def _shown(self, goal: AchievementGoal) -> Achievement:
        measure = self._measures.get(goal.measure)
        value = 0.0 if goal.earned_at else max(0.0, self._value(goal))
        unit = f" {measure.unit}" if measure and measure.unit else ""
        if goal.earned_at:
            progress, text = 1.0, ""
        elif goal.measure:
            progress = min(1.0, value / goal.target) if goal.target > 0 else 0.0
            text = f"{number_text(value)} de {number_text(goal.target)}{unit}"
        else:
            progress, text = 0.0, "Você marca quando conseguir"
        about = f"{measure.title}{f' em {goal.subject}' if goal.subject else ''}" if measure else ""
        return Achievement(
            mark=f"goal.{goal.id}",
            area=goal.area,
            title=goal.title,
            detail=goal.detail or about,
            earned_at=goal.earned_at,
            progress=progress,
            progress_text=text,
            undo="Ela volta para as metas em andamento." if goal.earned_at else "",
            goal_id=goal.id,
            by_hand=not goal.measure,
        )


def number_text(value: float) -> str:
    """1234.5 as 1.234,5."""
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return text.translate(str.maketrans(",.", ".,"))
