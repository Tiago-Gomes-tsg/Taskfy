"""Turns a sentence such as 'Pagar luz amanhã 18h #casa !alta' into task fields."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from taskfy.core.recurrence import RECURRENCE_LABELS
from taskfy.core.text import fold
from taskfy.core.time_utils import end_of_day, format_moment, local_now

_WEEKDAY_NAMES = ["segunda", "terca", "quarta", "quinta", "sexta", "sabado", "domingo"]
_WEEKDAY = "(" + "|".join(_WEEKDAY_NAMES) + ")(?:[- ]feira)?"

_RULES = [
    (r"\b(?:todo dia|todos os dias|diariamente)\b", "diaria"),
    (r"\b(?:todo dia util|(?:nos )?dias uteis)\b", "dias_uteis"),
    (r"\b(?:toda semana|semanalmente)\b", "semanal"),
    (r"\b(?:a cada 2 semanas|quinzenalmente)\b", "quinzenal"),
    (r"\b(?:todo mes|mensalmente)\b", "mensal"),
    (r"\b(?:todo ano|anualmente)\b", "anual"),
]


@dataclass
class QuickTask:
    title: str
    due: datetime | None = None
    estimated_minutes: int | None = None
    recurrence_rule: str | None = None
    category_id: int | None = None
    priority_id: int | None = None
    chips: list[str] = field(default_factory=list)

    def payload(self) -> dict:
        return {
            "title": self.title,
            "due_type": "datetime" if self.due else "none",
            "due_datetime": self.due.isoformat(timespec="seconds") if self.due else None,
            "estimated_minutes": self.estimated_minutes,
            "recurrence_rule": self.recurrence_rule,
            "category_id": self.category_id,
            "priority_id": self.priority_id,
        }


class _Text:
    """Text whose recognised parts are blanked out, with an accent-free twin for matching."""

    def __init__(self, text: str):
        self.raw = text
        folded = [fold(char) for char in text]
        # Matching relies on equal indexes, so characters that do not fold to one stay as they are.
        self.folded = "".join(f if len(f) == 1 else c for f, c in zip(folded, text, strict=True))

    def take(self, pattern: str) -> re.Match[str] | None:
        match = re.search(pattern, self.folded)
        if match:
            start, end = match.span()
            self.raw = self.raw[:start] + " " * (end - start) + self.raw[end:]
            self.folded = self.folded[:start] + " " * (end - start) + self.folded[end:]
        return match

    def rest(self) -> str:
        return re.sub(r"\s+", " ", self.raw).strip(" ,;-")


def parse_quick_task(
    text: str,
    *,
    categories: Iterable = (),
    priorities: Iterable = (),
    now: datetime | None = None,
) -> QuickTask:
    now = now or local_now()
    source = _Text(text)
    task = QuickTask(title="")

    category = _take_named(source, "#", list(categories))
    priority = _take_named(source, "!", list(priorities))

    weekday_from_rule: int | None = None
    if match := source.take(rf"\btod[ao]s? (?:as |os )?{_WEEKDAY}s?\b"):
        task.recurrence_rule = "semanal"
        weekday_from_rule = _WEEKDAY_NAMES.index(match.group(1))
    else:
        for pattern, rule in reversed(_RULES[:2]):
            if source.take(pattern):
                task.recurrence_rule = rule
                break
        else:
            for pattern, rule in _RULES[2:]:
                if source.take(pattern):
                    task.recurrence_rule = rule
                    break

    day = _take_day(source, now.date())
    if day is None and weekday_from_rule is not None:
        day = _next_weekday(now.date(), weekday_from_rule, allow_today=True)
    time = _take_time(source)
    task.estimated_minutes = _take_duration(source)

    if time is not None:
        base = day or now.date()
        due = datetime(base.year, base.month, base.day, *time).astimezone()
        if day is None and due <= now:
            due += timedelta(days=1)
        elif weekday_from_rule is not None and due <= now:
            due += timedelta(weeks=1)
        task.due = due
    elif day is not None:
        task.due = end_of_day(day)
    elif task.recurrence_rule:
        task.due = end_of_day(now.date())

    task.title = source.rest()
    if task.due:
        task.chips.append(format_moment(task.due.isoformat(), now=now))
    if task.recurrence_rule:
        task.chips.append(RECURRENCE_LABELS[task.recurrence_rule].lower())
    if task.estimated_minutes:
        task.chips.append(f"{task.estimated_minutes} min")
    if category:
        task.category_id = category.id
        task.chips.append(f"#{category.name}")
    if priority:
        task.priority_id = priority.id
        task.chips.append(f"!{priority.name}")
    return task


def _take_named(source: _Text, marker: str, items: list):
    """Matches '#casa' or a prefix such as '#cas'. Unknown names stay in the title."""
    for match in re.finditer(rf"(?:^|(?<=\s)){re.escape(marker)}([\w-]+)", source.folded):
        term = match.group(1)
        names = [(fold(item.name).replace(" ", "-"), item) for item in items]
        found = next((item for name, item in names if name == term), None) or next(
            (item for name, item in names if name.startswith(term)), None
        )
        if found:
            source.take(rf"(?:^|(?<=\s)){re.escape(marker + term)}(?![\w-])")
            return found
    return None


def _take_day(source: _Text, today: date) -> date | None:
    if source.take(r"\bdepois de amanha\b"):
        return today + timedelta(days=2)
    if source.take(r"\bamanha\b"):
        return today + timedelta(days=1)
    if source.take(r"\bhoje\b"):
        return today
    if match := source.take(r"\b(?:em|daqui a) (\d{1,3}) (dias?|semanas?)\b"):
        amount = int(match.group(1))
        return today + (
            timedelta(weeks=amount) if match.group(2).startswith("semana") else timedelta(days=amount)
        )
    for match in re.finditer(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?:/(\d{4}|\d{2}))?(?![\d/])", source.folded):
        parsed = _calendar_day(match.groups(), today)
        if parsed:
            source.take(rf"\b(?:no dia |dia |em )?(?<![\d/]){re.escape(match.group(0))}(?![\d/])")
            return parsed
    # A bare 'segunda' may be an ordinal ('a segunda parte'), so it needs context to be a date.
    pattern = (
        rf"\b(?:(?:na|no|nesta|neste|proxim[ao]) {_WEEKDAY}\b"
        rf"|{_WEEKDAY.replace('(?:[- ]feira)?', '[- ]feira')}\b"
        rf"|{_WEEKDAY}(?=\s*$|\s+(?:as |a |ate )?\d{{1,2}}(?:h|:)|\s+[#!]))"
    )
    if match := source.take(pattern):
        name = next(group for group in match.groups() if group)
        return _next_weekday(today, _WEEKDAY_NAMES.index(name))
    return None


def _calendar_day(parts: tuple[str | None, ...], today: date) -> date | None:
    day, month, year = int(parts[0]), int(parts[1]), parts[2]
    try:
        if year:
            return date(int(year) + (2000 if len(year) == 2 else 0), month, day)
        candidate = date(today.year, month, day)
        return candidate if candidate >= today else date(today.year + 1, month, day)
    except ValueError:
        return None


def _next_weekday(today: date, weekday: int, *, allow_today: bool = False) -> date:
    delta = (weekday - today.weekday()) % 7
    return today + timedelta(days=delta if delta or allow_today else 7)


def _take_time(source: _Text) -> tuple[int, int] | None:
    patterns = [
        r"\b(?:as|a|ate as|ate) (?P<h>[01]?\d|2[0-3])(?:h(?P<m>[0-5]\d)?|:(?P<m2>[0-5]\d))(?!\w)",
        r"(?<![\d:])(?P<h>[01]?\d|2[0-3]):(?P<m>[0-5]\d)(?![\d:])",
        # '2h' on its own reads better as a duration, so a bare hour starts at 5.
        r"(?<![\d:])(?P<h>0?[5-9]|1\d|2[0-3])h(?P<m>[0-5]\d)?(?!\w)",
    ]
    for pattern in patterns:
        if match := source.take(pattern):
            groups = match.groupdict()
            return int(groups["h"]), int(groups.get("m") or groups.get("m2") or 0)
    return None


def _take_duration(source: _Text) -> int | None:
    if match := source.take(r"\b(?:por )?(\d{1,3}) ?(?:min|minutos)\b"):
        return int(match.group(1)) or None
    if match := source.take(r"\b(?:por )?([1-4])h(\d{2})?\b"):
        return int(match.group(1)) * 60 + int(match.group(2) or 0)
    return None
