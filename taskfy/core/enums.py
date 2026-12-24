from __future__ import annotations

from enum import StrEnum


class TaskStatus(StrEnum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    PAUSED = "paused"
    DONE = "done"
    ARCHIVED = "archived"

    @property
    def label(self) -> str:
        return {
            self.TODO: "A fazer",
            self.IN_PROGRESS: "Em andamento",
            self.PAUSED: "Pausada",
            self.DONE: "Concluída",
            self.ARCHIVED: "Arquivada",
        }[self]


class DueType(StrEnum):
    NONE = "none"
    SINGLE = "single"
    RANGE = "range"
    DATETIME = "datetime"


class SyncStatus(StrEnum):
    LOCAL_ONLY = "local_only"
    PENDING = "pending"
    SYNCED = "synced"
    ERROR = "error"


class FocusState(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    COMPLETED = "completed"
