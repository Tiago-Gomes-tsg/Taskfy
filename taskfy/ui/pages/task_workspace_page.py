from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QComboBox, QLineEdit, QStackedWidget, QWidget

from taskfy.core.enums import TaskStatus
from taskfy.core.file_validation import MAX_TASK_TITLE_LENGTH
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.quick_add import QuickAdd
from taskfy.ui.components.task_card import TaskList
from taskfy.ui.components.widgets import (
    button,
    check_tab,
    page_layout,
    row,
    tab_bar,
)
from taskfy.ui.pages.kanban_page import KanbanView
from taskfy.ui.pages.table_page import TableView

MODES = [("list", "Lista", "list"), ("kanban", "Kanban", "kanban"), ("table", "Tabela", "table")]
OPEN = "open"
SORT_SETTING = "tasks.sort"
SORTS = [
    ("due", "Horário"),
    ("priority_smart", "Prioridade inteligente"),
    ("priority", "Nível de prioridade"),
    ("title", "Ordem alfabética"),
    ("created", "Criação recente"),
    ("created_oldest", "Criação antiga"),
    ("updated", "Atualização"),
]


class TaskWorkspacePage(QWidget):
    """All tasks, as a list, a board or a table. The search and filters apply to the three."""

    def __init__(self, services, actions, parent=None):
        super().__init__(parent)
        self.services = services
        self.actions = actions
        self.mode = "list"
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self._show_tasks)
        self._build()

    def _build(self) -> None:
        self.mode_buttons = tab_bar(MODES, self.set_mode)
        new_task = button("Nova tarefa", self.actions.create, "plus", primary=True, tooltip="Nova tarefa (Ctrl+N)")
        root = page_layout(self, "Tarefas", *self.mode_buttons.values(), new_task)
        self.quick_add = QuickAdd(self.services, self.actions)
        root.addWidget(self.quick_add)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Buscar no título, na descrição e nas notas")
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setMaxLength(MAX_TASK_TITLE_LENGTH)
        self.search_input.textChanged.connect(lambda _text: self._debounce.start())
        self.status_filter = QComboBox()
        self.status_filter.addItem("Em aberto", OPEN)
        self.status_filter.addItem("Todos os status", None)
        for status in TaskStatus:
            self.status_filter.addItem(status.label, status.value)
        self.category_filter = QComboBox()
        self.category_filter.setMaximumWidth(190)
        self.sort_filter = QComboBox()
        self.sort_filter.setAccessibleName("Ordem")
        for value, text in SORTS:
            self.sort_filter.addItem(text, value)
        self.sort_filter.setCurrentIndex(max(0, self.sort_filter.findData(self.services.settings_service.get(SORT_SETTING))))
        self.sort_filter.activated.connect(
            lambda _index: self.services.settings_service.set(SORT_SETTING, self.sort_filter.currentData())
        )
        for combo in (self.status_filter, self.category_filter, self.sort_filter):
            combo.currentIndexChanged.connect(lambda _index: self._show_tasks())
        filters = row(self.search_input, self.status_filter, self.category_filter, self.sort_filter)
        filters.setStretch(0, 1)
        root.addLayout(filters)

        self.list = TaskList(self.actions)
        self.kanban = KanbanView(self.actions)
        self.table = TableView(self.services, self.actions)
        self.stack = QStackedWidget()
        for view in (self.list.widget, self.kanban, self.table):
            self.stack.addWidget(view)
        root.addWidget(self.stack, 1)
        self.mode_buttons["list"].setChecked(True)

    def set_mode(self, key: str) -> None:
        self.mode = key
        self.stack.setCurrentIndex([mode[0] for mode in MODES].index(key))
        check_tab(self.mode_buttons, key)
        # The board has one column per status, and the table sorts by clicking its headers.
        self.status_filter.setVisible(key != "kanban")
        self.sort_filter.setVisible(key != "table")
        self._show_tasks()

    def refresh(self) -> None:
        current = self.category_filter.currentData()
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("Todas as categorias", None)
        for category in self.services.category_service.list_categories():
            self.category_filter.addItem(category.name, category.id)
        self.category_filter.setCurrentIndex(max(0, self.category_filter.findData(current)))
        self.category_filter.blockSignals(False)
        self._show_tasks()

    def _show_tasks(self) -> None:
        status = self.status_filter.currentData() if self.mode != "kanban" else None
        tasks = self.services.task_service.list_tasks(
            search=self.search_input.text().strip() or None,
            status=None if status == OPEN else status,
            category_id=self.category_filter.currentData(),
            sort_by=self.sort_filter.currentData(),
        )
        if status == OPEN:
            tasks = [task for task in tasks if task.status not in {"done", "archived"}]
        if self.mode == "list":
            self.list.set_tasks(tasks, self._empty)
        elif self.mode == "kanban":
            self.kanban.set_tasks(tasks)
        else:
            self.table.set_tasks(tasks)

    def _empty(self) -> EmptyState:
        if self.search_input.text().strip() or self.category_filter.currentData():
            return EmptyState("Nenhuma tarefa encontrada", "Mude a busca ou os filtros para ver outras tarefas.")
        empty = EmptyState("Sem tarefas por aqui", "Crie uma tarefa para organizar o seu dia.", "Nova tarefa")
        empty.action_requested.connect(self.actions.create)
        return empty
