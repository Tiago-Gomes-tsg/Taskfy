from __future__ import annotations

import calendar
from datetime import datetime, timedelta

RECURRENCE_LABELS = {
    "diaria": "Todo dia",
    "dias_uteis": "Dias úteis",
    "semanal": "Toda semana",
    "quinzenal": "A cada 2 semanas",
    "mensal": "Todo mês",
    "anual": "Todo ano",
}


def next_occurrence(due: datetime, rule: str, now: datetime) -> datetime | None:
    """First date after both `due` and `now` that follows the rule.

    Steps are counted from the original date, so a task due on the 31st goes to
    28 Feb and then back to 31 Mar.
    """
    if rule not in RECURRENCE_LABELS:
        return None
    base = due.replace(tzinfo=None)
    step = 1
    while True:
        candidate = _advance(base, rule, step).astimezone()
        weekend = rule == "dias_uteis" and candidate.weekday() >= 5
        if candidate > now and candidate > due and not weekend:
            return candidate
        step += 1


def _advance(base: datetime, rule: str, step: int) -> datetime:
    if rule in {"diaria", "dias_uteis"}:
        return base + timedelta(days=step)
    if rule == "semanal":
        return base + timedelta(weeks=step)
    if rule == "quinzenal":
        return base + timedelta(weeks=2 * step)
    return _add_months(base, step if rule == "mensal" else 12 * step)


def _add_months(base: datetime, months: int) -> datetime:
    index = base.year * 12 + base.month - 1 + months
    year, month = divmod(index, 12)
    month += 1
    day = min(base.day, calendar.monthrange(year, month)[1])
    return base.replace(year=year, month=month, day=day)
