from __future__ import annotations

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.enums import TaskStatus
from taskfy.core.file_validation import (
    MAX_FILE_PATH_LENGTH,
    MAX_TASK_DESCRIPTION_LENGTH,
    MAX_TASK_ICON_LENGTH,
    MAX_TASK_NOTES_LENGTH,
    MAX_TASK_TITLE_LENGTH,
)
from taskfy.core.models.entities import Task
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_book_file, pick_task_image


class TaskDialog(QWidget):
    accepted = Signal()
    rejected = Signal()

    def __init__(self, services, task: Task | None = None, parent=None):
        super().__init__(parent)
        self.services = services
        self.task = task
        self.image_path: str | None = task.image_path if task else None
        self.setObjectName("InlineModal")
        self.setWindowTitle("Editar tarefa" if task else "Nova tarefa")
        self.setMinimumSize(680, 520)
        self.setMaximumHeight(680)
        self._build()
        if task:
            self._fill(task)
        self._sync_due_enabled()

    def accept(self) -> None:
        self.accepted.emit()

    def reject(self) -> None:
        self.rejected.emit()

    def show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(18, 18, 18, 16)
        root.setSpacing(12)

        header = QLabel("Editar tarefa" if self.task else "Nova tarefa")
        header.setObjectName("DialogTitle")
        root.addWidget(header)

        self.error_label = QLabel("")
        self.error_label.setObjectName("InlineNotice")
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(12)
        scroll.setWidget(content)
        root.addWidget(scroll, 1)

        self.template_combo = QComboBox()
        self.template_combo.addItem("Sem template", None)
        for template in self.services.task_template_service.list_templates():
            self.template_combo.addItem(template.name, template.id)
        self.template_combo.currentIndexChanged.connect(lambda _index: self._apply_template())

        self.title_input = QLineEdit()
        self.title_input.setMaxLength(MAX_TASK_TITLE_LENGTH)
        self.title_input.setPlaceholderText("Ex.: Revisar capitulo 3")
        self.description_input = QTextEdit()
        self.description_input.setFixedHeight(86)
        self.description_input.setPlaceholderText("Descricao curta da tarefa")
        self.description_input.textChanged.connect(
            lambda: self._limit_text(self.description_input, MAX_TASK_DESCRIPTION_LENGTH)
        )
        self.subtasks_input = QTextEdit()
        self.subtasks_input.setFixedHeight(78)
        self.subtasks_input.setPlaceholderText("Uma subtarefa por linha")
        self.category_combo = QComboBox()
        self.priority_combo = QComboBox()
        self.status_combo = QComboBox()
        self._load_combo_data()

        main_card, main_form = self._form_section("Essencial")
        main_form.addRow("Template", self.template_combo)
        main_form.addRow("Titulo", self.title_input)
        main_form.addRow("Descricao", self.description_input)
        main_form.addRow("Subtarefas", self.subtasks_input)
        main_form.addRow("Categoria", self.category_combo)
        main_form.addRow("Prioridade", self.priority_combo)
        main_form.addRow("Status", self.status_combo)
        content_layout.addWidget(main_card)

        self.due_enabled = QCheckBox("Usar prazo")
        self.due_enabled.stateChanged.connect(lambda _state: self._sync_due_enabled())
        self.due_input = QDateTimeEdit(QDateTime.currentDateTime())
        self.due_input.setCalendarPopup(True)
        self.estimated_input = QSpinBox()
        self.estimated_input.setRange(0, 24 * 60)
        self.estimated_input.setSuffix(" min")
        self.timer_enabled = QCheckBox("Ativar foco/timer")
        self.recurrence_combo = QComboBox()
        for recurrence in ["Nenhuma", "Diaria", "Semanal", "Mensal", "Personalizada"]:
            self.recurrence_combo.addItem(recurrence, "" if recurrence == "Nenhuma" else recurrence.lower())

        schedule_card, schedule_form = self._form_section("Prazo e foco")
        schedule_form.addRow("", self.due_enabled)
        schedule_form.addRow("Prazo", self.due_input)
        schedule_form.addRow("Estimativa", self.estimated_input)
        schedule_form.addRow("", self.timer_enabled)
        schedule_form.addRow("Repeticao", self.recurrence_combo)
        content_layout.addWidget(schedule_card)

        self.image_input = QLineEdit(self.image_path or "")
        self.image_input.setPlaceholderText("Caminho local da imagem")
        self.image_input.setMaxLength(MAX_FILE_PATH_LENGTH)
        image_row = QHBoxLayout()
        image_button = QPushButton("Escolher imagem")
        image_button.setProperty("buttonRole", "edit")
        image_button.setIcon(icon("image"))
        image_button.clicked.connect(self.choose_image)
        image_row.addWidget(self.image_input, 1)
        image_row.addWidget(image_button)
        self.icon_input = QLineEdit("tasks")
        self.icon_input.setMaxLength(MAX_TASK_ICON_LENGTH)
        self.book_combo = QComboBox()
        self.book_combo.addItem("Nenhum documento vinculado", None)
        for book in self.services.book_service.list_books():
            self.book_combo.addItem(f"{book.title} [{book.kind.upper()}]", book.id)
        book_row = QHBoxLayout()
        import_book = QPushButton("Importar PDF/EPUB")
        import_book.setProperty("buttonRole", "toolbar")
        import_book.setIcon(icon("book"))
        import_book.clicked.connect(self.import_book)
        book_row.addWidget(self.book_combo, 1)
        book_row.addWidget(import_book)
        self.notes_input = QTextEdit()
        self.notes_input.setFixedHeight(76)
        self.notes_input.setPlaceholderText("Notas locais, checklist informal ou contexto")
        self.notes_input.textChanged.connect(lambda: self._limit_text(self.notes_input, MAX_TASK_NOTES_LENGTH))

        details_card, details_form = self._form_section("Detalhes")
        details_form.addRow("Imagem", image_row)
        details_form.addRow("Icone", self.icon_input)
        details_form.addRow("Documento", book_row)
        details_form.addRow("Notas", self.notes_input)
        content_layout.addWidget(details_card)

        self.sync_google = QCheckBox("Sincronizar com Google Calendar")
        self.sync_google.setEnabled(self.services.google_auth.is_connected())
        self.sync_google.setVisible(self.services.google_auth.is_connected())
        self.ai_button = QPushButton("Sugerir com IA")
        self.ai_button.setIcon(icon("ai"))
        self.ai_button.setEnabled(self.services.gemini.has_key())
        self.ai_button.setVisible(self.services.gemini.has_key())
        self.ai_button.clicked.connect(self._suggest_with_ai)
        optional_card, optional_form = self._form_section("Opcionais")
        optional_form.addRow("", self.sync_google)
        optional_form.addRow("", self.ai_button)
        content_layout.addWidget(optional_card)
        content_layout.addStretch(1)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        cancel = QPushButton("Cancelar")
        save = QPushButton("Salvar")
        save.setObjectName("PrimaryButton")
        save.setIcon(icon("check"))
        cancel.setIcon(icon("stop"))
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)
        buttons.addWidget(cancel)
        buttons.addWidget(save)
        root.addLayout(buttons)

    def _form_section(self, title: str) -> tuple[QFrame, QFormLayout]:
        card = QFrame()
        card.setObjectName("DialogSection")
        card.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        title_label = QLabel(title)
        title_label.setObjectName("SectionTitle")
        layout.addWidget(title_label)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        layout.addLayout(form)
        return card, form

    def _load_combo_data(self) -> None:
        self.category_combo.addItem("Sem categoria", None)
        for category in self.services.category_service.list_categories():
            self.category_combo.addItem(category.name, category.id)
        self.priority_combo.addItem("Sem prioridade", None)
        for priority in self.services.priority_service.list_priorities():
            self.priority_combo.addItem(priority.name, priority.id)
        for status in TaskStatus:
            self.status_combo.addItem(status.label, status.value)

    def _fill(self, task: Task) -> None:
        self.title_input.setText(task.title)
        self.description_input.setPlainText(task.description)
        self._set_combo_data(self.category_combo, task.category_id)
        self._set_combo_data(self.priority_combo, task.priority_id)
        self._set_combo_data(self.status_combo, task.status)
        self.icon_input.setText(task.icon_name or "tasks")
        self.due_enabled.setChecked(bool(task.due_datetime))
        if task.due_datetime:
            due = QDateTime.fromString(task.due_datetime, Qt.DateFormat.ISODate)
            if due.isValid():
                self.due_input.setDateTime(due)
        self.estimated_input.setValue(task.estimated_minutes or 0)
        self.timer_enabled.setChecked(task.timer_enabled)
        self._set_combo_data(self.recurrence_combo, task.recurrence_rule or "")
        self.notes_input.setPlainText(task.notes)
        self.subtasks_input.setPlainText(
            "\n".join(subtask.title for subtask in self.services.task_service.list_subtasks(task.id))
        )
        self._set_combo_data(self.book_combo, task.linked_book_id)
        self.sync_google.setChecked(task.sync_enabled)

    def _set_combo_data(self, combo: QComboBox, value) -> None:
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return

    def _sync_due_enabled(self) -> None:
        self.due_input.setEnabled(self.due_enabled.isChecked())

    def _suggest_with_ai(self) -> None:
        draft = self.title_input.text().strip() or self.description_input.toPlainText().strip()
        if draft:
            self.description_input.append(
                "\n\nSugestao IA: quebre esta tarefa em passos pequenos e defina um prazo realista."
            )

    def _apply_template(self) -> None:
        template_id = self.template_combo.currentData()
        if not template_id or self.task:
            return
        template = self.services.task_template_service.get(template_id)
        if not template:
            return
        self.title_input.setText(template.title)
        self.description_input.setPlainText(template.description)
        self.estimated_input.setValue(template.estimated_minutes or 0)
        self._set_combo_data(self.category_combo, template.category_id)
        self._set_combo_data(self.priority_combo, template.priority_id)

    def choose_image(self) -> None:
        path = pick_task_image(self)
        if path:
            self.image_input.setText(str(path))

    def import_book(self) -> None:
        path = pick_book_file(self)
        if not path:
            return
        try:
            book = self.services.book_service.import_book(path)
        except Exception as exc:
            self.show_error(str(exc))
            return
        if self.book_combo.findData(book.id) < 0:
            self.book_combo.addItem(f"{book.title} [{book.kind.upper()}]", book.id)
        self._set_combo_data(self.book_combo, book.id)
        self.show_error(f"Documento vinculado: {book.title}")

    def _limit_text(self, edit: QTextEdit, limit: int) -> None:
        text = edit.toPlainText()
        if len(text) <= limit:
            return
        cursor = edit.textCursor()
        position = min(cursor.position(), limit)
        edit.blockSignals(True)
        edit.setPlainText(text[:limit])
        cursor.setPosition(position)
        edit.setTextCursor(cursor)
        edit.blockSignals(False)

    def payload(self) -> dict:
        due = None
        if self.due_enabled.isChecked():
            due = self.due_input.dateTime().toPython().astimezone().isoformat(timespec="seconds")
        return {
            "title": self.title_input.text(),
            "description": self.description_input.toPlainText(),
            "category_id": self.category_combo.currentData(),
            "priority_id": self.priority_combo.currentData(),
            "status": self.status_combo.currentData(),
            "icon_name": self.icon_input.text().strip() or "tasks",
            "image_path": self.image_input.text().strip() or None,
            "due_type": "datetime" if due else "none",
            "due_datetime": due,
            "estimated_minutes": self.estimated_input.value() or None,
            "timer_enabled": self.timer_enabled.isChecked(),
            "recurrence_rule": self.recurrence_combo.currentData() or None,
            "notes": self.notes_input.toPlainText(),
            "subtasks": self.subtasks_input.toPlainText().splitlines(),
            "book_id": self.book_combo.currentData(),
            "sync_enabled": self.sync_google.isChecked() and self.services.google_auth.is_connected(),
            "sync_status": "pending"
            if self.sync_google.isChecked() and self.services.google_auth.is_connected()
            else "local_only",
        }
