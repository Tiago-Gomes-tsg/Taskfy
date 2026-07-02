from __future__ import annotations

from PySide6.QtCore import QByteArray, QMimeData, QPoint, Qt, Signal
from PySide6.QtGui import QDrag, QMouseEvent, QPixmap
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from taskfy.core.models.entities import Task
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon


class TaskCard(QFrame):
    action_requested = Signal(str, int)

    def __init__(self, task: Task, *, compact: bool = False, parent=None):
        super().__init__(parent)
        self.task = task
        self.compact = compact
        self._drag_start: QPoint | None = None
        self.setObjectName("TaskCard")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAcceptDrops(False)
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
        top.addWidget(title, 1)
        if self.task.priority_name:
            priority = QLabel(self.task.priority_name)
            priority.setObjectName("Badge")
            priority.setStyleSheet(
                f"background: {self.task.priority_color or '#EFA1B5'}; "
                "border: 2px solid #050407; border-radius: 10px; "
                "padding: 4px 8px; color: #050407; font-size: 11px; font-weight: 700;"
            )
            top.addWidget(priority)
        layout.addLayout(top)

        if self.task.image_path:
            pixmap = QPixmap(self.task.image_path)
            if not pixmap.isNull():
                image = QLabel()
                image.setPixmap(pixmap.scaledToWidth(180, Qt.TransformationMode.SmoothTransformation))
                image.setMaximumHeight(95)
                image.setScaledContents(False)
                image.setStyleSheet("background: transparent;")
                layout.addWidget(image)

        if self.task.description and not self.compact:
            description = QLabel(self.task.description[:160])
            description.setWordWrap(True)
            description.setObjectName("Muted")
            layout.addWidget(description)

        meta_parts = [
            self.task.category_name or "Sem categoria",
            self.task.due_datetime or self.task.end_datetime or "Sem prazo",
        ]
        meta = QLabel("  |  ".join(meta_parts))
        meta.setObjectName("Muted")
        meta.setWordWrap(True)
        layout.addWidget(meta)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        for action, text in [
            ("complete", "Concluir"),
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
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-taskfy-task-id", QByteArray(str(self.task.id).encode("ascii")))
        drag.setMimeData(mime)
        drag.exec(Qt.DropAction.MoveAction)

