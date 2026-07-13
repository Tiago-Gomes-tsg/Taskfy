from __future__ import annotations

from datetime import UTC, datetime, timedelta

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import Task
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon


class TrashPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(250)
        self._debounce.timeout.connect(self.refresh)
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        title = QLabel("Lixeira")
        title.setObjectName("PageTitle")
        clear_button = QPushButton("Limpar lixeira")
        clear_button.setProperty("buttonRole", "danger")
        clear_button.setIcon(icon("delete"))
        clear_button.clicked.connect(self.confirm_clear)
        header.addWidget(title, 1)
        header.addWidget(clear_button)
        root.addLayout(header)

        filters = QHBoxLayout()
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar tarefa excluida")
        self.search_input.textChanged.connect(lambda: self._debounce.start())
        self.date_filter = QComboBox()
        for value, label in [
            ("all", "Todas as datas"),
            ("today", "Hoje"),
            ("7d", "Ultimos 7 dias"),
            ("30d", "Ultimos 30 dias"),
        ]:
            self.date_filter.addItem(label, value)
        self.date_filter.currentIndexChanged.connect(lambda _index: self.refresh())
        filters.addWidget(self.search_input, 1)
        filters.addWidget(self.date_filter)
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
            only_deleted=True,
            sort_by="updated",
        )
        tasks = [task for task in tasks if self._matches_date_filter(task)]
        if not tasks:
            empty = EmptyState(
                "Lixeira vazia",
                "Tarefas excluidas aparecem aqui antes da remocao permanente.",
                "Atualizar",
            )
            empty.action_requested.connect(self.refresh)
            self.list_layout.addWidget(empty)
            self.list_layout.addStretch(1)
            return
        for task in tasks:
            self.list_layout.addWidget(self._row(task))
        self.list_layout.addStretch(1)

    def _row(self, task: Task) -> QFrame:
        row = QFrame()
        row.setObjectName("Card")
        apply_cartoon_shadow(row, offset=3)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)

        info = QVBoxLayout()
        title = QLabel(task.title)
        title.setObjectName("TaskTitle")
        title.setWordWrap(True)
        deleted = QLabel(f"Excluida em: {task.deleted_at or '-'}")
        deleted.setObjectName("Muted")
        deleted.setWordWrap(True)
        info.addWidget(title)
        info.addWidget(deleted)
        layout.addLayout(info, 1)

        restore = QPushButton("Restaurar")
        restore.setProperty("buttonRole", "create")
        restore.setIcon(icon("archive"))
        restore.clicked.connect(lambda checked=False, task_id=task.id: self.restore_task(task_id))
        purge = QPushButton("Excluir")
        purge.setProperty("buttonRole", "danger")
        purge.setIcon(icon("delete"))
        purge.clicked.connect(lambda checked=False, task_id=task.id: self.confirm_purge(task_id))
        layout.addWidget(restore)
        layout.addWidget(purge)
        return row

    def _matches_date_filter(self, task: Task) -> bool:
        value = self.date_filter.currentData()
        if value == "all":
            return True
        deleted_at = self._parse_deleted_at(task)
        if deleted_at is None:
            return False
        now = datetime.now(deleted_at.tzinfo or UTC)
        if value == "today":
            return deleted_at.date() == now.date()
        days = 7 if value == "7d" else 30
        return deleted_at >= now - timedelta(days=days)

    def _parse_deleted_at(self, task: Task) -> datetime | None:
        if not task.deleted_at:
            return None
        try:
            return datetime.fromisoformat(task.deleted_at)
        except ValueError:
            return None

    def restore_task(self, task_id: int) -> None:
        try:
            self.services.task_service.restore_task(task_id)
            self.notice.show_message("Tarefa restaurada.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def confirm_purge(self, task_id: int) -> None:
        task = self.services.task_service.get(task_id)
        dialog = ConfirmDialog(
            "Excluir permanentemente",
            f"{task.title}\n\nEsta acao nao pode ser desfeita.",
            confirm_text="Excluir permanentemente",
            destructive=True,
            parent=self,
        )
        overlay = ModalOverlay(dialog, self._overlay_parent())
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: self._purge_confirmed(task_id, overlay))
        overlay.show()

    def _purge_confirmed(self, task_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        try:
            self.services.task_service.permanently_delete_task(task_id)
            self.notice.show_message("Tarefa excluida permanentemente.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def confirm_clear(self) -> None:
        tasks = self.services.task_service.list_tasks(only_deleted=True, sort_by="updated")
        if not tasks:
            self.notice.show_message("A lixeira ja esta vazia.")
            return
        dialog = ConfirmDialog(
            "Limpar lixeira",
            f"{len(tasks)} tarefa(s) serao excluidas permanentemente.",
            confirm_text="Limpar lixeira",
            destructive=True,
            parent=self,
        )
        overlay = ModalOverlay(dialog, self._overlay_parent())
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: self._clear_confirmed(tasks, overlay))
        overlay.show()

    def _clear_confirmed(self, tasks: list[Task], overlay: ModalOverlay) -> None:
        overlay.close()
        for task in tasks:
            self.services.task_service.permanently_delete_task(task.id)
        self.notice.show_message("Lixeira limpa.")
        self.data_changed.emit()
        self.refresh()

    def _clear(self) -> None:
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()

    def _overlay_parent(self) -> QWidget:
        window = self.window()
        if hasattr(window, "centralWidget") and window.centralWidget():
            return window.centralWidget()
        return self
