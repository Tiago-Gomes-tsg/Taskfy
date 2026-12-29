from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

WEEKDAYS = ["segunda", "terça", "quarta", "quinta", "sexta", "sábado", "domingo"]
MONTHS_SHORT = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
MONTHS = [
    "janeiro",
    "fevereiro",
    "março",
    "abril",
    "maio",
    "junho",
    "julho",
    "agosto",
    "setembro",
    "outubro",
    "novembro",
    "dezembro",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat(timespec="seconds")


def local_now() -> datetime:
    return datetime.now().astimezone()


def local_today() -> date:
    return local_now().date()


def parse_iso(value: str | None) -> datetime | None:
    """Parse an ISO timestamp. Values without an offset are taken as local time."""
    if not value:
        return None
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.astimezone()


def to_local(value: str | None) -> datetime | None:
    try:
        parsed = parse_iso(value)
        return parsed.astimezone() if parsed else None
    except (ValueError, OverflowError, OSError):  # Also the first and the last days of the calendar.
        return None


def local_day(value: str | None) -> date | None:
    parsed = to_local(value)
    return parsed.date() if parsed else None


def is_whole_day(moment: datetime) -> bool:
    """Tasks due on a date without a time are stored at 23:59."""
    return moment.hour == 23 and moment.minute == 59


def format_day(day: date, today: date | None = None) -> str:
    today = today or local_today()
    delta = (day - today).days
    if delta == 0:
        return "hoje"
    if delta == 1:
        return "amanhã"
    if delta == -1:
        return "ontem"
    if 1 < delta < 7:
        return WEEKDAYS[day.weekday()]
    text = f"{day.day} {MONTHS_SHORT[day.month - 1]}"
    return text if day.year == today.year else f"{text} {day.year}"


def format_moment(value: str | None, *, fallback: str = "", now: datetime | None = None) -> str:
    """Human-readable local date, such as 'hoje, 18:30' or '3 fev'."""
    moment = to_local(value)
    if not moment:
        return fallback
    text = format_day(moment.date(), now.date() if now else None)
    return text if is_whole_day(moment) else f"{text}, {moment:%H:%M}"


def when_of(task) -> str | None:
    """When a task is to be done. One for the whole day that has a time to begin is at that time.

    The lists show this moment and are in its order: WHEN in task_repository.py is the same rule."""
    due = to_local(task.due_datetime or task.end_datetime)
    begin = to_local(task.start_datetime)
    if due and begin and is_whole_day(due) and begin.date() == due.date():
        return task.start_datetime
    return task.due_datetime or task.end_datetime


def format_due(task) -> str:
    return format_moment(when_of(task))


def format_absolute(value: str | None) -> str:
    moment = to_local(value)
    if not moment:
        return ""
    return f"{moment:%d/%m/%Y}" if is_whole_day(moment) else f"{moment:%d/%m/%Y %H:%M}"


def format_duration(seconds: int) -> str:
    minutes = max(0, int(seconds)) // 60
    hours, minutes = divmod(minutes, 60)
    if hours and minutes:
        return f"{hours}h {minutes}min"
    return f"{hours}h" if hours else f"{minutes}min"


def end_of_day(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 23, 59).astimezone()


def last_days(count: int) -> list[date]:
    today = local_today()
    return [today - timedelta(days=offset) for offset in range(count - 1, -1, -1)]


def format_countdown(elapsed_seconds: int, estimated_minutes: int | None) -> str:
    target = max(0, int(estimated_minutes or 0) * 60)
    remaining = target - max(0, int(elapsed_seconds))
    sign = "-" if remaining < 0 else ""
    remaining_abs = abs(remaining)
    hours, remainder = divmod(remaining_abs, 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}"
    return f"{sign}{minutes:02d}:{seconds:02d}"
