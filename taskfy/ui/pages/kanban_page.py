from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QScrollArea, QVBoxLayout, QWidget

from taskfy.core.enums import TaskStatus
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.task_card import TaskCard
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.effects import apply_cartoon_shadow


class KanbanColumn(QFrame):
    task_dropped = Signal(int, str)
    task_action_requested = Signal(str, int)

    def __init__(self, title: str, status: str, parent=None):
        super().__init__(parent)
        self.status = status
        self.setObjectName("KanbanColumn")
        self.setAcceptDrops(True)
        apply_cartoon_shadow(self, offset=5)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(12, 12, 12, 12)
        self.header = QLabel(title)
        self.header.setStyleSheet("font-weight: 900; font-size: 15px; background: transparent;")
        self.root.addWidget(self.header)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setSpacing(8)
        self.scroll.setWidget(self.content)
        self.root.addWidget(self.scroll, 1)

    def set_tasks(self, tasks) -> None:
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()
        self.header.setText(f"{self.header.text().split('(')[0].strip()} ({len(tasks)})")
        for task in tasks:
            card = TaskCard(task, compact=True)
            card.action_requested.connect(self.task_action_requested.emit)
            self.content_layout.addWidget(card)
        self.content_layout.addStretch(1)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat("application/x-taskfy-task-id"):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        raw = bytes(event.mimeData().data("application/x-taskfy-task-id")).decode("ascii")
        self.task_dropped.emit(int(raw), self.status)
        event.acceptProposedAction()


class KanbanPage(QWidget):
    data_changed = Signal()
    focus_requested = Signal(int)
    edit_requested = Signal(int)
    detail_requested = Signal(int)

    def __init__(self, services, *, embedded: bool = False, parent=None):
        super().__init__(parent)
        self.services = services
        self.embedded = embedded
        self.columns: dict[str, KanbanColumn] = {}
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0) if self.embedded else root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        if not self.embedded:
            title = QLabel("Kanban")
            title.setObjectName("PageTitle")
            root.addWidget(title)

        hint = QLabel("Arraste cards entre colunas para mudar o status.")
        hint.setObjectName("Muted")
        root.addWidget(hint)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        board_scroll = QScrollArea()
        board_scroll.setWidgetResizable(True)
        board_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        board_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        board_widget = QWidget()
        board = QHBoxLayout(board_widget)
        board.setContentsMargins(0, 0, 0, 0)
        board.setSpacing(16)
        for status in [
            TaskStatus.TODO,
            TaskStatus.IN_PROGRESS,
            TaskStatus.PAUSED,
            TaskStatus.DONE,
            TaskStatus.ARCHIVED,
        ]:
            column = KanbanColumn(status.label, status.value)
            column.setMinimumWidth(300)
            column.setMaximumWidth(340)
            column.task_dropped.connect(self.move_task)
            column.task_action_requested.connect(self.handle_action)
            self.columns[status.value] = column
            board.addWidget(column)
        board_widget.setMinimumWidth(5 * 316)
        board_scroll.setWidget(board_widget)
        root.addWidget(board_scroll, 1)

    def refresh(self) -> None:
        tasks = self.services.task_service.list_tasks(sort_by="priority")
        grouped = {status.value: [] for status in TaskStatus}
        for task in tasks:
            grouped.setdefault(task.status, []).append(task)
        for status, column in self.columns.items():
            column.set_tasks(grouped.get(status, []))

    def move_task(self, task_id: int, status: str) -> None:
        self.services.task_service.set_status(task_id, status)
        self.data_changed.emit()
        self.refresh()

    def handle_action(self, action: str, task_id: int) -> None:
        if action == "open":
            self.detail_requested.emit(task_id)
            return
        if action == "edit":
            self.edit_requested.emit(task_id)
            return
        if action == "focus":
            self.focus_requested.emit(task_id)
            return
        if action == "complete":
            self.services.task_service.complete_task(task_id)
        elif action == "reopen":
            self.services.task_service.reopen_task(task_id)
        elif action == "archive":
            self.services.task_service.archive_task(task_id)
        elif action == "duplicate":
            self.services.task_service.duplicate_task(task_id)
        elif action == "delete":
            self._confirm_delete(task_id)
            return
        self.data_changed.emit()
        self.refresh()

    def _confirm_delete(self, task_id: int) -> None:
        task = self.services.task_service.get(task_id)
        dialog = ConfirmDialog(
            "Mover card para a lixeira",
            f"{task.title}\n\nO card podera ser restaurado na Lixeira.",
            confirm_text="Mover para lixeira",
            destructive=True,
            parent=self,
        )
        overlay = ModalOverlay(dialog, self._overlay_parent())
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: self._delete_confirmed(task_id, overlay))
        overlay.show()

    def _delete_confirmed(self, task_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        self.services.task_service.delete_task(task_id)
        self.notice.show_message("Card movido para a lixeira.")
        self.data_changed.emit()
        self.refresh()

    def _overlay_parent(self) -> QWidget:
        window = self.window()
        if hasattr(window, "centralWidget") and window.centralWidget():
            return window.centralWidget()
        return self
