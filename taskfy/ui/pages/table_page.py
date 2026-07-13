from __future__ import annotations

from datetime import datetime
from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class TablePage(QWidget):
    data_changed = Signal()
    detail_requested = Signal(int)

    HEADERS = [
        "Título",
        "Status",
        "Prioridade",
        "Categoria",
        "Criada em",
        "Prazo inicial",
        "Prazo final",
        "Estimado",
        "Real",
        "Concluída em",
        "Google Calendar",
    ]

    def __init__(self, services, *, embedded: bool = False, parent=None):
        super().__init__(parent)
        self.services = services
        self.embedded = embedded
        self.thread_pool = QThreadPool.globalInstance()
        self.loading = None
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0) if self.embedded else root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        header = QHBoxLayout()
        if not self.embedded:
            title = QLabel("Tabela")
            title.setObjectName("PageTitle")
            header.addWidget(title, 1)
        else:
            header.addStretch(1)
        for text, callback in [
            ("CSV", self.export_csv),
            ("JSON", self.export_json),
            ("Relatorio", self.export_report),
        ]:
            button = QPushButton(text)
            button.setProperty("buttonRole", "toolbar")
            button.setIcon(icon("download"))
            button.clicked.connect(callback)
            header.addWidget(button)
        root.addLayout(header)

        self.notice = InlineNotice()
        root.addWidget(self.notice)

        self.table = QTableWidget(0, len(self.HEADERS))
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setSortingEnabled(True)
        self.table.cellDoubleClicked.connect(self.open_row_detail)
        root.addWidget(self.table, 1)

    def refresh(self) -> None:
        self.table.setSortingEnabled(False)
        tasks = self.services.task_service.list_tasks(sort_by="updated")
        self.table.setRowCount(len(tasks))
        for row, task in enumerate(tasks):
            values = [
                task.title,
                task.status,
                task.priority_name or "",
                task.category_name or "",
                task.created_at,
                task.start_datetime or "",
                task.end_datetime or task.due_datetime or "",
                str(task.estimated_minutes or ""),
                str(task.actual_minutes or 0),
                task.completed_at or "",
                "Sim" if task.google_calendar_event_id else "Não",
            ]
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                if column == 0:
                    item.setData(Qt.ItemDataRole.UserRole, task.id)
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(True)

    def open_row_detail(self, row: int, _column: int) -> None:
        item = self.table.item(row, 0)
        if not item:
            return
        task_id = item.data(Qt.ItemDataRole.UserRole)
        if task_id:
            self.detail_requested.emit(int(task_id))

    def export_csv(self) -> None:
        self._export("csv")

    def export_json(self) -> None:
        self._export("json")

    def export_report(self) -> None:
        self._export("txt")

    def _export(self, kind: str) -> None:
        output = self._default_export_path(kind)
        self.loading = self.window().show_loading("Exportando tarefas...")
        worker = Worker(self._export_to_path, kind, output)
        worker.signals.finished.connect(self._export_done)
        worker.signals.failed.connect(self._export_failed)
        self.thread_pool.start(worker)

    def _default_export_path(self, kind: str) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        return self.services.config.data_dir / "exports" / f"taskfy-{stamp}.{kind}"

    def _export_to_path(self, kind: str, output: Path) -> Path:
        if kind == "csv":
            return self.services.export_service.export_csv(output)
        if kind == "json":
            return self.services.export_service.export_json(output)
        return self.services.export_service.export_simple_report(output)

    def _export_done(self, output: object) -> None:
        self._close_loading()
        self.notice.show_message(f"Arquivo criado em: {output}")

    def _export_failed(self, error: str) -> None:
        self._close_loading()
        self.notice.show_message(error.splitlines()[-1] if error else "Falha ao exportar.")

    def _close_loading(self) -> None:
        if self.loading:
            self.loading.close()
            self.loading = None
