from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QThreadPool, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.file_validation import MAX_TASK_TITLE_LENGTH
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.task_card import TaskCard
from taskfy.ui.dialogs.task_dialog import TaskDialog
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class TasksPage(QWidget):
    data_changed = Signal()
    focus_requested = Signal(int)

    def __init__(self, services, title: str = "Minhas tarefas", *, embedded: bool = False, parent=None):
        super().__init__(parent)
        self.services = services
        self.title_text = title
        self.embedded = embedded
        self.task_editor: Callable[[int | None], None] | None = None
        self.thread_pool = QThreadPool.globalInstance()
        self.pending_delete_id: int | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh)
        self._delete_timer = QTimer(self)
        self._delete_timer.setSingleShot(True)
        self._delete_timer.setInterval(3500)
        self._delete_timer.timeout.connect(self._reset_pending_delete)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0) if self.embedded else root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(13)
        if not self.embedded:
            header = QHBoxLayout()
            title = QLabel(self.title_text)
            title.setObjectName("PageTitle")
            new_button = QPushButton("Nova tarefa")
            new_button.setObjectName("PrimaryButton")
            new_button.setIcon(icon("tasks"))
            new_button.clicked.connect(self.create_task)
            header.addWidget(title, 1)
            header.addWidget(new_button)
            root.addLayout(header)

        filters = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar tarefa")
        self.search_input.setMaxLength(MAX_TASK_TITLE_LENGTH)
        self.search_input.textChanged.connect(lambda: self._debounce.start())
        self.status_filter = QComboBox()
        self.status_filter.addItem("Todos os status", None)
        for value, label in [
            ("todo", "A fazer"),
            ("in_progress", "Em andamento"),
            ("paused", "Pausada"),
            ("done", "Concluída"),
            ("archived", "Arquivada"),
        ]:
            self.status_filter.addItem(label, value)
        self.status_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        self.sort_filter = QComboBox()
        for value, label in [
            ("priority_smart", "Prioridade inteligente"),
            ("priority", "Nível de prioridade"),
            ("due", "Prazo"),
            ("title", "Ordem alfabética"),
            ("created", "Criação recente"),
            ("created_oldest", "Criação antiga"),
            ("updated", "Atualização"),
        ]:
            self.sort_filter.addItem(label, value)
        self.sort_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        filters.addWidget(self.search_input, 2)
        filters.addWidget(self.status_filter)
        filters.addWidget(self.sort_filter)
        root.addLayout(filters)

        self.notice = InlineNotice()
        root.addWidget(self.notice)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.content = QWidget()
        self.list_layout = QVBoxLayout(self.content)
        self.list_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

    def refresh(self) -> None:
        self._clear()
        tasks = self.services.task_service.list_tasks(
            search=self.search_input.text().strip() or None,
            status=self.status_filter.currentData(),
            sort_by=self.sort_filter.currentData() or "priority",
        )
        if not tasks:
            empty = EmptyState(
                "Sem tarefas por aqui",
                "Crie uma tarefa para começar a organizar o seu dia.",
                "Nova tarefa",
            )
            empty.action_requested.connect(self.create_task)
            self.list_layout.addWidget(empty)
            return
        for task in tasks:
            card = TaskCard(task)
            card.action_requested.connect(self.handle_action)
            self.list_layout.addWidget(card)
        self.list_layout.addStretch(1)

    def create_task(self) -> None:
        if self.task_editor:
            self.task_editor(None)
            return
        self._open_task_modal()

    def edit_task(self, task_id: int) -> None:
        if self.task_editor:
            self.task_editor(task_id)
            return
        self._open_task_modal(task_id)

    def handle_action(self, action: str, task_id: int) -> None:
        if action == "edit":
            self.edit_task(task_id)
        elif action == "complete":
            self.services.task_service.complete_task(task_id)
        elif action == "archive":
            self.services.task_service.archive_task(task_id)
        elif action == "duplicate":
            self.services.task_service.duplicate_task(task_id)
        elif action == "focus":
            self.focus_requested.emit(task_id)
            return
        elif action == "delete":
            if self.pending_delete_id != task_id:
                self.pending_delete_id = task_id
                self._delete_timer.start()
                self.notice.show_message("Clique em Excluir novamente para mover a tarefa para a lixeira.")
                return
            self.services.task_service.delete_task(task_id)
            self.pending_delete_id = None
            self.notice.show_message("Tarefa movida para a lixeira.")
        self.data_changed.emit()
        self.refresh()

    def _open_task_modal(self, task_id: int | None = None) -> None:
        task = self.services.task_service.get(task_id) if task_id else None
        dialog = TaskDialog(self.services, task, self)
        parent = self.window().centralWidget() if hasattr(self.window(), "centralWidget") else self
        overlay = ModalOverlay(dialog, parent or self)

        def persist() -> object:
            if task_id:
                return self.services.task_service.update_task(task_id, dialog.payload())
            return self.services.task_service.create_task(dialog.payload())

        def save() -> None:
            dialog.setEnabled(False)
            worker = Worker(persist)
            worker.signals.finished.connect(lambda _result: self._modal_saved(overlay))
            worker.signals.failed.connect(lambda error: self._modal_failed(dialog, error))
            self.thread_pool.start(worker)

        dialog.accepted.connect(save)
        dialog.rejected.connect(overlay.close)
        overlay.show()

    def _modal_saved(self, overlay: ModalOverlay) -> None:
        overlay.close()
        self.notice.show_message("Tarefa salva.")
        self.data_changed.emit()
        self.refresh()

    def _modal_failed(self, dialog: TaskDialog, error: str) -> None:
        dialog.setEnabled(True)
        self.notice.show_message(error.splitlines()[-1] if error else "Não foi possível salvar a tarefa.")

    def _reset_pending_delete(self) -> None:
        self.pending_delete_id = None

    def _clear(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()
