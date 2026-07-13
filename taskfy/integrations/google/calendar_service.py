from __future__ import annotations

import webbrowser

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.integrations.google.auth_service import GoogleAuthService


class GoogleCalendarService:
    def __init__(self, auth: GoogleAuthService, tasks: TaskRepository):
        self.auth = auth
        self.tasks = tasks

    def available(self) -> bool:
        return self.auth.is_connected() and self.auth.online_allowed()

    def sync_task(self, task_id: int, calendar_id: str = "primary") -> dict:
        self.auth.ensure_online_allowed()
        if not self.auth.is_connected():
            raise IntegrationUnavailableError("Conecte o Google antes de sincronizar calendario.")
        task = self.tasks.get(task_id)
        if not task:
            raise ValidationError("Tarefa não encontrada.")
        if not (task.due_datetime or task.start_datetime or task.end_datetime):
            raise ValidationError("Tarefa sem prazo não cria evento automaticamente.")
        try:
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise IntegrationUnavailableError("Instale google-api-python-client.") from exc

        service = build("calendar", "v3", credentials=self.auth.credentials())
        start = task.start_datetime or task.due_datetime or task.end_datetime
        end = task.end_datetime or task.due_datetime or start
        event = {
            "summary": task.title,
            "description": task.description,
            "start": {"dateTime": start},
            "end": {"dateTime": end},
            "reminders": {"useDefault": True},
        }
        if task.google_calendar_event_id:
            result = (
                service.events()
                .update(calendarId=calendar_id, eventId=task.google_calendar_event_id, body=event)
                .execute()
            )
            self.tasks.update(task_id, {"sync_enabled": True, "sync_status": "synced"})
        else:
            result = service.events().insert(calendarId=calendar_id, body=event).execute()
            self.tasks.update(
                task_id,
                {
                    "google_calendar_event_id": result.get("id"),
                    "sync_enabled": True,
                    "sync_status": "synced",
                },
            )
        return result

    def open_event(self, task_id: int) -> bool:
        self.auth.ensure_online_allowed()
        task = self.tasks.get(task_id)
        if not task or not task.google_calendar_event_id:
            return False
        webbrowser.open(f"https://calendar.google.com/calendar/event?eid={task.google_calendar_event_id}")
        return True
