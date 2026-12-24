from __future__ import annotations

from datetime import timedelta

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget

from taskfy.core.models.entities import Task
from taskfy.core.time_utils import format_moment, local_day, local_today
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    page_layout,
    refills,
    row,
    scroll_column,
    toast,
)

MAX_ROWS = 100


class TrashPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self.refresh)
        self.clear_button = button("Esvaziar lixeira", self.confirm_clear, "delete", danger=True)
        root = page_layout(self, "Lixeira", self.clear_button)
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar tarefa excluída")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(lambda _text: self._debounce.start())
        self.date_filter = QComboBox()
        for text, days in (("Todas as datas", None), ("Hoje", 0), ("Últimos 7 dias", 7), ("Últimos 30 dias", 30)):
            self.date_filter.addItem(text, days)
        self.date_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        filters = row(self.search_input, self.date_filter)
        filters.setStretch(0, 1)
        root.addLayout(filters)
        scroll, self.items = scroll_column()
        root.addWidget(scroll, 1)

    @refills(lambda self: self.items)
    def refresh(self) -> None:
        tasks = self.services.task_service.list_tasks(
            search=self.search_input.text().strip() or None, only_deleted=True, sort_by="updated"
        )
        self.clear_button.setEnabled(bool(tasks))
        days = self.date_filter.currentData()
        if days is not None:
            first = local_today() - timedelta(days=days)
            tasks = [task for task in tasks if (day := local_day(task.deleted_at)) and day >= first]
        clear_layout(self.items)
        for task in tasks[:MAX_ROWS]:
            self.items.addWidget(self._row(task))
        if len(tasks) > MAX_ROWS:
            self.items.addWidget(label(f"Mostrando {MAX_ROWS} de {len(tasks)}. Use a busca para achar as outras."))
        if not tasks:
            self.items.addWidget(EmptyState("Nada na lixeira", "Tarefas excluídas ficam aqui até você apagá-las."))
        self.items.addStretch(1)

    def _row(self, task: Task) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        layout = QHBoxLayout(frame)
        layout.setContentsMargins(14, 8, 10, 8)
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(task.title, "TaskTitle"))
        texts.addWidget(label(f"Excluída {format_moment(task.deleted_at)}", wrap=False))
        layout.addLayout(texts, 1)
        layout.addWidget(button("Restaurar", lambda: self.restore_task(task.id), "restore"))
        layout.addWidget(
            button("", lambda: self.confirm_purge(task), "delete", danger=True, tooltip="Excluir para sempre")
        )
        return frame

    def _changed(self, message: str) -> None:
        toast(self, message)
        self.refresh()
        self.data_changed.emit()

    def restore_task(self, task_id: int) -> None:
        self.services.task_service.restore_task(task_id)
        self._changed("Tarefa restaurada.")

    def confirm_purge(self, task: Task) -> None:
        def purge() -> None:
            self.services.task_service.permanently_delete_task(task.id)
            self._changed("Tarefa excluída para sempre.")

        confirm(
            self,
            "Excluir para sempre?",
            f"{task.title}\n\nEsta ação não pode ser desfeita.",
            "Excluir para sempre",
            purge,
        )

    def confirm_clear(self) -> None:
        tasks = self.services.task_service.list_tasks(only_deleted=True)

        def clear() -> None:
            for task in tasks:
                self.services.task_service.permanently_delete_task(task.id)
            self._changed("Lixeira vazia.")

        confirm(
            self,
            "Esvaziar a lixeira?",
            f"{len(tasks)} tarefa(s) serão excluídas para sempre, inclusive as que a busca não mostra.",
            "Esvaziar lixeira",
            clear,
        )
