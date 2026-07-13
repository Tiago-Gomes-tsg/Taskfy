from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QThreadPool, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.worker import Worker


class TaskDetailDialog(QWidget):
    closed = Signal()
    data_changed = Signal()
    edit_requested = Signal(int)
    focus_requested = Signal(int)

    def __init__(self, services, task_id: int, parent=None):
        super().__init__(parent)
        self.services = services
        self.task_id = task_id
        self.thread_pool = QThreadPool.globalInstance()
        self.preview_worker = None
        self.book_preview: QTextEdit | None = None
        self.setObjectName("InlineModal")
        self.setMinimumSize(700, 540)
        self.setMaximumHeight(700)
        self._build()
        self.refresh()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(12)

        self.title = QLabel()
        self.title.setObjectName("DialogTitle")
        self.title.setWordWrap(True)
        root.addWidget(self.title)

        self.meta = QLabel()
        self.meta.setObjectName("Muted")
        self.meta.setWordWrap(True)
        root.addWidget(self.meta)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(12)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        buttons = QHBoxLayout()
        self.complete_button = QPushButton()
        self.complete_button.setObjectName("PrimaryButton")
        self.complete_button.clicked.connect(self.toggle_task_completed)
        edit_button = QPushButton("Editar")
        edit_button.setIcon(icon("edit"))
        edit_button.clicked.connect(lambda: self.edit_requested.emit(self.task_id))
        focus_button = QPushButton("Foco")
        focus_button.setIcon(icon("play"))
        focus_button.clicked.connect(lambda: self.focus_requested.emit(self.task_id))
        close_button = QPushButton("Fechar")
        close_button.setIcon(icon("stop"))
        close_button.clicked.connect(self.closed.emit)
        buttons.addWidget(self.complete_button)
        buttons.addWidget(edit_button)
        buttons.addWidget(focus_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        root.addLayout(buttons)

    def refresh(self) -> None:
        task = self.services.task_service.get(self.task_id)
        self.title.setText(task.title)
        self.complete_button.setText("Reabrir tarefa" if task.status == "done" else "Concluir tarefa")
        self.complete_button.setIcon(icon("archive" if task.status == "done" else "check"))
        meta_parts = [
            f"Status: {task.status}",
            f"Categoria: {task.category_name or 'Sem categoria'}",
            f"Prioridade: {task.priority_name or 'Sem prioridade'}",
            f"Prazo: {task.due_datetime or task.end_datetime or 'Sem prazo'}",
        ]
        self.meta.setText("  |  ".join(meta_parts))
        self._clear_content()

        overview, overview_layout = self._section("Resumo")
        description = task.description.strip() or "Sem descricao."
        overview_layout.addWidget(self._wrapped(description))
        if task.notes.strip():
            notes = self._wrapped(f"Notas: {task.notes.strip()}")
            overview_layout.addWidget(notes)
        overview_layout.addWidget(
            self._wrapped(
                f"Google Calendar: {task.sync_status}"
                + (" (evento criado)" if task.google_calendar_event_id else "")
            )
        )
        self.content_layout.addWidget(overview)

        subtasks, subtasks_layout = self._section("Subtarefas")
        items = self.services.task_service.list_subtasks(task.id)
        if not items:
            subtasks_layout.addWidget(self._wrapped("Nenhuma subtarefa criada para esta tarefa."))
        for item in items:
            checkbox = QCheckBox(item.title)
            checkbox.setChecked(item.completed)
            checkbox.stateChanged.connect(
                lambda state, subtask_id=item.id: self.set_subtask_completed(subtask_id, state)
            )
            subtasks_layout.addWidget(checkbox)
        self.content_layout.addWidget(subtasks)

        document, document_layout = self._section("Documento vinculado")
        if not task.linked_book_id:
            document_layout.addWidget(self._wrapped("Nenhum EPUB ou PDF vinculado a esta tarefa."))
        else:
            self._build_book_section(document_layout, task.linked_book_id)
        self.content_layout.addWidget(document)
        self.content_layout.addStretch(1)

    def _build_book_section(self, layout: QVBoxLayout, book_id: int) -> None:
        try:
            book = self.services.book_service.get(book_id)
        except Exception as exc:
            layout.addWidget(self._wrapped(f"Nao foi possivel carregar o documento: {exc}"))
            return
        layout.addWidget(self._wrapped(f"{book.title} [{book.kind.upper()}]"))
        layout.addWidget(self._wrapped(f"Arquivo: {book.file_path}"))
        actions = QHBoxLayout()
        open_button = QPushButton("Abrir arquivo")
        open_button.setIcon(icon("book"))
        open_button.clicked.connect(lambda: self.open_book_file(book.file_path))
        preview_button = QPushButton("Carregar previa")
        preview_button.setProperty("buttonRole", "toolbar")
        preview_button.setIcon(icon("download"))
        preview_button.clicked.connect(lambda: self.load_book_preview(book.id))
        actions.addWidget(open_button)
        actions.addWidget(preview_button)
        actions.addStretch(1)
        layout.addLayout(actions)
        self.book_preview = QTextEdit()
        self.book_preview.setReadOnly(True)
        self.book_preview.setFixedHeight(150)
        self.book_preview.setPlaceholderText("A previa extraida do PDF/EPUB aparece aqui.")
        layout.addWidget(self.book_preview)

    def set_subtask_completed(self, subtask_id: int, state: int) -> None:
        completed = state == Qt.CheckState.Checked.value
        self.services.task_service.set_subtask_completed(subtask_id, completed)
        self.data_changed.emit()
        self.refresh()

    def toggle_task_completed(self) -> None:
        task = self.services.task_service.get(self.task_id)
        if task.status == "done":
            self.services.task_service.reopen_task(self.task_id)
        else:
            self.services.task_service.complete_task(self.task_id)
        self.data_changed.emit()
        self.refresh()

    def open_book_file(self, file_path: str) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(file_path))))

    def load_book_preview(self, book_id: int) -> None:
        if not self.book_preview:
            return
        self.book_preview.setPlainText("Extraindo texto do documento...")
        worker = Worker(self.services.book_service.extract_preview, book_id, 8_000)
        self.preview_worker = worker
        worker.signals.finished.connect(self._preview_loaded)
        worker.signals.failed.connect(self._preview_failed)
        self.thread_pool.start(worker)

    def _preview_loaded(self, text: object) -> None:
        self.preview_worker = None
        if self.book_preview:
            content = str(text).strip()
            self.book_preview.setPlainText(content or "Nenhum texto pesquisavel encontrado.")

    def _preview_failed(self, error: str) -> None:
        self.preview_worker = None
        if self.book_preview:
            self.book_preview.setPlainText(error or "Nao foi possivel extrair texto deste documento.")

    def _section(self, title: str) -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setObjectName("DialogSection")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        label = QLabel(title)
        label.setObjectName("SectionTitle")
        layout.addWidget(label)
        return card, layout

    def _wrapped(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("Muted")
        label.setWordWrap(True)
        return label

    def _clear_content(self) -> None:
        self.book_preview = None
        while self.content_layout.count():
            item = self.content_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()
