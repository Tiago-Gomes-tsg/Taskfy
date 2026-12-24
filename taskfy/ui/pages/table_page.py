from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.enums import TaskStatus
from taskfy.core.time_utils import format_absolute, format_duration
from taskfy.ui.components.widgets import button, label, row, run_busy

HEADERS = ["Título", "Status", "Prioridade", "Categoria", "Prazo", "Estimado", "Foco", "Criada em", "Concluída em"]


class _Cell(QTableWidgetItem):
    """Shows readable text and sorts by the value behind it."""

    def __init__(self, text: str, key, task_id: int):
        super().__init__(text)
        self.key = key
        self.setData(Qt.ItemDataRole.UserRole, task_id)
        self.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)

    def __lt__(self, other) -> bool:
        return self.key < other.key


class TableView(QWidget):
    def __init__(self, services, actions, parent=None):
        super().__init__(parent)
        self.services = services
        self.actions = actions
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(9)
        self.count = label(wrap=False)
        root.addLayout(
            row(
                self.count,
                1,
                label("Exportar todas:", wrap=False),
                button("CSV", lambda: self._export("csv"), "download"),
                button("JSON", lambda: self._export("json"), "download"),
                button("Relatório", lambda: self._export("txt"), "download"),
            )
        )
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(36)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._menu)
        self.table.itemActivated.connect(
            lambda item: self.actions.run("open", item.data(Qt.ItemDataRole.UserRole))
        )
        header = self.table.horizontalHeader()
        header.setDefaultSectionSize(118)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setMinimumSectionSize(60)
        for column, width in ((1, 116), (2, 112), (3, 96), (4, 134), (5, 84), (6, 64), (7, 134), (8, 134)):
            self.table.setColumnWidth(column, width)
        header.setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.table.setSortingEnabled(True)
        root.addWidget(self.table, 1)

    def set_tasks(self, tasks) -> None:
        self.count.setText(f"{len(tasks)} tarefa" if len(tasks) == 1 else f"{len(tasks)} tarefas")
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(tasks))
        order = [status.value for status in TaskStatus]
        for index, task in enumerate(tasks):
            due = task.due_datetime or task.end_datetime or ""
            minutes, focus = task.estimated_minutes or 0, task.actual_minutes or 0
            cells = [
                (task.title, task.title.casefold()),
                (TaskStatus(task.status).label, order.index(task.status)),
                (task.priority_name or "", task.priority_weight or 0),
                (task.category_name or "", (task.category_name or "").casefold()),
                (format_absolute(due), due),
                (format_duration(minutes * 60) if minutes else "", minutes),
                (format_duration(focus * 60) if focus else "", focus),
                (format_absolute(task.created_at), task.created_at),
                (format_absolute(task.completed_at), task.completed_at or ""),
            ]
            for column, (text, key) in enumerate(cells):
                self.table.setItem(index, column, _Cell(text, key, task.id))
        self.table.setSortingEnabled(True)

    def _menu(self, position) -> None:
        if item := self.table.itemAt(position):
            self.actions.show_menu(
                item.data(Qt.ItemDataRole.UserRole), self.table.viewport().mapToGlobal(position)
            )

    def _export(self, kind: str) -> None:
        folder = self.services.config.data_dir / "exports"
        output = folder / f"taskfy-{datetime.now():%Y%m%d-%H%M%S}.{kind}"
        service = self.services.export_service
        export = {
            "csv": service.export_csv,
            "json": service.export_json,
            "txt": service.export_simple_report,
        }[kind]

        def done(path: object) -> None:
            self.window().toast(
                f"Arquivo criado: {path.name}",
                "Abrir pasta",
                lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))),
            )

        run_busy(self, "Exportando tarefas...", lambda: export(output), done, "Falha ao exportar.")
