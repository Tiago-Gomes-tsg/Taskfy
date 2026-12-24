from __future__ import annotations

from datetime import date

from PySide6.QtCore import QDate, QTime, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QFormLayout,
    QFrame,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QTextEdit,
    QTimeEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.enums import TaskStatus
from taskfy.core.errors import TaskfyError
from taskfy.core.file_validation import (
    MAX_FILE_PATH_LENGTH,
    MAX_TASK_DESCRIPTION_LENGTH,
    MAX_TASK_NOTES_LENGTH,
    MAX_TASK_TITLE_LENGTH,
)
from taskfy.core.models.entities import Task
from taskfy.core.recurrence import RECURRENCE_LABELS
from taskfy.core.time_utils import end_of_day, is_whole_day, local_now, to_local
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.widgets import button, label, row, scroll_column
from taskfy.ui.utils.file_picker import pick_book_file, pick_task_image


class TaskDialog(QWidget):
    accepted = Signal()
    rejected = Signal()

    def __init__(self, services, task: Task | None = None, *, day: date | None = None, parent=None):
        super().__init__(parent)
        self.services = services
        self.task = task
        self._leaving = False
        self.setObjectName("InlineModal")
        self.setMinimumSize(660, 500)
        self.setMaximumHeight(700)
        self._build()
        if task:
            self._fill(task)
        elif day:
            self.due_enabled.setChecked(True)
            self.due_date.setDate(QDate(day.year, day.month, day.day))
        self._sync_due_enabled()
        self._initial = self.payload()
        self.initial_focus = self.title_input
        QShortcut(QKeySequence("Ctrl+Return"), self).activated.connect(self.accept)

    def accept(self) -> None:
        self.accepted.emit()

    def reject(self) -> None:
        if not self._leaving and self.payload() != self._initial:
            self._leaving = True
            self.cancel_button.setText("Descartar alterações")
            self.show_error("Há alterações não salvas. Cancele de novo para descartar.")
            return
        self.rejected.emit()

    def show_error(self, message: str) -> None:
        self.notice.show_message(message, timeout_ms=0)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 18)
        root.setSpacing(11)
        root.addWidget(label("Editar tarefa" if self.task else "Nova tarefa", "DialogTitle"))
        self.notice = InlineNotice()
        root.addWidget(self.notice)
        scroll, content = scroll_column()
        content.setSpacing(11)
        root.addWidget(scroll, 1)
        self._build_main(content)
        self._build_schedule(content)
        self._build_details(content)
        content.addStretch(1)

        self.cancel_button = button("Cancelar", self.reject)
        save = button("Salvar", self.accept, "check", primary=True, tooltip="Salvar (Ctrl+Enter)")
        root.addLayout(row(1, self.cancel_button, save))

    def _build_main(self, content: QVBoxLayout) -> None:
        self.title_input = QLineEdit()
        self.title_input.setMaxLength(MAX_TASK_TITLE_LENGTH)
        self.title_input.setPlaceholderText("Ex.: Revisar capítulo 3")
        self.title_input.returnPressed.connect(self.accept)
        self.description_input = self._text(70, "Detalhes da tarefa", MAX_TASK_DESCRIPTION_LENGTH)
        self.subtasks_input = self._text(78, "Uma subtarefa por linha", 20_000)
        self.category_combo = QComboBox()
        self.category_combo.addItem("Sem categoria", None)
        for category in self.services.category_service.list_categories():
            self.category_combo.addItem(category.name, category.id)
        self.priority_combo = QComboBox()
        self.priority_combo.addItem("Nenhuma", None)
        for priority in self.services.priority_service.list_priorities():
            self.priority_combo.addItem(priority.name, priority.id)
        self.status_combo = QComboBox()
        for status in TaskStatus:
            self.status_combo.addItem(status.label, status.value)

        form = self._section(content, "Essencial")
        if not self.task:
            self.template_combo = QComboBox()
            self.template_combo.addItem("Nenhum", None)
            for template in self.services.task_template_service.list_templates():
                self.template_combo.addItem(template.name, template.id)
            self.template_combo.currentIndexChanged.connect(lambda _index: self._apply_template())
            form.addRow("Modelo", self.template_combo)
        form.addRow("Título", self.title_input)
        form.addRow("Descrição", self.description_input)
        form.addRow("Subtarefas", self.subtasks_input)
        form.addRow("Categoria", self.category_combo)
        form.addRow("Prioridade", self.priority_combo)
        form.addRow("Status", self.status_combo)

    def _build_schedule(self, content: QVBoxLayout) -> None:
        self.due_enabled = QCheckBox("Tem prazo")
        self.due_date = QDateEdit(QDate.currentDate())
        self.due_date.setCalendarPopup(True)
        self.due_date.setDisplayFormat("dd/MM/yyyy")
        self.time_enabled = QCheckBox("às")
        self.due_time = QTimeEdit(QTime(18, 0))
        self.due_time.setDisplayFormat("HH:mm")
        self.due_time.setButtonSymbols(QTimeEdit.ButtonSymbols.NoButtons)
        for option in (self.due_enabled, self.time_enabled):
            option.toggled.connect(lambda _checked: self._sync_due_enabled())
        self.estimated_input = QSpinBox()
        self.estimated_input.setRange(0, 24 * 60)
        self.estimated_input.setSingleStep(5)
        self.estimated_input.setSuffix(" min")
        self.estimated_input.setSpecialValueText("Sem estimativa")
        self.recurrence_combo = QComboBox()
        self.recurrence_combo.addItem("Não repete", None)
        for value, text in RECURRENCE_LABELS.items():
            self.recurrence_combo.addItem(text, value)

        form = self._section(content, "Prazo e foco")
        form.addRow("Prazo", row(self.due_enabled, self.due_date, self.time_enabled, self.due_time, 1))
        form.addRow("Repetição", self.recurrence_combo)
        form.addRow("Estimativa", self.estimated_input)

    def _build_details(self, content: QVBoxLayout) -> None:
        self.notes_input = self._text(70, "Anotações livres", MAX_TASK_NOTES_LENGTH)
        self.image_input = QLineEdit()
        self.image_input.setPlaceholderText("Nenhuma imagem")
        self.image_input.setMaxLength(MAX_FILE_PATH_LENGTH)
        image_row = row(self.image_input, button("Escolher", self.choose_image, "image"))
        image_row.setStretch(0, 1)
        self.book_combo = QComboBox()
        self.book_combo.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.book_combo.addItem("Nenhum documento", None)
        for book in self.services.book_service.list_books():
            self.book_combo.addItem(f"{book.title} ({book.kind.upper()})", book.id)
        book_row = row(self.book_combo, button("Importar", self.import_book, "book"))
        book_row.setStretch(0, 1)
        self.sync_google = QCheckBox("Sincronizar com o Google Calendar")

        form = self._section(content, "Mais detalhes")
        form.addRow("Notas", self.notes_input)
        form.addRow("Imagem", image_row)
        form.addRow("Documento", book_row)
        form.addRow("", self.sync_google)
        form.setRowVisible(self.sync_google, self.services.google_auth.is_connected())

    def _section(self, content: QVBoxLayout, title: str) -> QFormLayout:
        section = QFrame()
        section.setObjectName("DialogSection")
        layout = QVBoxLayout(section)
        layout.setContentsMargins(15, 11, 15, 14)
        layout.setSpacing(9)
        layout.addWidget(label(title, "SectionTitle"))
        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(8)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        layout.addLayout(form)
        content.addWidget(section)
        return form

    def _text(self, height: int, placeholder: str, limit: int) -> QTextEdit:
        edit = QTextEdit()
        edit.setAcceptRichText(False)
        edit.setTabChangesFocus(True)
        edit.setFixedHeight(height)
        edit.setPlaceholderText(placeholder)
        edit.textChanged.connect(lambda: self._limit_text(edit, limit))
        return edit

    def _limit_text(self, edit: QTextEdit, limit: int) -> None:
        extra = len(edit.toPlainText()) - limit
        if extra <= 0:
            return
        cursor = edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        cursor.movePosition(cursor.MoveOperation.Left, cursor.MoveMode.KeepAnchor, extra)
        cursor.removeSelectedText()

    def _fill(self, task: Task) -> None:
        self.title_input.setText(task.title)
        self.description_input.setPlainText(task.description)
        self.subtasks_input.setPlainText(
            "\n".join(item.title for item in self.services.task_service.list_subtasks(task.id))
        )
        self._select(self.category_combo, task.category_id)
        self._select(self.priority_combo, task.priority_id)
        self._select(self.status_combo, task.status)
        due = to_local(task.due_datetime or task.end_datetime)
        self.due_enabled.setChecked(bool(due))
        if due:
            self.due_date.setDate(QDate(due.year, due.month, due.day))
            self.time_enabled.setChecked(not is_whole_day(due))
            if not is_whole_day(due):
                self.due_time.setTime(QTime(due.hour, due.minute))
        self.estimated_input.setValue(task.estimated_minutes or 0)
        if task.recurrence_rule and self.recurrence_combo.findData(task.recurrence_rule) < 0:
            # A rule from an older version stays selectable instead of being erased on save.
            self.recurrence_combo.addItem(task.recurrence_rule.capitalize(), task.recurrence_rule)
        self._select(self.recurrence_combo, task.recurrence_rule)
        self.notes_input.setPlainText(task.notes)
        self.image_input.setText(task.image_path or "")
        self._select(self.book_combo, task.linked_book_id)
        self.sync_google.setChecked(task.sync_enabled)

    def _select(self, combo: QComboBox, value) -> None:
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return

    def _sync_due_enabled(self) -> None:
        enabled = self.due_enabled.isChecked()
        self.due_date.setEnabled(enabled)
        self.time_enabled.setEnabled(enabled)
        self.due_time.setEnabled(enabled and self.time_enabled.isChecked())

    def _apply_template(self) -> None:
        template_id = self.template_combo.currentData()
        template = self.services.task_template_service.get(template_id) if template_id else None
        if not template:
            return
        self.title_input.setText(template.title)
        self.description_input.setPlainText(template.description)
        self.estimated_input.setValue(template.estimated_minutes or 0)
        self._select(self.category_combo, template.category_id)
        self._select(self.priority_combo, template.priority_id)

    def choose_image(self) -> None:
        if path := pick_task_image(self):
            self.image_input.setText(str(path))

    def import_book(self) -> None:
        path = pick_book_file(self)
        if not path:
            return
        try:
            book = self.services.book_service.import_book(path)
        except (TaskfyError, OSError) as exc:
            self.show_error(str(exc))
            return
        if self.book_combo.findData(book.id) < 0:
            self.book_combo.addItem(f"{book.title} ({book.kind.upper()})", book.id)
        self._select(self.book_combo, book.id)

    def _due(self) -> str | None:
        if not self.due_enabled.isChecked():
            return None
        due = end_of_day(self.due_date.date().toPython())
        if self.time_enabled.isChecked():
            time = self.due_time.time()
            due = due.replace(tzinfo=None, hour=time.hour(), minute=time.minute()).astimezone()
        return due.isoformat(timespec="seconds")

    def payload(self) -> dict:
        due = self._due()
        rule = self.recurrence_combo.currentData()
        if rule and not due:
            due = end_of_day(local_now().date()).isoformat(timespec="seconds")
        sync = self.sync_google.isChecked() and self.services.google_auth.is_connected()
        return {
            "title": self.title_input.text(),
            "description": self.description_input.toPlainText(),
            "category_id": self.category_combo.currentData(),
            "priority_id": self.priority_combo.currentData(),
            "status": self.status_combo.currentData(),
            "image_path": self.image_input.text().strip() or None,
            "due_type": "datetime" if due else "none",
            "due_datetime": due,
            "end_datetime": None,
            "estimated_minutes": self.estimated_input.value() or None,
            "recurrence_rule": rule,
            "notes": self.notes_input.toPlainText(),
            "subtasks": self.subtasks_input.toPlainText().splitlines(),
            "book_id": self.book_combo.currentData(),
            "sync_enabled": sync,
            "sync_status": "pending" if sync else "local_only",
        }
