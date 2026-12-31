from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from sqlite3 import Row


def _as_bool(value: object) -> bool:
    try:
        return bool(int(value or 0))
    except (TypeError, ValueError):  # The database accepts any text in any column.
        return False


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
    photo: str | None = None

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
    category: str = ""  # Empty while nobody chose it: see core/shelf.py.
    collection: str = ""  # A folder inside the category, such as a series of comics.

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
    for_ai: bool = True  # False keeps it from every AI: the person alone reads it.
    material: str = ""  # Key of the study material it was read from.

    @classmethod
    def from_row(cls, row: Row) -> NotebookSource:
        return cls(**dict(row) | {"for_ai": bool(row["for_ai"])})


@dataclass(slots=True)
class Material:
    """A file of the folder of study materials: a class in video, a photo, a print or a document."""

    id: int
    key: str  # Path inside the folder, with "/", such as "Redes/Aula 1.mp4".
    kind: str
    size: int
    sha256: str
    notebook_id: int | None
    for_ai: bool
    position: int | None
    stopped_at: int  # Where the video stopped, in seconds.
    seen_at: str | None
    created_at: str
    updated_at: str

    @property
    def course(self) -> str:
        return self.key.rpartition("/")[0]

    @property
    def title(self) -> str:
        name = self.key.rpartition("/")[2]
        return name.rpartition(".")[0] or name

    @classmethod
    def from_row(cls, row: Row) -> Material:
        return cls(**dict(row) | {"for_ai": bool(row["for_ai"])})


@dataclass(slots=True)
class Homework:
    """A task of study, tied to a notebook. The task holds the day, the time and whether it is done."""

    id: int
    task_id: int
    notebook_id: int | None
    kind: str  # cards, exercises, lesson or reading
    material: str
    created_at: str
    title: str = ""
    status: str = ""
    start_datetime: str | None = None
    due_datetime: str | None = None
    completed_at: str | None = None
    notebook: str | None = None

    @classmethod
    def from_row(cls, row: Row) -> Homework:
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
    light: int = 0  # Whether Claude opens without skills, plugins and connectors.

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
    rest_max: int  # The end of the range, or 0.
    notes: str
    drawing: str  # Its key, "" to follow the name or "-" for none.
    counts: str  # How the weight is told: total, side, body, assist, or "" when the person did not say.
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
    about: str
    cardio: int  # Minutes. In each of the three, `_max` is the end of the range, or 0.
    cardio_max: int
    minutes: int
    minutes_max: int
    calories: int
    calories_max: int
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
    reps_max: int  # The end of the range, or 0.
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymItem:
        return cls(**dict(row))


@dataclass(slots=True)
class GymOption:
    """An exercise that can take the place of the one of an item."""

    id: int
    item_id: int
    exercise_id: int
    position: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymOption:
        return cls(**dict(row))


@dataclass(slots=True)
class GymSet:
    id: int
    exercise_id: int
    workout_id: int | None
    weight: float
    reps: int
    done_at: str
    counts: str  # As in the table.
    drops: str  # What was done after lowering the weight, without resting: "15x4 10x3".
    created_at: str
    updated_at: str
    counted: str = ""  # How this weight was told: its own way, or the one of the exercise.

    @property
    def parts(self) -> list[tuple[float, int]]:
        """The weight and the repetitions of each part. Only the first one was done with the greatest weight."""
        found = re.findall(r"(?:^| )(\d+(?:\.\d+)?)x(\d+)(?= |$)", self.drops)
        return [(self.weight, self.reps), *((float(weight), int(reps)) for weight, reps in found)]

    @classmethod
    def from_row(cls, row: Row) -> GymSet:
        return cls(**dict(row))


@dataclass(slots=True)
class GymDay:
    id: int
    day: str
    workout_id: int | None
    rest: int
    makes_up: str | None
    dismissed: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymDay:
        return cls(**dict(row))


@dataclass(slots=True)
class GymEnd:
    id: int
    day: str
    workout_id: int | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> GymEnd:
        return cls(**dict(row))


@dataclass(slots=True)
class GymLoad:
    id: int
    exercise_id: int
    day: str
    weight: float
    counts: str
    created_at: str
    updated_at: str
    counted: str = ""

    @classmethod
    def from_row(cls, row: Row) -> GymLoad:
        return cls(**dict(row))


@dataclass(slots=True)
class BodyNote:
    id: int
    day: str
    note: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> BodyNote:
        return cls(**dict(row))


