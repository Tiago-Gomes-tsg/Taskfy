from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    return datetime.now(UTC)


def utc_now_iso() -> str:
    return utc_now().isoformat(timespec="seconds")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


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
