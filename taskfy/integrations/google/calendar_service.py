from __future__ import annotations

import webbrowser
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from urllib.parse import quote

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.models.entities import Task
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.time_utils import is_whole_day, local_today, to_local
from taskfy.integrations.google.auth_service import CALENDAR, GoogleAuthService
from taskfy.integrations.google.text import plain

ONE = "id,summary,description,location,start,end,htmlLink,eventType,recurringEventId,attendees(self,responseStatus)"
# Guests are never written to because of Taskfy.
QUIET = {"sendUpdates": "none"}


@dataclass(frozen=True, slots=True)
class Event:
    id: str
    title: str
    start: datetime
    end: datetime  # In an event of the whole day, the midnight after its last day.
    all_day: bool
    place: str = ""
    notes: str = ""
    link: str = ""
    repeats: bool = False

    def on(self, day: date) -> bool:
        first = _midnight(day)
        return self.start < _midnight(day + timedelta(days=1)) and (self.end > first or self.start >= first)


def _midnight(day: date) -> datetime:
    return datetime.combine(day, time()).astimezone()


def read_event(data: dict) -> Event | None:
    """None for what is not an appointment: refused invitations and where the person works from."""
    if data.get("eventType") == "workingLocation" or data.get("status") == "cancelled":
        return None
    if any(guest.get("self") and guest.get("responseStatus") == "declined" for guest in data.get("attendees") or []):
        return None
    start, end = data.get("start") or {}, data.get("end") or {}
    try:
        all_day = bool(start.get("date"))
        if all_day:
            begins, ends = _midnight(date.fromisoformat(start["date"])), _midnight(date.fromisoformat(end["date"]))
        else:
            begins, ends = datetime.fromisoformat(start["dateTime"]).astimezone(), datetime.fromisoformat(end["dateTime"]).astimezone()
    except (KeyError, ValueError):
        return None
    return Event(
        str(data.get("id") or ""),
        plain(data.get("summary"), 150) or "(sem título)",
        begins,
        ends,
        all_day,
        plain(data.get("location")),
        plain(data.get("description"), 500),
        str(data.get("htmlLink") or ""),
        bool(data.get("recurringEventId")),
    )


def read_moment(text: str) -> tuple[datetime, bool]:
    """'2026-12-24' is a whole day and '2026-12-24T15:00' an hour, both in the time of this computer."""
    text = text.strip()
    try:
        if len(text) == 10:
            return _midnight(date.fromisoformat(text)), True
        moment = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValidationError("Use AAAA-MM-DD para o dia todo, ou AAAA-MM-DDTHH:MM com a hora.") from exc
    return moment.astimezone(), False


def period(start: str, end: str = "", lasts: timedelta | None = None) -> tuple[datetime, datetime, bool]:
    """Both ends of an event. The last day given for a whole-day event is inside it."""
    begins, all_day = read_moment(start)
    if end.strip():
        ends, whole = read_moment(end)
        if whole != all_day:
            raise ValidationError("O início e o fim precisam ser os dois com hora, ou os dois sem hora.")
        ends = _midnight(ends.date() + timedelta(days=1)) if all_day else ends
    elif all_day:
        ends = _midnight(begins.date() + (lasts if lasts and lasts >= timedelta(days=1) else timedelta(days=1)))
    else:
        ends = begins + (lasts if lasts and lasts < timedelta(days=1) else timedelta(hours=1))
    if ends <= begins:
        raise ValidationError("O fim precisa ser depois do início.")
    return begins, ends, all_day


def _limits(begins: datetime, ends: datetime, all_day: bool) -> dict:
    # The other way of telling the time is cleared, or an event changed to the whole day would keep its hour.
    if all_day:
        return {name: {"date": moment.date().isoformat(), "dateTime": None} for name, moment in (("start", begins), ("end", ends))}
    return {name: {"dateTime": moment.isoformat(timespec="seconds"), "date": None} for name, moment in (("start", begins), ("end", ends))}


