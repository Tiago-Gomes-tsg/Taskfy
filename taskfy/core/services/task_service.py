from __future__ import annotations

from pathlib import Path

from taskfy.core.enums import TaskStatus
from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.file_validation import (
    ALLOWED_TASK_IMAGE_EXTENSIONS,
    MAX_TASK_DESCRIPTION_LENGTH,
    MAX_TASK_ICON_LENGTH,
    MAX_TASK_NOTES_LENGTH,
    MAX_TASK_TITLE_LENGTH,
    clean_limited_text,
    validate_existing_file,
)
from taskfy.core.models.entities import Task
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.category_repository import CategoryRepository
from taskfy.core.repositories.priority_repository import PriorityRepository
from taskfy.core.repositories.subtask_repository import SubtaskRepository
from taskfy.core.repositories.task_book_link_repository import TaskBookLinkRepository
from taskfy.core.repositories.task_repository import TaskRepository


class TaskService:
    def __init__(
        self,
        tasks: TaskRepository,
        categories: CategoryRepository,
        priorities: PriorityRepository,
        subtasks: SubtaskRepository,
        book_links: TaskBookLinkRepository,
        activity: ActivityRepository,
    ):
        self.tasks = tasks
        self.categories = categories
        self.priorities = priorities
        self.subtasks = subtasks
        self.book_links = book_links
        self.activity = activity

    def list_tasks(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        category_id: int | None = None,
        priority_id: int | None = None,
        include_deleted: bool = False,
        only_deleted: bool = False,
        sort_by: str = "priority",
        limit: int | None = None,
    ) -> list[Task]:
        return self.tasks.list_tasks(
            search=search,
            status=status,
            category_id=category_id,
            priority_id=priority_id,
            include_deleted=include_deleted,
            only_deleted=only_deleted,
            sort_by=sort_by,
            limit=limit,
        )

    def get(self, task_id: int) -> Task:
        task = self.tasks.get(task_id)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        return task

    def create_task(self, data: dict) -> Task:
        subtask_titles = self._clean_subtasks(data.get("subtasks"))
        book_id = self._clean_book_id(data.get("book_id"))
        clean = self._validate(data)
        task = self.tasks.create(clean)
        self.subtasks.replace_for_task(task.id, subtask_titles)
        self.book_links.replace(task.id, book_id)
        self.activity.record("created", "task", task.id, task.title)
        return self.get(task.id)

    def update_task(self, task_id: int, data: dict) -> Task:
        if not self.tasks.get(task_id):
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        subtask_titles = self._clean_subtasks(data.get("subtasks")) if "subtasks" in data else None
        book_id = self._clean_book_id(data.get("book_id")) if "book_id" in data else None
        clean = self._validate(data, partial=True)
        task = self.tasks.update(task_id, clean)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        if subtask_titles is not None:
            self.subtasks.replace_for_task(task.id, subtask_titles)
        if "book_id" in data:
            self.book_links.replace(task.id, book_id)
        self.activity.record("updated", "task", task.id, task.title)
        return self.get(task.id)

    def duplicate_task(self, task_id: int) -> Task:
        task = self.get(task_id)
        duplicate = self.tasks.create(
            {
                "title": f"{task.title} (cópia)",
                "description": task.description,
                "status": TaskStatus.TODO.value,
                "category_id": task.category_id,
                "priority_id": task.priority_id,
                "icon_name": task.icon_name,
                "image_path": task.image_path,
                "due_type": task.due_type,
                "start_datetime": task.start_datetime,
                "end_datetime": task.end_datetime,
                "due_datetime": task.due_datetime,
                "estimated_minutes": task.estimated_minutes,
                "timer_enabled": task.timer_enabled,
                "recurrence_rule": task.recurrence_rule,
                "notes": task.notes,
            }
        )
        self.subtasks.replace_for_task(
            duplicate.id,
            [subtask.title for subtask in self.subtasks.list_for_task(task_id)],
        )
        self.book_links.replace(duplicate.id, self.book_links.get_book_id(task_id))
        self.activity.record("duplicated", "task", duplicate.id, duplicate.title)
        return self.get(duplicate.id)

    def set_status(self, task_id: int, status: str) -> Task:
        self._ensure_status(status)
        task = self.tasks.update_status(task_id, status)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        self.activity.record("status_changed", "task", task.id, status)
        return task

    def complete_task(self, task_id: int) -> Task:
        task = self.set_status(task_id, TaskStatus.DONE.value)
        self.activity.record("completed", "task", task.id, task.title)
        return task

    def reopen_task(self, task_id: int) -> Task:
        task = self.set_status(task_id, TaskStatus.TODO.value)
        self.activity.record("reopened", "task", task.id, task.title)
        return task

    def archive_task(self, task_id: int) -> Task:
        task = self.set_status(task_id, TaskStatus.ARCHIVED.value)
        self.activity.record("archived", "task", task.id, task.title)
        return task

    def delete_task(self, task_id: int) -> Task:
        task = self.tasks.soft_delete(task_id)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        self.activity.record("deleted", "task", task.id, task.title)
        return task

    def restore_task(self, task_id: int) -> Task:
        task = self.tasks.restore(task_id)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        self.activity.record("restored", "task", task.id, task.title)
        return task

    def permanently_delete_task(self, task_id: int) -> None:
        self.tasks.permanent_delete(task_id)
        self.activity.record("purged", "task", task_id)

    def list_subtasks(self, task_id: int):
        return self.subtasks.list_for_task(task_id)

    def set_subtask_completed(self, subtask_id: int, completed: bool) -> None:
        self.subtasks.set_completed(subtask_id, completed)
        self.activity.record("subtask_completed" if completed else "subtask_reopened", "subtask", subtask_id)

    def _validate(self, data: dict, *, partial: bool = False) -> dict:
        clean = dict(data)
        title = clean.get("title")
        if not partial or title is not None:
            clean["title"] = clean_limited_text(
                title,
                MAX_TASK_TITLE_LENGTH,
                "um título para a tarefa",
                required=True,
            )
        if "description" in clean:
            clean["description"] = clean_limited_text(
                clean.get("description"),
                MAX_TASK_DESCRIPTION_LENGTH,
                "Descrição",
            )
        if "notes" in clean:
            clean["notes"] = clean_limited_text(clean.get("notes"), MAX_TASK_NOTES_LENGTH, "Notas")
        if "icon_name" in clean:
            clean["icon_name"] = clean_limited_text(
                clean.get("icon_name") or "tasks",
                MAX_TASK_ICON_LENGTH,
                "Ícone",
            )
        if image_path := clean.get("image_path"):
            clean["image_path"] = str(
                validate_existing_file(
                    Path(str(image_path)),
                    ALLOWED_TASK_IMAGE_EXTENSIONS,
                    "Imagem da tarefa",
                )
            )
        if status := clean.get("status"):
            self._ensure_status(status)
        clean.pop("subtasks", None)
        clean.pop("book_id", None)
        if clean.get("estimated_minutes") in ("", 0):
            clean["estimated_minutes"] = None
        if clean.get("estimated_minutes") is not None:
            clean["estimated_minutes"] = int(clean["estimated_minutes"])
            if clean["estimated_minutes"] < 0:
                raise ValidationError("Tempo estimado não pode ser negativo.")
        return clean

    def _ensure_status(self, status: str) -> None:
        if status not in {item.value for item in TaskStatus}:
            raise ValidationError(f"Status inválido: {status}")

    def _clean_subtasks(self, value: object) -> list[str]:
        if not value:
            return []
        raw_items = value.splitlines() if isinstance(value, str) else [str(item) for item in value]
        titles = []
        for item in raw_items:
            title = item.strip()
            if title:
                titles.append(title[:MAX_TASK_TITLE_LENGTH])
        return titles[:50]

    def _clean_book_id(self, value: object) -> int | None:
        if value in (None, "", 0):
            return None
        return int(value)
