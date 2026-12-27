from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import Homework, Material
from taskfy.core.repositories.material_repository import MaterialRepository
from taskfy.core.services.notebook_service import NotebookService
from taskfy.core.services.task_service import TaskService
from taskfy.core.time_utils import local_now, local_today, to_local

KINDS = {"exercises": "Exercícios", "cards": "Cartões", "lesson": "Videoaula", "reading": "Leitura"}
MINUTES = {"exercises": 40, "cards": 10, "lesson": 45, "reading": 30}
DAYS_AHEAD = 7
MOST_MINUTES = 600


@dataclass(frozen=True, slots=True)
class Slot:
    start: datetime
    minutes: int
    label: str


class HomeworkService:
    """Homework, as a teacher gives it: a task with day and time, tied to a notebook.

    Nothing is lost when it is late: it stays open, and its time can be changed as many times as needed.
    """

    def __init__(self, repository: MaterialRepository, tasks: TaskService, notebooks: NotebookService):
        self.repository = repository
        self.tasks = tasks
        self.notebooks = notebooks
        # The free time of a day, told by the study schedule. Each item has start, end, label and light.
        self.free_slots: Callable[[date], list] = lambda _day: []

    def items(self, notebook_id: int | None = None) -> list[Homework]:
        return self.repository.homework(notebook_id)

    def open_items(self, notebook_id: int | None = None) -> list[Homework]:
        return [item for item in self.items(notebook_id) if item.status != "done"]

    def get(self, homework_id: int) -> Homework:
        found = next((item for item in self.items() if item.id == homework_id), None)
        if not found:
            raise NotFoundError("Este dever de casa não existe mais.")
        return found

    def give(
        self, notebook_id: int, kind: str, start: datetime, minutes: int = 0, what: str = "", material: Material | None = None
    ) -> Homework:
        notebook = self.notebooks.get(notebook_id)
        if kind not in KINDS:
            raise ValidationError("Escolha o tipo do dever de casa.")
        if kind == "lesson" and not material:
            raise ValidationError("Escolha a videoaula.")
        minutes = int(minutes) or MINUTES[kind]
        if not 1 <= minutes <= MOST_MINUTES:
            raise ValidationError(f"A duração vai de 1 a {MOST_MINUTES} minutos.")
        start = start.astimezone()
        what = " ".join(what.split())
        subject = material.title if material else notebook.name
        title = f"{KINDS[kind]}: {subject}"
        if len(what) <= 80 and what:
            title = f"{title}, {what}"
        task = self.tasks.create_task(
            {"title": title[:180], "description": f"Dever de casa do caderno {notebook.name}." + (f"\n{what}" if what else ""),
             "icon_name": "notebook", "estimated_minutes": minutes, **_times(start, minutes)}
        )  # fmt: skip
        return self.get(self.repository.add_homework(task.id, notebook_id, kind, material.key if material else ""))

    def change_time(self, homework_id: int, start: datetime) -> Homework:
        item = self.get(homework_id)
        minutes = self.tasks.get(item.task_id).estimated_minutes or MINUTES.get(item.kind, 30)
        self.tasks.update_task(item.task_id, _times(start.astimezone(), minutes))
        return self.get(homework_id)

    def set_done(self, homework_id: int, done: bool) -> None:
        item = self.get(homework_id)
        (self.tasks.complete_task if done else self.tasks.reopen_task)(item.task_id)

    def suggest(self, kind: str, minutes: int = 0) -> list[Slot]:
        """The next free times, from the schedule of the person. Short breaks away from home only take cards."""
        minutes = int(minutes) or MINUTES.get(kind, 30)
        now, found = local_now(), []
        for ahead in range(DAYS_AHEAD):
            for slot in self.free_slots(local_today() + timedelta(days=ahead)):
                if slot.light and kind != "cards":
                    continue
                start = max(slot.start, now + timedelta(minutes=10))
                start += timedelta(minutes=-start.minute % 5, seconds=-start.second, microseconds=-start.microsecond)
                if (slot.end - start) >= timedelta(minutes=minutes):
                    found.append(Slot(start, minutes, slot.label))
        if kind == "cards":  # They fit in a break, and leave the long times for what needs them.
            light = {slot.start for ahead in range(DAYS_AHEAD) for slot in self.free_slots(local_today() + timedelta(days=ahead)) if slot.light}
            found.sort(key=lambda item: (item.start.date(), item.start not in light, item.start))
        return found


def is_late(item: Homework) -> bool:
    due = to_local(item.due_datetime)
    return bool(item.status != "done" and due and due < local_now())


def _times(start: datetime, minutes: int) -> dict:
    due = start + timedelta(minutes=minutes)
    return {
        "due_type": "datetime",
        "start_datetime": start.isoformat(timespec="seconds"),
        "due_datetime": due.isoformat(timespec="seconds"),
    }
