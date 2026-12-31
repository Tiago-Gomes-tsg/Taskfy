"""What was trained, and how the body changed, in a day, week, month or year.

The rules here are repeated in celular/src/relatorio_academia.js, for the phone.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from taskfy.core.models.entities import GymSet
from taskfy.core.services.achievement_service import number_text
from taskfy.core.services.body_service import BodyService, Change
from taskfy.core.services.gym_service import GymService, lifted
from taskfy.core.time_utils import local_day, local_today

KINDS = (("day", "Dia"), ("week", "Semana"), ("month", "Mês"), ("year", "Ano"))
BEFORE = {"day": "o dia anterior", "week": "a semana anterior", "month": "o mês anterior", "year": "o ano anterior"}
WEEK = ("seg", "ter", "qua", "qui", "sex", "sáb", "dom")
DAY = ("segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo")
MONTHS = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class Totals:
    days: int
    sets: int
    volume: float
    minutes: int  # From the start of the first set to the end of the last one of each day.

    @property
    def numbers(self) -> list[tuple[str, str]]:
        return [
            (str(self.days), "dia treinado" if self.days == 1 else "dias treinados"),
            (str(self.sets), "série" if self.sets == 1 else "séries"),
            (_kilos(self.volume), "levantados"),
            (_time(self.minutes), "de treino"),
        ]


@dataclass(frozen=True, slots=True)
class Work:
    """One exercise in the period."""

    name: str
    sets: int
    days: int
    volume: float

    @property
    def text(self) -> str:
        count = f"{self.sets} {'série' if self.sets == 1 else 'séries'} em {self.days} {'dia' if self.days == 1 else 'dias'}"
        return count + (f", {_kilos(self.volume)}" if self.volume else "")


@dataclass(frozen=True, slots=True)
class Report:
    kind: str
    start: date
    end: date
    totals: Totals
    before: Totals
    partial: bool  # The period is not over, so the one before is counted up to the same point.
    bars: list[tuple[str, int]]  # Sets by day, or by month in a year. Empty for one day.
    muscles: list[tuple[str, int]]
    exercises: list[Work]
    records: list[tuple[date, str]]  # The last one of each exercise.
    body: list[Change]

    @property
    def title(self) -> str:
        return period_title(self.kind, self.start)

    @property
    def before_text(self) -> str:
        """What the numbers are compared with."""
        return BEFORE[self.kind] + (", até o mesmo ponto" if self.partial and self.kind != "day" else "")

    def lines(self) -> list[str]:
        def text(totals: Totals) -> str:
            return ", ".join(" ".join(pair) for pair in totals.numbers)

        lines = [f"Academia e corpo, {self.title}", text(self.totals) if self.totals.sets else "Nenhuma série neste período."]
        lines.append(f"Para comparar, {self.before_text}: {text(self.before) if self.before.sets else 'nenhuma série'}")
        if self.muscles:
            lines.append("Séries por grupo: " + "; ".join(f"{name} {count}" for name, count in self.muscles))
        lines += [f"{item.name}: {item.text}" for item in self.exercises]
        if self.records:
            lines.append("Recordes: " + "; ".join(f"{title}, em {day:%d/%m/%Y}" for day, title in self.records))
        return lines + [f"Corpo, {item.text}" for item in self.body]


class GymReport:
    def __init__(self, gym: GymService, body: BodyService):
        self.gym, self.body = gym, body

    def report(self, kind: str, day: date | None = None) -> Report:
        """The period of a kind that has the date in it."""
        today = local_today()
        start, end = period(kind, day or today)
        previous = period(kind, start - timedelta(days=1))
        partial = start <= today < end or start == today
        stop = min(previous[1], previous[0] + (today - start)) if partial else previous[1]
        by_day: dict[date, list[GymSet]] = {}
        for item in self.gym.gym.sets():
            by_day.setdefault(local_day(item.done_at), []).append(item)
        inside = {when: sets for when, sets in by_day.items() if start <= when <= end}
        done = [item for sets in inside.values() for item in sets]
        exercises = {item.id: item for item in self.gym.gym.exercises()}
        muscles, works = {}, {}
        for item in done:
            muscle = exercises[item.exercise_id].muscle
            muscles[muscle] = muscles.get(muscle, 0) + 1
            works.setdefault(item.exercise_id, []).append(item)
        records = {}
        for item, exercise, best in sorted(self.gym.records(), key=lambda one: one[2].moment):
            if start <= best.day <= end:
                records[exercise.id] = (best.day, item.title)
        return Report(
            kind,
            start,
            end,
            self._totals(inside),
            self._totals({when: sets for when, sets in by_day.items() if previous[0] <= when <= stop}),
            partial,
            _bars(kind, start, end, inside),
            sorted(muscles.items(), key=lambda pair: (-pair[1], pair[0])),
            sorted(
                (
                    Work(exercises[key].name, len(sets), len({local_day(item.done_at) for item in sets}), lifted(sets))
                    for key, sets in works.items()
                ),
                key=lambda work: (-work.sets, work.name),
            ),
            sorted(records.values(), key=lambda pair: (-pair[0].toordinal(), pair[1])),
            self.body.changes(start, end),
        )

    def _totals(self, by_day: dict[date, list[GymSet]]) -> Totals:
        done = [item for sets in by_day.values() for item in sets]
        return Totals(len(by_day), len(done), lifted(done), sum(self.gym.minutes(sets) for sets in by_day.values()))


def period(kind: str, day: date) -> tuple[date, date]:
    """The first and the last date. A week goes from Monday to Sunday."""
    if kind == "week":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if kind == "month":
        start = day.replace(day=1)
        return start, (start + timedelta(days=31)).replace(day=1) - timedelta(days=1)
    if kind == "year":
        return date(day.year, 1, 1), date(day.year, 12, 31)
    return day, day


def beside(kind: str, day: date, step: int) -> date:
    """A date in the next period, or in the one before."""
    start, end = period(kind, day)
    return end + timedelta(days=1) if step > 0 else start - timedelta(days=1)


def period_title(kind: str, day: date) -> str:
    start, end = period(kind, day)
    if kind == "week":
        return f"{start:%d/%m/%Y} a {end:%d/%m/%Y}"
    if kind == "month":
        return f"{MONTHS[start.month - 1]} de {start.year}"
    if kind == "year":
        return str(start.year)
    return f"{DAY[start.weekday()]}, {start:%d/%m/%Y}"


def _bars(kind: str, start: date, end: date, by_day: dict[date, list[GymSet]]) -> list[tuple[str, int]]:
    if kind == "day":
        return []
    if kind == "year":
        months = [0] * 12
        for when, sets in by_day.items():
            months[when.month - 1] += len(sets)
        return [(name[:3], count) for name, count in zip(MONTHS, months, strict=True)]
    dates = [start + timedelta(days=index) for index in range((end - start).days + 1)]
    return [(WEEK[item.weekday()] if kind == "week" else str(item.day), len(by_day.get(item, []))) for item in dates]


def _kilos(value: float) -> str:
    """From a tonne on, a fraction of a kilo only gets in the way."""
    return f"{number_text(round(value, 1) if value < 1000 else int(value + 0.5))} kg"


def _time(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return " ".join(text for text in (f"{hours} h" if hours else "", f"{rest} min" if rest or not hours else "") if text)
