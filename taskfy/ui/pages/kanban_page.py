from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QVBoxLayout, QWidget

from taskfy.core.enums import TaskStatus
from taskfy.ui.components.task_card import TASK_MIME, TaskList
from taskfy.ui.components.widgets import label


class KanbanColumn(QFrame):
    def __init__(self, status: TaskStatus, actions, parent=None):
        super().__init__(parent)
        self.status = status
        self.actions = actions
        self.setObjectName("KanbanColumn")
        self.setAcceptDrops(True)
        self.setMinimumWidth(268)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(9, 10, 5, 10)
        self.header = label("", "SectionTitle", wrap=False)
        self.list = TaskList(actions, compact=True, batch=15)
        layout.addWidget(self.header)
        layout.addWidget(self.list.widget, 1)

    def set_tasks(self, tasks) -> None:
        self.header.setText(f"{self.status.label}  {len(tasks)}")
        self.list.set_tasks(tasks)

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(TASK_MIME):
            event.acceptProposedAction()
            self._highlight(True)

    def dragLeaveEvent(self, _event) -> None:  # noqa: N802
        self._highlight(False)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._highlight(False)
        event.acceptProposedAction()
        task_id = int(bytes(event.mimeData().data(TASK_MIME)).decode("ascii"))
        self.actions.run(f"status:{self.status.value}", task_id)

    def _highlight(self, on: bool) -> None:
        self.setProperty("dropping", on)
        self.style().unpolish(self)
        self.style().polish(self)


class KanbanView(QScrollArea):
    def __init__(self, actions, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        board = QWidget()
        layout = QHBoxLayout(board)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.columns = {status.value: KanbanColumn(status, actions) for status in TaskStatus}
        for column in self.columns.values():
            layout.addWidget(column, 1)
        self.setWidget(board)

    def set_tasks(self, tasks) -> None:
        for status, column in self.columns.items():
            column.set_tasks([task for task in tasks if task.status == status])
