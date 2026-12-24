from __future__ import annotations

import json
from dataclasses import dataclass, field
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
class ReadingRepository:
    id: int
    name: str
    url: str
    username: str
    created_at: str

    @classmethod
    def from_row(cls, row: Row) -> ReadingRepository:
        return cls(**dict(row))


@dataclass(slots=True)
class BookSource:
    book_id: int
    repository_id: int | None
    entry_id: str
    page_index: int
    page_count: int

    @classmethod
    def from_row(cls, row: Row) -> BookSource:
        return cls(**dict(row))


@dataclass(slots=True)
class AnimeSeries:
    id: int
    title: str
    kind: str  # folder, youtube, service or jellyfin
    url: str
    cover_url: str
    created_at: str
    episode_count: int = 0
    watched_count: int = 0

    @classmethod
    def from_row(cls, row: Row) -> AnimeSeries:
        return cls(**dict(row))


@dataclass(slots=True)
class AnimeEpisode:
    id: int
    series_id: int
    number: int
    title: str
    address: str
    watched_at: str | None
    position_ms: int

    @classmethod
    def from_row(cls, row: Row) -> AnimeEpisode:
        return cls(**dict(row))


@dataclass(slots=True)
class FlashcardDeck:
    id: int
    name: str
    description: str
    created_at: str
    updated_at: str
    card_count: int = 0
    due_count: int = 0
    learned_count: int = 0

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


@dataclass(slots=True)
class Notebook:
    id: int
    name: str
    created_at: str
    updated_at: str
    source_count: int = 0

    @classmethod
    def from_row(cls, row: Row) -> Notebook:
        return cls(**dict(row))


@dataclass(slots=True)
class NotebookSource:
    id: int
    notebook_id: int
    title: str
    kind: str
    created_at: str

    @classmethod
    def from_row(cls, row: Row) -> NotebookSource:
        return cls(**dict(row))


@dataclass(slots=True)
class Citation:
    """A passage of a source. Entries keep a copy, so an answer survives the removal of its source."""

    id: int
    text: str
    place: str
    title: str
    source_id: int

    @classmethod
    def from_row(cls, row: Row) -> Citation:
        return cls(**dict(row))


@dataclass(slots=True)
class NotebookEntry:
    id: int
    notebook_id: int
    kind: str  # answer, search, summary or note
    title: str
    body: str
    created_at: str
    citations: list[Citation] = field(default_factory=list)

    @classmethod
    def from_row(cls, row: Row) -> NotebookEntry:
        data = dict(row)
        data["citations"] = [Citation(**item) for item in json.loads(data["citations"])]
        return cls(**data)


@dataclass(frozen=True)
class AgentProject:
    id: int
    name: str
    folder: str
    instructions: str
    created_at: str
    agent: str = ""  # Of the new conversations of this project. Empty for the agent of Taskfy.

    @classmethod
    def from_row(cls, row: Row) -> AgentProject:
        return cls(**dict(row))


@dataclass(frozen=True)
class AgentThread:
    id: int
    project_id: int | None
    engine: str
    title: str
    session_id: str
    model: str
    mode: str
    usage_total: str
    created_at: str
    updated_at: str
    agent: str = ""

    @classmethod
    def from_row(cls, row: Row) -> AgentThread:
        return cls(**dict(row))


@dataclass(frozen=True)
class AgentMessage:
    id: int
    thread_id: int
    role: str  # user, agent, tool or error
    text: str
    detail: str
    created_at: str

    @classmethod
    def from_row(cls, row: Row) -> AgentMessage:
        return cls(**dict(row))


@dataclass(slots=True)
class GymExercise:
    id: int
    name: str
    muscle: str
    kind: str  # weight, reps or time
    rest_seconds: int
    archived_at: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymExercise:
        return cls(**dict(row))


@dataclass(slots=True)
class GymWorkout:
    id: int
    name: str
    weekdays: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymWorkout:
        return cls(**dict(row))

    @property
    def days(self) -> list[int]:
        return sorted({int(day) for day in self.weekdays.split(",") if day in set("0123456")})


@dataclass(slots=True)
class GymItem:
    """An exercise inside a workout, and how much of it is planned."""

    id: int
    workout_id: int
    exercise_id: int
    position: int
    sets: int
    reps: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymItem:
        return cls(**dict(row))


@dataclass(slots=True)
class GymSet:
    id: int
    exercise_id: int
    workout_id: int | None
    weight: float
    reps: int
    done_at: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymSet:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneyEntry:
    id: int
    mark: str
    title: str
    cents: int  # Negative when it is an expense.
    day: str
    category: str
    bank: str
    bill: str
    hidden_at: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneyEntry:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneyBill:
    id: int
    mark: str
    title: str
    cents: int  # 0 when the amount changes every time.
    due: str
    repeats: str
    month_day: int
    times: int
    category: str
    closed_at: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneyBill:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneyGoal:
    id: int
    name: str
    kind: str  # save or limit
    cents: int
    category: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneyGoal:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneySaving:
    id: int
    goal_id: int
    cents: int
    day: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneySaving:
        return cls(**dict(row))
