from __future__ import annotations

from datetime import timedelta

from taskfy.core.models.entities import Notification
from taskfy.core.repositories.notification_repository import NotificationRepository
from taskfy.core.repositories.settings_repository import SettingsRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import format_absolute, parse_iso, utc_now, utc_now_iso


class NotificationService:
    def __init__(
        self,
        notifications: NotificationRepository,
        tasks: TaskRepository,
        settings: SettingsRepository,
    ):
        self.notifications = notifications
        self.tasks = tasks
        self.settings = settings

    def create(self, kind: str, title: str, body: str, task_id: int | None = None) -> Notification:
        return self.notifications.create(kind, title, body, task_id)

    def unread(self) -> list[Notification]:
        return self.notifications.list_unread()

    def scan_deadlines(self) -> list[Notification]:
        now = utc_now()
        lead_minutes = int(self.settings.get("notifications.lead_minutes", "15") or 15)
        due_before = now + timedelta(minutes=lead_minutes)
        created: list[Notification] = []
        for task in self.tasks.list_tasks(include_deleted=False):
            if task.status in {"done", "archived"}:
                continue
            value = task.due_datetime or task.end_datetime
            due = parse_iso(value)
            if not due or due > due_before:
                continue
            kind, title = ("overdue", "Tarefa atrasada") if due < now else ("deadline", "Prazo próximo")
            # The date is part of the text, so a rescheduled task notifies again.
            body = f"{task.title} ({format_absolute(value)})"
            if notification := self._create_once(kind, title, body, task.id):
                created.append(notification)
        return created

    def _create_once(
        self, kind: str, title: str, body: str, task_id: int | None = None
    ) -> Notification | None:
        if task_id is not None and self.notifications.has_unread_for_task(kind, task_id, body):
            return None
        return self.create(kind, title, body, task_id)

    def backup_completed(self, path: str) -> Notification:
        return self.create("backup", "Backup concluído", path)

    def google_sync_completed(self) -> Notification:
        return self.create("google", "Sincronização Google concluída", utc_now_iso())