@dataclass(slots=True)
class BodyMeasure:
    id: int
    mark: str
    measure: str
    day: str
    value: float
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> BodyMeasure:
        return cls(**dict(row))


@dataclass(slots=True)
class AchievementGoal:
    id: int
    area: str
    title: str
    detail: str
    measure: str
    subject: str
    target: float
    start: float
    held: float | None
    earned_at: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> AchievementGoal:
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
    due: str = ""  # When it should be all there.

    @classmethod
    def from_row(cls, row: Row) -> MoneyGoal:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneySaving:
    id: int
    goal_id: int
    cents: int
    day: str
    note: str
    place_id: int | None  # The place it also adds to.
    counted: int  # 1 when some place already includes it.
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneySaving:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneyPlace:
    id: int
    mark: str
    name: str
    kind: str
    bank: str
    detail: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneyPlace:
        return cls(**dict(row))


@dataclass(slots=True)
class MoneyMove:
    id: int
    place_id: int
    kind: str  # move or value
    cents: int
    day: str
    note: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> MoneyMove:
        return cls(**dict(row))


@dataclass(slots=True)
class StudyRoutine:
    """How the person likes to study. The limits and the usual values are in resources/cronograma.json."""

    id: int
    block_minutes: int
    break_minutes: int
    busy_max: int
    free_max: int
    leisure_minutes: int
    per_day: int
    light_minutes: int
    days_ahead: int
    best_time: str = "any"
    rest_days: str = ""
    make_tasks: int = 1
    answered: str = ""  # The questions answered with a no.
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, row: Row) -> StudyRoutine:
        return cls(**dict(row))


@dataclass(slots=True)
class RoutineItem:
    """Something that takes time every week, or only in the date of `day`."""

    id: int
    mark: str
    kind: str
    title: str
    weekdays: str
    starts: int
    ends: int
    ready: int
    going: int
    coming: int
    light: int
    travel_light: int
    spare: int  # Minutes without study after it.
    loose: int  # At some time from starts to ends.
    closes: int  # No study after it on that day.
    usual: int  # It is on only one of the weekdays, and this is the most common one. -1 when it is on all of them.
    every: int  # Once in so many weeks, counted from the week of `since`.
    since: str
    cancels: str  # The mark of what does not happen on its days. With starts equal to ends, it is a day off.
    day: str
    replaces: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> RoutineItem:
        return cls(**dict(row))


@dataclass(slots=True)
class StudySubject:
    id: int
    name: str
    mark: str
    color: str
    focus: int
    weekly_minutes: int  # 0 lets the focus decide.
    minutes: int  # Of each study. 0 is the usual one of the routine.
    weekdays: str
    notebook_id: int | None
    deck_id: int | None
    position: int
    archived_at: str | None
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> StudySubject:
        return cls(**dict(row))


@dataclass(slots=True)
class StudyBlock:
    """A study of every week."""

    id: int
    mark: str
    weekday: int
    start: int
    minutes: int
    subject_id: int | None
    kind: str  # study, cards or free
    fixed: int
    gone: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> StudyBlock:
        return cls(**dict(row))


@dataclass(slots=True)
class StudySession:
    """A block on one date, or something studied or trained out of the plan."""

    id: int | None
    mark: str
    subject_id: int | None
    task_id: int | None
    kind: str  # study, cards or gym
    title: str
    planned_day: str
    day: str
    start: int
    minutes: int
    done_at: str | None = None
    done_minutes: int = 0
    skipped_at: str | None = None
    tasked: int = 0
    moved: int = 0  # Put there by hand, so a new week leaves it alone.
    gone: int = 0
    created_at: str = ""
    updated_at: str = ""

    @classmethod
    def from_row(cls, row: Row) -> StudySession:
        return cls(**dict(row))


@dataclass(slots=True)
class StreakRule:
    id: int
    mark: str
    streak: str  # study, gym or subject:<mark>
    since: str
    weekdays: str
    follows: int  # The days come from the schedule.
    grace: int
    minutes: int
    makeup: int  # Another day of the week covers a miss of the gym.
    active: int
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> StreakRule:
        return cls(**dict(row))


@dataclass(slots=True)
class StudyPause:
    id: int
    mark: str
    first_day: str
    last_day: str
    reason: str
    created_at: str
    updated_at: str

    @classmethod
    def from_row(cls, row: Row) -> StudyPause:
        return cls(**dict(row))
