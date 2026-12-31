from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QLabel, QTextEdit, QVBoxLayout, QWidget

from taskfy.core.enums import TaskStatus
from taskfy.core.errors import TaskfyError
from taskfy.core.recurrence import RECURRENCE_LABELS
from taskfy.core.time_utils import format_duration, format_moment
from taskfy.ui.components.widgets import (
    button,
    card,
    clear_layout,
    label,
    row,
    scroll_column,
)
from taskfy.ui.image_utils import pixmap_from_file
from taskfy.ui.utils.outside import open_book_file
from taskfy.ui.utils.worker import run_in_background

SYNC_LABELS = {"pending": "aguardando envio", "synced": "sincronizada", "error": "erro ao sincronizar"}


class TaskDetailDialog(QWidget):
    closed = Signal()
    data_changed = Signal()
    action_requested = Signal(str)

    def __init__(self, services, task_id: int, parent=None):
        super().__init__(parent)
        self.services = services
        self.task_id = task_id
        self.setObjectName("InlineModal")
        self.setMinimumSize(620, 420)
        self.setMaximumHeight(700)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 18)
        root.setSpacing(11)
        self.title = label("", "DialogTitle")
        self.meta = label()
        scroll, self.content = scroll_column()
        self.complete_button = button("Concluir", self._toggle_done, "check", primary=True)
        root.addWidget(self.title)
        root.addWidget(self.meta)
        root.addWidget(scroll, 1)
        root.addLayout(
            row(
                self.complete_button,
                button("Editar", lambda: self.action_requested.emit("edit"), "edit"),
                button("Iniciar foco", lambda: self.action_requested.emit("focus"), "play"),
                1,
                button("Fechar", self.closed.emit),
            )
        )
        self.initial_focus = self.complete_button
        self.workout_id = 0
        self.refresh()

    def refresh(self) -> None:
        task = self.services.task_service.get(self.task_id)
        self.title.setText(task.title)
        self.complete_button.setText("Reabrir" if task.status == "done" else "Concluir")
        due = format_moment(task.due_datetime or task.end_datetime)
        meta = [
            TaskStatus(task.status).label,
            f"Prazo: {due}" if due else "Sem prazo",
            task.category_name or "Sem categoria",
            f"Prioridade: {task.priority_name}" if task.priority_name else "",
            RECURRENCE_LABELS.get(task.recurrence_rule or "", ""),
            f"Estimativa: {format_duration(task.estimated_minutes * 60)}" if task.estimated_minutes else "",
            f"Foco: {format_duration(task.actual_minutes * 60)}" if task.actual_minutes else "",
            f"Google: {SYNC_LABELS.get(task.sync_status, task.sync_status)}" if task.sync_enabled else "",
        ]
        self.meta.setText("  ·  ".join(part for part in meta if part))

        clear_layout(self.content)
        self._section("Descrição", self._readable(task.description or "Sem descrição."))
        if items := self.services.task_service.list_subtasks(task.id):
            done = sum(item.completed for item in items)
            boxes = []
            for item in items:
                box = QCheckBox(item.title)
                box.setChecked(item.completed)
                box.toggled.connect(lambda checked, item_id=item.id: self._check_subtask(item_id, checked))
                boxes.append(box)
            self._section(f"Subtarefas ({done}/{len(items)})", *boxes)
        link = self.services.workout_tasks.link_of(task.id)
        if link and link.workout:
            self.workout_id = link.workout.id
            self._section(
                "Academia",
                label(f"Ligada a {link.workout.name}. Marcar um exercício registra as séries dele na academia."),
                row(button("Abrir na academia", lambda: self.action_requested.emit("gym"), "dumbbell"), 1),
            )
        if task.notes.strip():
            self._section("Notas", self._readable(task.notes))
        if task.image_path:
            pixmap = pixmap_from_file(task.image_path)
            image = QLabel()
            if pixmap.isNull():
                image.setText("O arquivo da imagem não foi encontrado.")
            else:
                size = pixmap.size().scaled(540, 320, Qt.AspectRatioMode.KeepAspectRatio)
                image.setPixmap(
                    pixmap.scaled(size.boundedTo(pixmap.size()), mode=Qt.TransformationMode.SmoothTransformation)
                )
            self._section("Imagem", image)
        if task.linked_book_id:
            self._book_section(task.linked_book_id)
        self.content.addStretch(1)

    def _section(self, title: str, *items) -> None:
        frame, _layout = card(title, *items, name="DialogSection")
        self.content.addWidget(frame)

    def _readable(self, text: str) -> QLabel:
        widget = label(text.strip(), "")
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return widget

    def _book_section(self, book_id: int) -> None:
        try:
            book = self.services.book_service.get(book_id)
        except TaskfyError as exc:
            self._section("Documento", label(str(exc)))
            return
        preview = QTextEdit()
        preview.setReadOnly(True)
        preview.setFixedHeight(180)
        preview.hide()

        def show(text: object) -> None:
            preview.setPlainText(str(text) or "Nenhum texto encontrado.")

        def load() -> None:
            preview.show()
            preview.setPlainText("Lendo o documento...")
            service = self.services.book_service
            run_in_background(preview, lambda: service.extract_preview(book.id, 8_000), show, show)

        open_file = button(
            "Abrir arquivo", lambda: open_book_file(self, book.file_path), "book"
        )
        self._section("Documento", label(book.title, ""), row(open_file, button("Ver prévia", load), 1), preview)

    def _check_subtask(self, subtask_id: int, checked: bool) -> None:
        tasks = self.services.task_service
        tasks.set_subtask_completed(subtask_id, checked)
        if checked and (note := tasks.gym_note(self.task_id)):
            link = self.services.workout_tasks

            def forget() -> None:
                link.forget(self.task_id)
                self.data_changed.emit()

            undo = ("Tirar da academia", forget) if link.last[self.task_id].added else ()
            if show := getattr(self.window(), "toast", None):
                show(note, *undo)
        self.data_changed.emit()
        # The rebuild replaces the check box that is still handling this click.
        QTimer.singleShot(0, self, self.refresh)

    def _toggle_done(self) -> None:
        done = self.services.task_service.get(self.task_id).status == "done"
        self.action_requested.emit("reopen" if done else "complete")
