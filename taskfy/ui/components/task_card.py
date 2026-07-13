from __future__ import annotations

from PySide6.QtCore import QByteArray, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from taskfy.core.models.entities import Task
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.image_utils import pixmap_from_file


class TaskCard(QFrame):
    action_requested = Signal(str, int)

    def __init__(self, task: Task, *, compact: bool = False, parent=None):
        super().__init__(parent)
        self.task = task
        self.compact = compact
        self._drag_start: QPoint | None = None
        self._dragging = False
        self.setObjectName("TaskCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(False)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        apply_cartoon_shadow(self, offset=4)
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 11, 13, 11)
        layout.setSpacing(8)

        top = QHBoxLayout()
        dot = QLabel()
        dot.setFixedSize(20, 20)
        dot_color = "#55D48B" if self.task.status == "done" else "#FF79A8"
        if self.task.status == "in_progress":
            dot_color = "#FFC170"
        elif self.task.status == "archived":
            dot_color = "#7FD7FF"
        dot.setStyleSheet(
            f"background: {dot_color}; border: 3px solid #050407; border-radius: 10px;"
        )
        top.addWidget(dot)
        title = QLabel(self.task.title)
        title.setObjectName("TaskTitle")
        title.setWordWrap(True)
        if self.compact:
            title.setMaximumHeight(48)
        top.addWidget(title, 1)
        if self.task.priority_name:
            priority = QLabel(self.task.priority_name)
            priority.setObjectName("Badge")
            priority.setMaximumWidth(96 if self.compact else 140)
            priority.setStyleSheet(
                f"background: {self.task.priority_color or '#EFA1B5'}; "
                "border: 2px solid #050407; border-radius: 10px; "
                "padding: 4px 8px; color: #050407; font-size: 11px; font-weight: 700;"
            )
            top.addWidget(priority)
        layout.addLayout(top)

        if self.task.image_path and not self.compact:
            pixmap = pixmap_from_file(self.task.image_path)
            if not pixmap.isNull():
                image = QLabel()
                image.setPixmap(pixmap.scaledToWidth(180, Qt.TransformationMode.SmoothTransformation))
                image.setMaximumHeight(95)
                image.setScaledContents(False)
                image.setStyleSheet("background: transparent;")
                layout.addWidget(image)

        if self.task.description:
            limit = 76 if self.compact else 160
            description = QLabel(self.task.description[:limit])
            description.setWordWrap(True)
            description.setObjectName("Muted")
            if self.compact:
                description.setMaximumHeight(42)
            layout.addWidget(description)

        meta_parts = [
            self.task.category_name or "Sem categoria",
            self.task.due_datetime or self.task.end_datetime or "Sem prazo",
        ]
        if self.task.subtask_count:
            meta_parts.append(f"{self.task.completed_subtask_count}/{self.task.subtask_count} subtarefas")
        if self.task.linked_book_title:
            meta_parts.append(f"Doc: {self.task.linked_book_title}")
        meta = QLabel("  |  ".join(meta_parts))
        meta.setObjectName("Muted")
        meta.setWordWrap(True)
        layout.addWidget(meta)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        completion_action = "reopen" if self.task.status == "done" else "complete"
        completion_text = "Reabrir" if self.task.status == "done" else "Concluir"
        for action, text in [
            (completion_action, completion_text),
            ("edit", "Editar"),
            ("focus", "Foco"),
            ("duplicate", "Duplicar"),
            ("archive", "Arquivar"),
            ("delete", "Excluir"),
        ]:
            button = QPushButton("" if self.compact else text)
            button.setObjectName("IconButton" if self.compact else "MiniButton")
            button.setProperty("taskAction", action)
            button.setToolTip(text)
            button.setIcon(
                icon(
                    {
                        "complete": "check",
                        "reopen": "archive",
                        "edit": "edit",
                        "focus": "play",
                        "duplicate": "tasks",
                        "archive": "archive",
                        "delete": "delete",
                    }[action]
                )
            )
            if self.compact:
                button.setFixedSize(36, 34)
            if action == "delete":
                button.setObjectName("DangerButton" if not self.compact else "IconButton")
                button.setProperty("buttonRole", "danger")
            button.clicked.connect(lambda checked=False, a=action: self.action_requested.emit(a, self.task.id))
            actions.addWidget(button)
        layout.addLayout(actions)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if not (event.buttons() & Qt.MouseButton.LeftButton) or self._drag_start is None:
            return
        if (event.position().toPoint() - self._drag_start).manhattanLength() < 12:
            return
        self._dragging = True
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-taskfy-task-id", QByteArray(str(self.task.id).encode("ascii")))
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        should_open = (
            event.button() == Qt.MouseButton.LeftButton
            and self._drag_start is not None
            and not self._dragging
            and not self._release_on_button(event.position().toPoint())
        )
        self._drag_start = None
        self._dragging = False
        if should_open:
            self.action_requested.emit("open", self.task.id)
            return
        super().mouseReleaseEvent(event)

    def _release_on_button(self, position: QPoint) -> bool:
        child = self.childAt(position)
        while child:
            if isinstance(child, QPushButton):
                return True
            child = child.parentWidget()
            if child is self:
                return False
        return False

