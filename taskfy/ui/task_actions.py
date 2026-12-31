from __future__ import annotations

import logging
from datetime import date, timedelta

from PySide6.QtCore import QObject, QPoint, Signal
from PySide6.QtWidgets import QMenu

from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import format_moment, local_today
from taskfy.ui.components.widgets import last_line, open_modal
from taskfy.ui.dialogs.task_detail_dialog import TaskDetailDialog
from taskfy.ui.dialogs.task_dialog import TaskDialog
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme
from taskfy.ui.utils.worker import run_in_background

logger = logging.getLogger(__name__)


class TaskActions(QObject):
    """Everything a user can do to a task, in one place for every page that shows tasks."""

    data_changed = Signal()
    focus_requested = Signal(int)
    gym_requested = Signal(int)

    def __init__(self, services, window):
        super().__init__(window)
        self.services = services
        self.tasks = services.task_service
        self.window = window

    def run(self, action: str, task_id: int) -> None:
        if action == "focus":
            self.focus_requested.emit(task_id)
            return
        if action in {"open", "edit"}:
            getattr(self, action)(task_id)
            return
        try:
            if action == "duplicate":
                self.tasks.duplicate_task(task_id)
                self._changed("Tarefa duplicada.")
            elif action.startswith("status:"):
                self.set_status(task_id, action.removeprefix("status:"))
            else:
                status = {"complete": "done", "reopen": "todo", "archive": "archived"}.get(action)
                if status:
                    self.set_status(task_id, status)
                elif action == "delete":
                    before = self.tasks.get(task_id)
                    self.tasks.delete_task(task_id)
                    self._changed(f"“{before.title}” foi para a lixeira.", before)
        except TaskfyError as exc:
            self.window.toast(str(exc))

    def set_status(self, task_id: int, status: str) -> None:
        before = self.tasks.get(task_id)
        if before.status == status:
            return
        if status == "done":
            self.tasks.complete_task(task_id)
        else:
            self.tasks.set_status(task_id, status)
        messages = {
            "done": "Tarefa concluída.",
            "todo": "Tarefa marcada como a fazer.",
            "in_progress": "Tarefa em andamento.",
            "paused": "Tarefa pausada.",
            "archived": "Tarefa arquivada.",
        }
        message = messages[status]
        following = self.tasks.follow_up(task_id) if status == "done" else None
        if following:
            message += f" Próxima: {format_moment(following.due_datetime)}."
        if status == "done" and (note := self.tasks.gym_note(task_id)):
            message += f" {note}"
        self._changed(message, before)

    def reschedule(self, task_id: int, day: date | None) -> None:
        before = self.tasks.get(task_id)
        try:
            task = self.tasks.reschedule(task_id, day)
        except TaskfyError as exc:
            self.window.toast(str(exc))
            return
        due = format_moment(task.due_datetime, fallback="sem prazo")
        self._changed(f"Novo prazo: {due}.", before)
        self._sync_google(task)

    def show_menu(self, task_id: int, position: QPoint) -> None:
        task = self.tasks.get(task_id)
        menu = QMenu(self.window)
        menu.setStyleSheet(theme.sheet())
        menu.aboutToHide.connect(menu.deleteLater)

        def add(target: QMenu, text: str, icon_name: str, callback) -> None:
            action = target.addAction(icon(icon_name), text) if icon_name else target.addAction(text)
            action.triggered.connect(lambda _checked=False: callback())

        def command(name: str):
            return lambda: self.run(name, task_id)

        add(menu, "Abrir", "tasks", command("open"))
        add(menu, "Editar", "edit", command("edit"))
        if task.status in {"done", "archived"}:
            add(menu, "Reabrir", "restore", command("reopen"))
        else:
            add(menu, "Iniciar foco", "play", command("focus"))
            later = menu.addMenu(icon("calendar"), "Mudar prazo")
            today = local_today()
            days = [
                ("Hoje", today),
                ("Amanhã", today + timedelta(days=1)),
                ("Próxima segunda", today + timedelta(days=7 - today.weekday())),
                ("Daqui a uma semana", today + timedelta(days=7)),
                ("Sem prazo", None),
            ]
            for text, day in days:
                add(later, text, "", lambda day=day: self.reschedule(task_id, day))
            state = menu.addMenu(icon("kanban"), "Mudar status")
            for value, text in (("todo", "A fazer"), ("in_progress", "Em andamento"), ("paused", "Pausada")):
                if value != task.status:
                    add(state, text, "", command(f"status:{value}"))
        add(menu, "Duplicar", "copy", command("duplicate"))
        if self.services.google_calendar.available() and task.due_datetime:
            sent = lambda: self._send_to_google(task_id, "Tarefa enviada à Google Agenda.")  # noqa: E731
            add(menu, "Enviar à Google Agenda", "upload", sent)
        if task.google_calendar_event_id:
            add(menu, "Abrir na Google Agenda", "google", lambda: self._open_event(task_id))
        menu.addSeparator()
        if task.status != "archived":
            add(menu, "Arquivar", "archive", command("archive"))
        add(menu, "Mover para a lixeira", "delete", command("delete"))
        menu.popup(position)

    def create(self, day: date | None = None) -> None:
        self._edit(None, day)

    def edit(self, task_id: int) -> None:
        self._edit(self.tasks.get(task_id))

    def create_from(self, payload: dict) -> bool:
        try:
            task = self.tasks.create_task(payload)
        except TaskfyError as exc:
            self.window.toast(str(exc))
            return False
        due = format_moment(task.due_datetime)
        self._changed(f"Tarefa criada para {due}." if due else "Tarefa criada.")
        return True

    def open(self, task_id: int) -> None:
        dialog = TaskDetailDialog(self.services, task_id)
        overlay = open_modal(self.window, dialog)
        dialog.closed.connect(overlay.close)
        dialog.data_changed.connect(self.data_changed)

        def leave(action: str) -> None:
            overlay.close()
            if action == "gym":
                self.gym_requested.emit(dialog.workout_id)
                return
            self.run(action, task_id)

        dialog.action_requested.connect(leave)

    def _edit(self, task, day: date | None = None) -> None:
        dialog = TaskDialog(self.services, task, day=day)
        overlay = open_modal(self.window, dialog)

        def save() -> None:
            try:
                if task:
                    saved = self.tasks.update_task(task.id, dialog.payload())
                else:
                    saved = self.tasks.create_task(dialog.payload())
            except TaskfyError as exc:
                dialog.show_error(str(exc))
                return
            except Exception as exc:
                logger.exception("Falha ao salvar tarefa")
                dialog.show_error(last_line(exc, "Não foi possível salvar a tarefa."))
                return
            overlay.close()
            self._changed("Tarefa salva.")
            self._sync_google(saved)

        dialog.accepted.connect(save)
        dialog.rejected.connect(overlay.close)

    def _changed(self, message: str, before=None) -> None:
        if before:
            self.window.toast(message, "Desfazer", lambda: self._undo(before))
        else:
            self.window.toast(message)
        self.data_changed.emit()

    def _undo(self, before) -> None:
        self.tasks.undo(before)
        self.data_changed.emit()

    def _sync_google(self, task) -> None:
        if not task.sync_enabled or not self.services.google_calendar.available():
            return
        self._send_to_google(task.id)

    def _send_to_google(self, task_id: int, message: str = "") -> None:
        def done(_result: object) -> None:
            self.services.notification_service.google_sync_completed()
            if message:
                self._changed(message)

        run_in_background(
            self,
            lambda: self.services.google_calendar.sync_task(task_id),
            done,
            lambda error: self.window.toast(last_line(error, "Falha ao enviar à Google Agenda.")),
        )

    def _open_event(self, task_id: int) -> None:
        run_in_background(
            self,
            lambda: self.services.google_calendar.open_event(task_id),
            None,
            lambda error: self.window.toast(last_line(error, "O evento não abriu.")),
        )
