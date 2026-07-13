from __future__ import annotations

from dataclasses import dataclass
from sqlite3 import Row


def _as_bool(value: object) -> bool:
    return bool(int(value or 0))


@dataclass(slots=True)
class Category:
    id: int
    name: str
    color: str
    icon_name: str | None
    position: int
    created_at: str
    updated_at: str
    task_count: int = 0

    @classmethod
    def from_row(cls, row: Row) -> Category:
        data = dict(row)
        return cls(**data)


@dataclass(slots=True)
class Priority:
    id: int
    name: str
    color: str
    weight: int
    description: str | None
    icon_name: str | None
    position: int
    created_at: str
    updated_at: str
    task_count: int = 0

    @classmethod
    def from_row(cls, row: Row) -> Priority:
        data = dict(row)
        return cls(**data)


@dataclass(slots=True)
class Task:
    id: int
    title: str
    description: str
    status: str
    category_id: int | None
    priority_id: int | None
    icon_name: str | None
    image_path: str | None
    due_type: str
    start_datetime: str | None
    end_datetime: str | None
    due_datetime: str | None
    estimated_minutes: int | None
    actual_minutes: int
    timer_enabled: bool
    recurrence_rule: str | None
    notes: str
    created_at: str
    updated_at: str
    completed_at: str | None
    archived_at: str | None
    deleted_at: str | None
    google_calendar_event_id: str | None
    sync_enabled: bool
    sync_status: str
    category_name: str | None = None
    category_color: str | None = None
    priority_name: str | None = None
    priority_color: str | None = None
    priority_weight: int | None = None
    subtask_count: int = 0
    completed_subtask_count: int = 0
    linked_book_id: int | None = None
    linked_book_title: str | None = None
    linked_book_kind: str | None = None

    @classmethod
    def from_row(cls, row: Row) -> Task:
        data = dict(row)
        data["timer_enabled"] = _as_bool(data.get("timer_enabled"))
        data["sync_enabled"] = _as_bool(data.get("sync_enabled"))
        return cls(**data)


@dataclass(slots=True)
class Subtask:
    id: int
    task_id: int
    title: str
    completed: bool
    position: int

    @classmethod
    def from_row(cls, row: Row) -> Subtask:
        data = dict(row)
        data["completed"] = _as_bool(data.get("completed"))
        return cls(**data)


@dataclass(slots=True)
class TaskTemplate:
    id: int
    name: str
    title: str
    description: str
    estimated_minutes: int | None
    category_id: int | None
    priority_id: int | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> TaskTemplate:
        return cls(**dict(row))


@dataclass(slots=True)
class FocusSession:
    id: int
    task_id: int | None
    started_at: str
    ended_at: str | None
    estimated_minutes: int | None
    elapsed_seconds: int
    pause_seconds: int
    last_paused_at: str | None
    state: str
    notes: str

    @classmethod
    def from_row(cls, row: Row) -> FocusSession:
        return cls(**dict(row))


@dataclass(slots=True)
class BackupRecord:
    id: int
    file_path: str
    location: str
    size_bytes: int
    checksum: str
    status: str
    created_at: str
    notes: str

    @classmethod
    def from_row(cls, row: Row) -> BackupRecord:
        return cls(**dict(row))


@dataclass(slots=True)
class Notification:
    id: int
    kind: str
    title: str
    body: str
    task_id: int | None
    read_at: str | None
    created_at: str

    @classmethod
    def from_row(cls, row: Row) -> Notification:
        return cls(**dict(row))


@dataclass(slots=True)
class LocalProfile:
    id: int
    name: str
    email: str | None
    photo_path: str | None
    theme_preference: str
    privacy_mode: bool
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> LocalProfile:
        data = dict(row)
        data["privacy_mode"] = _as_bool(data.get("privacy_mode"))
        return cls(**data)


@dataclass(slots=True)
class Book:
    id: int
    title: str
    author: str
    kind: str
    file_path: str
    internal_copy: bool
    favorite: bool
    archived_at: str | None
    progress_percent: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> Book:
        data = dict(row)
        data["internal_copy"] = _as_bool(data.get("internal_copy"))
        data["favorite"] = _as_bool(data.get("favorite"))
        return cls(**data)


@dataclass(slots=True)
class FlashcardDeck:
    id: int
    name: str
    description: str
    created_at: str
    updated_at: str
    card_count: int = 0
    due_count: int = 0

    @classmethod
    def from_row(cls, row: Row) -> FlashcardDeck:
        return cls(**dict(row))


@dataclass(slots=True)
class Flashcard:
    id: int
    deck_id: int
    front: str
    back: str
    interval_days: int
    due_at: str | None
    archived_at: str | None
    created_at: str
    updated_at: str
    deck_name: str | None = None

    @classmethod
    def from_row(cls, row: Row) -> Flashcard:
        return cls(**dict(row))
