from __future__ import annotations

import base64
import webbrowser
from datetime import timedelta

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.models.entities import Task
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import is_whole_day, to_local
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
            raise IntegrationUnavailableError("Conecte o Google antes de sincronizar calendário.")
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
        event = self.event_body(task)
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

    @staticmethod
    def event_body(task: Task) -> dict:
        due = to_local(task.end_datetime or task.due_datetime or task.start_datetime)
        event = {
            "summary": task.title,
            "description": task.description,
            "reminders": {"useDefault": True},
        }
        if is_whole_day(due) and not task.start_datetime:
            day = due.date()
            return event | {
                "start": {"date": day.isoformat()},
                "end": {"date": (day + timedelta(days=1)).isoformat()},
            }
        start = to_local(task.start_datetime)
        if not start or start >= due:
            # The event ends at the deadline and lasts as long as the estimate.
            start = due - timedelta(minutes=task.estimated_minutes or 30)
        return event | {
            "start": {"dateTime": start.isoformat(timespec="seconds")},
            "end": {"dateTime": due.isoformat(timespec="seconds")},
        }

    def open_event(self, task_id: int) -> bool:
        self.auth.ensure_online_allowed()
        task = self.tasks.get(task_id)
        if not task or not task.google_calendar_event_id:
            return False
        # Google's event links carry "<event id> <calendar id>" in unpadded base64.
        reference = f"{task.google_calendar_event_id} {self.auth.connected_email() or 'primary'}"
        eid = base64.urlsafe_b64encode(reference.encode()).decode().rstrip("=")
        webbrowser.open(f"https://calendar.google.com/calendar/event?eid={eid}")
        return True
