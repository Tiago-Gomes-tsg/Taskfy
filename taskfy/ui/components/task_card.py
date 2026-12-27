from __future__ import annotations

import re
from collections.abc import Callable
from html import escape

from PySide6.QtCore import QByteArray, QMimeData, QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QDrag, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout

from taskfy.core.models.entities import Task
from taskfy.core.recurrence import RECURRENCE_LABELS
from taskfy.core.time_utils import format_due, format_moment, local_now, to_local
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    filling,
    label,
    scroll_column,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.motion import celebrate
from taskfy.ui.themes import theme

_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")

TASK_MIME = "application/x-taskfy-task-id"
CLOSED = {"done", "archived"}


class TaskCard(QFrame):
    """One task: a check circle, the title, one line of details, focus and a menu."""

    action_requested = Signal(str, int)
    menu_requested = Signal(int, QPoint)

    def __init__(self, task: Task, *, compact: bool = False, show_category: bool = True, parent=None):
        super().__init__(parent)
        self.task = task
        self.look = self.look_of(task, compact, show_category)
        self._drag_start: QPoint | None = None
        self.setObjectName("TaskCard")
        self.setAccessibleName(task.title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        done = task.status == "done"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(11)
        self.check = QPushButton()
        self.check.setObjectName("CheckButton")
        self.check.setCheckable(True)
        self.check.setChecked(done)
        if done:
            self.check.setIcon(icon("check"))
            self.check.setIconSize(QSize(14, 14))
        self.check.setToolTip("Reabrir tarefa" if done else "Concluir tarefa")
        self.check.setAccessibleName(self.check.toolTip())
        self.check.clicked.connect(lambda: self._check_clicked(done))
        layout.addWidget(self.check)

        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = ElidedLabel(task.title, "TaskTitle")
        title.setProperty("done", done)
        font = title.font()
        font.setStrikeOut(done)
        title.setFont(font)
        texts.addWidget(title)
        if details := self.look[1]:
            separator = "&nbsp;&nbsp;·&nbsp;&nbsp;"
            # Narrow cards put each detail on its own line instead of cutting them.
            meta = QLabel("<br>".join(details[:2]) if compact else separator.join(details))
            if compact:
                meta.setToolTip(separator.join(details))
            meta.setObjectName("Muted")
            meta.setTextFormat(Qt.TextFormat.RichText)
            meta.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            texts.addWidget(meta)
        layout.addLayout(texts, 1)

        if task.priority_name and (task.priority_weight or 0) > 0 and not compact:
            badge = QLabel(task.priority_name)
            badge.setObjectName("Badge")
            badge.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        if task.status not in CLOSED and not compact:
            layout.addWidget(button("", lambda: self._emit("focus"), "play", tooltip="Iniciar foco"))
        self.menu_button = button("", self._open_menu, "more", tooltip="Mais ações")
        layout.addWidget(self.menu_button)

    @classmethod
    def look_of(cls, task: Task, compact: bool = False, show_category: bool = True) -> tuple:
        """Everything a card shows. A card whose look did not change does not have to be built again."""
        colors = (theme.color("text"), theme.color("muted"))
        shown = (task.title, task.status, task.priority_name, task.priority_weight, compact)
        return task.id, cls._details(task, show_category), shown, colors

    @staticmethod
    def _details(task: Task, show_category: bool) -> list[str]:
        parts = []
        if show_category and task.category_name:
            dot = f'<span style="color:{QColor(task.category_color).name() if _COLOR.fullmatch(task.category_color or "") else theme.color("muted")}">●</span>'
            parts.append(f"{dot} {escape(task.category_name)}")
        due = task.due_datetime or task.end_datetime
        if task.status == "done" and task.completed_at:
            parts.append(f"concluída {format_moment(task.completed_at)}")
        elif due:
            text = format_due(task)
            late = task.status not in CLOSED and (moment := to_local(due)) and moment < local_now()
            parts.append(f'<span style="color:{theme.color("danger")}">atrasada: {text}</span>' if late else text)
        if task.status == "in_progress":
            parts.append("em andamento")
        elif task.status == "paused":
            parts.append("pausada")
        if task.subtask_count:
            parts.append(f"{task.completed_subtask_count}/{task.subtask_count} subtarefas")
        if task.recurrence_rule:
            parts.append(RECURRENCE_LABELS.get(task.recurrence_rule, "repete").lower())
        if task.linked_book_title:
            parts.append(escape(task.linked_book_title[:40]))
        return parts

    def _check_clicked(self, done: bool) -> None:
        if not done:
            celebrate(self.check)
        self._emit("reopen" if done else "complete")

    def _emit(self, action: str) -> None:
        self.action_requested.emit(action, self.task.id)

    def _open_menu(self) -> None:
        self.menu_requested.emit(
            self.task.id, self.menu_button.mapToGlobal(self.menu_button.rect().bottomLeft())
        )

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        self.menu_requested.emit(self.task.id, event.globalPos())

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
            self._emit("open")
        elif event.key() == Qt.Key.Key_Space:
            self.check.click()
        elif event.key() == Qt.Key.Key_Delete:
            self._emit("delete")
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_start = event.position().toPoint()
            event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if self._drag_start is None or not event.buttons() & Qt.MouseButton.LeftButton:
            return
        if (event.position().toPoint() - self._drag_start).manhattanLength() < 12:
            return
        self._drag_start = None
        mime = QMimeData()
        mime.setData(TASK_MIME, QByteArray(str(self.task.id).encode("ascii")))
        # The window owns the drag, because dropping rebuilds the list and deletes this card.
        drag = QDrag(self.window())
        drag.setMimeData(mime)
        drag.setPixmap(self.grab().scaledToWidth(min(self.width(), 260), Qt.TransformationMode.SmoothTransformation))
        drag.exec(Qt.DropAction.MoveAction)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        clicked = self._drag_start is not None and event.button() == Qt.MouseButton.LeftButton
        self._drag_start = None
        if clicked and self.rect().contains(event.position().toPoint()):
            self._emit("open")


class TaskList:
    """A scrolling column of task cards that only builds the ones it shows."""

    def __init__(self, actions, *, compact: bool = False, batch: int = 25):
        self.actions = actions
        self.compact = compact
        self.batch = batch
        self.limit = batch
        self.groups: list[tuple[str, str, list[Task]]] = []
        self._cards: dict[int, TaskCard] = {}
        self._shown: list = []
        self.empty: Callable[[], object] | None = None
        self.widget, self.layout = scroll_column()
        self.widget.verticalScrollBar().valueChanged.connect(self._scrolled)

    def set_groups(self, groups: list[tuple[str, str, list[Task]]], empty: Callable | None = None) -> None:
        """Each group is (title, tone, tasks). `empty` builds the widget for when there are no tasks."""
        self.groups = [group for group in groups if group[2]]
        self.empty = empty
        self._render()

    def set_tasks(self, tasks: list[Task], empty: Callable | None = None) -> None:
        self.set_groups([("", "", tasks)], empty)

    def _render(self) -> None:
        """Show the groups, keeping every card that is still right. Building cards is what takes time."""
        left = self.limit
        total = sum(len(tasks) for _title, _tone, tasks in self.groups)
        plan: list[tuple] = []
        for title, tone, tasks in self.groups:
            if left <= 0:
                break
            if title:
                plan.append(("title", f"{title}  {len(tasks)}", tone))
            plan += [("card", task, TaskCard.look_of(task, self.compact)) for task in tasks[:left]]
            left -= len(tasks)
        if total > self.limit:
            plan.append(("more", total - self.limit))
        shown = [(item[0], *(item[2] if item[0] == "card" else item[1:])) for item in plan]
        if total and shown == self._shown:
            return
        self._shown = shown

        bar = self.widget.verticalScrollBar()
        position = bar.value()
        with filling(self.layout):
            before, self._cards = self._cards, {}
            for kind, *rest in plan:
                if kind == "card" and (card := before.get(rest[0].id)) and card.look == rest[1]:
                    self._cards[card.task.id] = before.pop(card.task.id)
                    self.layout.removeWidget(card)
            clear_layout(self.layout)
            for kind, *rest in plan:
                if kind == "title":
                    heading = label(rest[0], "GroupTitle", wrap=False)
                    heading.setProperty("tone", rest[1])
                    heading.setContentsMargins(2, 6, 0, 0)
                    self.layout.addWidget(heading)
                elif kind == "card":
                    self.layout.addWidget(self._cards.get(rest[0].id) or self._new_card(rest[0]))
                else:
                    more = button(f"Mostrar mais ({rest[0]})", self._show_more)
                    self.layout.addWidget(more, 0, Qt.AlignmentFlag.AlignCenter)
            if not total and self.empty:
                self.layout.addWidget(self.empty())
            self.layout.addStretch(1)
        self.layout.activate()
        bar.setValue(position)

    def _new_card(self, task: Task) -> TaskCard:
        card = self._cards[task.id] = TaskCard(task, compact=self.compact)
        card.action_requested.connect(self.actions.run)
        card.menu_requested.connect(self.actions.show_menu)
        return card

    def _scrolled(self, value: int) -> None:
        # The next cards come by themselves near the end. The button is for the keyboard.
        bar = self.widget.verticalScrollBar()
        if value and value >= bar.maximum() - 60 and sum(len(tasks) for _title, _tone, tasks in self.groups) > self.limit:
            QTimer.singleShot(0, self.widget, self._show_more)

    def _show_more(self) -> None:
        self.limit += self.batch
        self._render()
