from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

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
from taskfy.core.recurrence import next_occurrence
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.category_repository import CategoryRepository
from taskfy.core.repositories.priority_repository import PriorityRepository
from taskfy.core.repositories.subtask_repository import SubtaskRepository
from taskfy.core.repositories.task_book_link_repository import TaskBookLinkRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import end_of_day, local_now, parse_iso, to_local


class TaskService:
    def __init__(
        self,
        tasks: TaskRepository,
        categories: CategoryRepository,
        priorities: PriorityRepository,
        subtasks: SubtaskRepository,
        book_links: TaskBookLinkRepository,
        activity: ActivityRepository,
        attachments_dir: Path | None = None,
    ):
        self.tasks = tasks
        self.categories = categories
        self.priorities = priorities
        self.subtasks = subtasks
        self.book_links = book_links
        self.activity = activity
        self.attachments_dir = attachments_dir
        # Completed repeating task -> the task created for its next date.
        self._follow_ups: dict[int, int] = {}
        self.workouts = None  # The link with the gym. See workout_tasks.py.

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

    def upcoming(self, limit: int = 3) -> list[Task]:
        return self.tasks.upcoming(limit)

    def get(self, task_id: int) -> Task:
        task = self.tasks.get(task_id)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        return task

    def create_task(self, data: dict) -> Task:
        subtask_titles = self._clean_subtasks(data.get("subtasks"))
        book_id = self._clean_book_id(data.get("book_id"))
        clean = self._validate(data)
        status = clean.pop("status", TaskStatus.TODO.value)
        task = self.tasks.create(clean)
        self.subtasks.replace_for_task(task.id, subtask_titles)
        self.book_links.replace(task.id, book_id)
        if status != TaskStatus.TODO.value:
            self.set_status(task.id, status)
        self.activity.record("created", "task", task.id, task.title)
        return self.get(task.id)

    def update_task(self, task_id: int, data: dict) -> Task:
        current = self.get(task_id)
        subtask_titles = self._clean_subtasks(data.get("subtasks")) if "subtasks" in data else None
        book_id = self._clean_book_id(data.get("book_id")) if "book_id" in data else None
        clean = self._validate(data, partial=True)
        # The status goes last and through set_status, which keeps the dates and the repetition right.
        status = clean.pop("status", current.status)
        task = self.tasks.update(task_id, clean)
        if not task:
            raise NotFoundError(f"Tarefa {task_id} não encontrada.")
        if subtask_titles is not None:
            self.subtasks.replace_for_task(task.id, subtask_titles)
        if "book_id" in data:
            self.book_links.replace(task.id, book_id)
        if status != current.status:
            self.set_status(task.id, status)
        self.activity.record("updated", "task", task.id, task.title)
        return self.get(task.id)

    def duplicate_task(self, task_id: int) -> Task:
        task = self.get(task_id)
        suffix = " (cópia)"
        duplicate = self._copy(task, title=task.title[: MAX_TASK_TITLE_LENGTH - len(suffix)] + suffix)
        self.activity.record("duplicated", "task", duplicate.id, duplicate.title)
        return duplicate

    def _copy(self, task: Task, **changes: object) -> Task:
        fields = (
            "title",
            "description",
            "category_id",
            "priority_id",
            "icon_name",
            "image_path",
            "due_type",
            "start_datetime",
            "end_datetime",
            "due_datetime",
            "estimated_minutes",
            "timer_enabled",
            "recurrence_rule",
            "notes",
        )
        copy = self.tasks.create({name: getattr(task, name) for name in fields} | changes)
        self.subtasks.replace_for_task(copy.id, [item.title for item in self.subtasks.list_for_task(task.id)])
        self.book_links.replace(copy.id, self.book_links.get_book_id(task.id))
        return self.get(copy.id)

    def set_status(self, task_id: int, status: str) -> Task:
        self._ensure_status(status)
        current = self.get(task_id)
        if current.status == status:
            return current
        if status == TaskStatus.DONE.value and self.workouts:
            self.workouts.finished(current)
        self.tasks.update_status(task_id, status)
        if status == TaskStatus.DONE.value and current.recurrence_rule:
            self._schedule_next(current)
        self.activity.record("status_changed", "task", task_id, status)
        return self.get(task_id)

    def _schedule_next(self, task: Task) -> Task | None:
        """Create the next task of a repetition. The rule moves to it, so reopening never duplicates."""
        now = local_now()
        due = parse_iso(task.due_datetime or task.end_datetime)
        usual = (due or end_of_day(now.date())).astimezone()
        if away := self.workouts.days_away(task) if self.workouts and due else 0:
            usual = (usual.replace(tzinfo=None) - timedelta(days=away)).astimezone()
        following = next_occurrence(usual, task.recurrence_rule, now)
        if not following:
            return None
        start = parse_iso(task.start_datetime)
        copy = self._copy(
            task,
            title=task.title,
            due_type="datetime",
            due_datetime=following.isoformat(timespec="seconds"),
            start_datetime=(following - (due - start)).isoformat(timespec="seconds")
            if start and due
            else None,
            end_datetime=None,
        )
        self.tasks.update(task.id, {"recurrence_rule": None})
        self._follow_ups[task.id] = copy.id
        self.activity.record("recurrence_created", "task", copy.id, copy.title)
        return copy

    def follow_up(self, task_id: int) -> Task | None:
        """The next occurrence created when this task was completed, in this run of the app."""
        copy_id = self._follow_ups.get(task_id)
        return self.tasks.get(copy_id) if copy_id else None

    def undo(self, before: Task) -> Task:
        """Put status, dates and repetition back to how they were in `before`."""
        if self.workouts and before.status != TaskStatus.DONE.value and self.get(before.id).status == TaskStatus.DONE.value:
            self.workouts.forget(before.id)
        if copy_id := self._follow_ups.pop(before.id, None):
            self.tasks.permanent_delete(copy_id)
        fields = ("status", "completed_at", "archived_at", "deleted_at", "recurrence_rule")
        fields += ("due_type", "due_datetime", "end_datetime")
        self.tasks.update(before.id, {name: getattr(before, name) for name in fields})
        self.activity.record("undone", "task", before.id, before.title)
        return self.get(before.id)

    def reschedule(self, task_id: int, day: date | None) -> Task:
        """Move the deadline to another day and keep its time. None removes the deadline."""
        due = to_local(self.get(task_id).due_datetime)
        changes = {"due_type": "none", "due_datetime": None, "end_datetime": None}
        if day:
            moment = datetime.combine(day, due.time()).astimezone() if due else end_of_day(day)
            changes |= {"due_type": "datetime", "due_datetime": moment.isoformat(timespec="seconds")}
        return self.update_task(task_id, changes)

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
        before = self.subtasks.get(subtask_id)
        self.subtasks.set_completed(subtask_id, completed)
        if before and completed and not before.completed and self.workouts:
            self.workouts.ticked(before)
        self.activity.record("subtask_completed" if completed else "subtask_reopened", "subtask", subtask_id)

    def gym_note(self, task_id: int) -> str:
        """What the last tick of this task wrote in the gym, or nothing."""
        return self.workouts.note(task_id) if self.workouts else ""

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
            source = validate_existing_file(
                Path(str(image_path)), ALLOWED_TASK_IMAGE_EXTENSIONS, "Imagem da tarefa"
            )
            clean["image_path"] = str(self._store_image(source))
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

    def _store_image(self, source: Path) -> Path:
        """Keep a copy with the app data, so the image is in the backups and survives the original."""
        if not self.attachments_dir or source.is_relative_to(self.attachments_dir.resolve()):
            return source
        self.attachments_dir.mkdir(parents=True, exist_ok=True)
        target = self.attachments_dir.resolve() / f"task-{uuid4().hex}{source.suffix.lower()}"
        try:
            shutil.copyfile(source, target)
        except OSError as exc:
            raise ValidationError("Não foi possível copiar a imagem da tarefa.") from exc
        return target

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
