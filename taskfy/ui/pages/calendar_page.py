from __future__ import annotations

from calendar import Calendar
from collections import defaultdict
from datetime import date

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.time_utils import MONTHS, WEEKDAYS, format_day, local_day, local_today
from taskfy.ui.components.task_card import TASK_MIME, TaskList
from taskfy.ui.components.widgets import button, card, label, page_layout, row
from taskfy.ui.themes import theme


class DayCell(QPushButton):
    """A day of the month with its first tasks. Dropping a task on it changes the deadline."""

    task_dropped = Signal(int, object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("DayCell")
        self.setCheckable(True)
        self.setAcceptDrops(True)
        self.setMinimumSize(48, 62)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.day = local_today()
        self.tasks: list = []
        self.in_month = True

    def set_day(self, day: date, tasks: list, in_month: bool) -> None:
        self.day, self.tasks, self.in_month = day, tasks, in_month
        count = f", {len(tasks)} tarefa(s)" if tasks else ""
        self.setAccessibleName(f"{day.day} de {MONTHS[day.month - 1]}{count}")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        today = self.day == local_today()
        if today:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.color("primary")))
            painter.drawEllipse(QRectF(5, 5, 22, 22))
        font = QFont(self.font())
        font.setBold(True)
        painter.setFont(font)
        role = "on_primary" if today else "text" if self.in_month else "disabled"
        painter.setPen(QColor(theme.color(role)))
        painter.drawText(QRectF(5, 5, 22, 22), Qt.AlignmentFlag.AlignCenter, str(self.day.day))

        font.setBold(False)
        font.setPixelSize(11)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        room = max(0, int((self.height() - 34) // 15))
        shown = self.tasks if len(self.tasks) <= room else self.tasks[: max(0, room - 1)]
        for index, task in enumerate(shown):
            top = 30 + index * 15
            closed = task.status in {"done", "archived"}
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.color("line") if closed else task.category_color or theme.color("muted")))
            painter.drawEllipse(QRectF(8, top + 4, 6, 6))
            painter.setPen(QColor(theme.color("muted" if closed or not self.in_month else "text")))
            text = metrics.elidedText(task.title, Qt.TextElideMode.ElideRight, self.width() - 26)
            painter.drawText(QRectF(18, top, self.width() - 24, 14), Qt.AlignmentFlag.AlignVCenter, text)
        if hidden := len(self.tasks) - len(shown):
            painter.setPen(QColor(theme.color("muted")))
            box = QRectF(18, 30 + len(shown) * 15, self.width() - 24, 14)
            painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, f"+{hidden}")

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasFormat(TASK_MIME):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        event.acceptProposedAction()
        self.task_dropped.emit(int(bytes(event.mimeData().data(TASK_MIME)).decode("ascii")), self.day)


class CalendarPage(QWidget):
    navigate_requested = Signal(str)

    def __init__(self, services, actions, parent=None):
        super().__init__(parent)
        self.services = services
        self.actions = actions
        self.selected = local_today()
        self.month = self.selected.replace(day=1)
        self.cells: list[DayCell] = []
        self._build()

    def _build(self) -> None:
        self.month_label = label("", "SectionTitle", wrap=False)
        self.month_label.setMinimumWidth(150)
        self.month_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root = page_layout(
            self,
            "Calendário",
            button("", lambda: self._move(-1), "left", tooltip="Mês anterior"),
            self.month_label,
            button("", lambda: self._move(1), "right", tooltip="Próximo mês"),
            button("Hoje", lambda: self.select(local_today())),
        )
        month, month_layout = card()
        self.grid = grid = QGridLayout()
        grid.setSpacing(3)
        for column, name in enumerate(WEEKDAYS):
            heading = label(name[:3], wrap=False)
            heading.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(heading, 0, column)
            grid.setColumnStretch(column, 1)
        for index in range(42):
            cell = DayCell()
            cell.clicked.connect(lambda _checked=False, c=cell: self.select(c.day))
            cell.task_dropped.connect(self.actions.reschedule)
            self.cells.append(cell)
            grid.addWidget(cell, index // 7 + 1, index % 7)
            grid.setRowStretch(index // 7 + 1, 1)
        month_layout.addLayout(grid)

        side = QFrame()
        side.setMinimumWidth(270)
        side.setMaximumWidth(310)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(0, 0, 0, 0)
        self.day_label = label("", "SectionTitle", wrap=False)
        self.list = TaskList(self.actions, compact=True)
        add = button("", lambda: self.actions.create(self.selected), "plus", tooltip="Nova tarefa neste dia")
        side_layout.addLayout(row(self.day_label, 1, add))
        side_layout.addWidget(self.list.widget, 1)
        self.google_status = label()
        side_layout.addWidget(self.google_status)
        self.google_button = button(
            "Ver a Google Agenda", lambda: self.navigate_requested.emit("google"), "google"
        )
        side_layout.addWidget(self.google_button)

        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(month, 3)
        body.addWidget(side, 2)
        root.addLayout(body, 1)

    def select(self, day: date) -> None:
        self.selected = day
        self.month = day.replace(day=1)
        self.refresh()

    def _move(self, months: int) -> None:
        index = self.month.year * 12 + self.month.month - 1 + months
        self.select(date(index // 12, index % 12 + 1, 1))

    def refresh(self) -> None:
        by_day = defaultdict(list)
        for task in self.services.task_service.list_tasks(sort_by="due"):
            if day := local_day(task.due_datetime or task.end_datetime):
                by_day[day].append(task)
        self.month_label.setText(f"{MONTHS[self.month.month - 1].capitalize()} {self.month.year}")
        days = list(Calendar().itermonthdates(self.month.year, self.month.month))
        for index, cell in enumerate(self.cells):
            cell.setVisible(index < len(days))
            if index < len(days):
                day = days[index]
                cell.set_day(day, by_day[day], day.month == self.month.month)
                cell.setChecked(day == self.selected)
        self.grid.setRowStretch(6, 1 if len(days) > 35 else 0)
        self.grid.setRowStretch(5, 1 if len(days) > 28 else 0)
        self.day_label.setText(format_day(self.selected).capitalize())
        self.list.set_tasks(by_day[self.selected], lambda: label("Nenhuma tarefa com prazo neste dia."))
        connected = self.services.google_auth.can("calendar")
        self.google_status.setText(
            "Use o menu de uma tarefa para enviá-la à Google Agenda." if connected else ""
        )
        self.google_status.setVisible(connected)
        self.google_button.setText("Ver a Google Agenda" if connected else "Conectar a Google Agenda")
