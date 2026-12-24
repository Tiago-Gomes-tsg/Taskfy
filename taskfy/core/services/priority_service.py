from __future__ import annotations

from taskfy.core.errors import NotFoundError, unique_name
from taskfy.core.file_validation import (
    MAX_PRIORITY_DESCRIPTION_LENGTH,
    MAX_PRIORITY_NAME_LENGTH,
    clean_limited_text,
    normalize_hex_color,
)
from taskfy.core.models.entities import Priority
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.priority_repository import PriorityRepository


class PriorityService:
    def __init__(self, priorities: PriorityRepository, activity: ActivityRepository):
        self.priorities = priorities
        self.activity = activity

    def list_priorities(self) -> list[Priority]:
        return self.priorities.list_all()

    def create_priority(
        self,
        name: str,
        color: str,
        weight: int,
        description: str | None = None,
        icon_name: str | None = "priority",
    ) -> Priority:
        name = clean_limited_text(
            name,
            MAX_PRIORITY_NAME_LENGTH,
            "um nome para a prioridade",
            required=True,
        )
        description = clean_limited_text(
            description or "",
            MAX_PRIORITY_DESCRIPTION_LENGTH,
            "Descrição da prioridade",
        )
        with unique_name("uma prioridade"):
            priority = self.priorities.create(
                name,
                normalize_hex_color(color, "#FF79A8"),
                int(weight),
                description,
                icon_name,
            )
        self.activity.record("created", "priority", priority.id, priority.name)
        return priority

    def update_priority(
        self,
        priority_id: int,
        name: str,
        color: str,
        weight: int,
        description: str | None,
        icon_name: str | None = "priority",
    ) -> Priority:
        with unique_name("uma prioridade"):
            priority = self.priorities.update(
                priority_id,
                clean_limited_text(
                    name,
                    MAX_PRIORITY_NAME_LENGTH,
                    "um nome para a prioridade",
                    required=True,
                ),
                normalize_hex_color(color, "#FF79A8"),
                int(weight),
                clean_limited_text(
                    description or "",
                    MAX_PRIORITY_DESCRIPTION_LENGTH,
                    "Descrição da prioridade",
                ),
                icon_name,
            )
        if not priority:
            raise NotFoundError("Prioridade não encontrada.")
        self.activity.record("updated", "priority", priority.id, priority.name)
        return priority

    def delete_priority(self, priority_id: int) -> None:
        self.priorities.delete(priority_id)
        self.activity.record("deleted", "priority", priority_id)

    def reorder(self, ordered_ids: list[int]) -> None:
        self.priorities.reorder(ordered_ids)
        self.activity.record("reordered", "priority")