class GoogleCalendarService:
    def __init__(self, auth: GoogleAuthService, tasks: TaskRepository):
        self.auth = auth
        self.tasks = tasks

    def available(self) -> bool:
        return self.auth.can("calendar") and self.auth.online_allowed()

    # Events of the person

    def events(self, first: date | None = None, days: int = 1) -> list[Event]:
        """What is in the main calendar from `first`, in order."""
        first = first or local_today()
        query = {
            "timeMin": _midnight(first).isoformat(),
            "timeMax": _midnight(first + timedelta(days=days)).isoformat(),
            "singleEvents": "true",
            "orderBy": "startTime",
            "maxResults": 250,
            "fields": f"nextPageToken,items({ONE},status)",
        }
        found: list[Event] = []
        for _page in range(4):
            data = self.auth.call("calendar", "GET", CALENDAR, query)
            found += [event for item in data.get("items") or [] if (event := read_event(item))]
            if not data.get("nextPageToken"):
                break
            query["pageToken"] = data["nextPageToken"]
        return sorted(found, key=lambda event: (event.start, not event.all_day))

    def get(self, event_id: str) -> Event:
        event = read_event(self.auth.call("calendar", "GET", _address(event_id), {"fields": f"{ONE},status"}))
        if not event:
            raise ValidationError("Este evento não pode ser mudado pelo Taskfy.")
        return event

    def create(self, title: str, start: str, end: str = "", place: str = "", notes: str = "") -> Event:
        title = " ".join(title.split())
        if not title:
            raise ValidationError("O evento precisa de um título.")
        body = {"summary": title[:200], "location": place.strip()[:500], "description": notes.strip()[:4000]}
        limits = {name: {key: value for key, value in when.items() if value} for name, when in _limits(*period(start, end)).items()}
        return self._saved("POST", CALENDAR, body | limits | {"reminders": {"useDefault": True}})

    def change(
        self, event_id: str, title: str = "", start: str = "", end: str = "", place: str | None = None, notes: str | None = None
    ) -> Event:
        """Only what is given changes. With a new start and no end, the event lasts as long as before."""
        before = self.get(event_id)
        body: dict = {}
        if title.strip():
            body["summary"] = " ".join(title.split())[:200]
        if place is not None:
            body["location"] = place.strip()[:500]
        if notes is not None:
            body["description"] = notes.strip()[:4000]
        if start.strip():
            body |= _limits(*period(start, end, before.end - before.start))
        elif end.strip():
            begins = before.start.date().isoformat() if before.all_day else before.start.isoformat()
            body |= _limits(*period(begins, end))
        if not body:
            raise ValidationError("Diga o que mudar no evento.")
        return self._saved("PATCH", _address(event_id), body)

    def _saved(self, method: str, address: str, body: dict) -> Event:
        event = read_event(self.auth.call("calendar", method, address, QUIET | {"fields": ONE}, body))
        self.auth.changed()
        if not event:
            raise ValidationError("O Google guardou o evento, mas respondeu de um jeito que o Taskfy não entende.")
        return event

    # Tasks sent to the calendar

    def sync_task(self, task_id: int) -> dict:
        self.auth.ensure_online_allowed()
        if not self.auth.can("calendar"):
            raise IntegrationUnavailableError("Conecte o Google antes de sincronizar calendário.")
        task = self.tasks.get(task_id)
        if not task:
            raise ValidationError("Tarefa não encontrada.")
        if not (task.due_datetime or task.start_datetime or task.end_datetime):
            raise ValidationError("Tarefa sem prazo não cria evento automaticamente.")
        body = self.event_body(task)
        if task.google_calendar_event_id:
            result = self.auth.call("calendar", "PUT", _address(task.google_calendar_event_id), None, body)
            self.tasks.update(task_id, {"sync_enabled": True, "sync_status": "synced"})
        else:
            result = self.auth.call("calendar", "POST", CALENDAR, None, body)
            self.tasks.update(
                task_id,
                {"google_calendar_event_id": result.get("id"), "sync_enabled": True, "sync_status": "synced"},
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
        task = self.tasks.get(task_id)
        if not task or not task.google_calendar_event_id:
            return False
        link = str(self.auth.call("calendar", "GET", _address(task.google_calendar_event_id), {"fields": "htmlLink"}).get("htmlLink"))
        if not link.startswith("https://"):
            return False
        webbrowser.open(link)
        return True


def _address(event_id: str) -> str:
    if not event_id.strip():
        raise ValidationError("Diga qual é o evento.")
    return f"{CALENDAR}/{quote(event_id.strip(), safe='')}"
