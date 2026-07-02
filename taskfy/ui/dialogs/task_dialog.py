from __future__ import annotations

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateTimeEdit,
    QFormLayout,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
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
from taskfy.ui.utils.file_picker import pick_task_image


class TaskDialog(QWidget):
    accepted = Signal()
    rejected = Signal()

    def __init__(self, services, task: Task | None = None, parent=None):
        super().__init__(parent)
        self.services = services
        self.task = task
        self.image_path: str | None = task.image_path if task else None
        self.setWindowTitle("Editar tarefa" if task else "Nova tarefa")
        self.setMinimumWidth(560)
        self._build()
        if task:
            self._fill(task)

    def accept(self) -> None:
        self.accepted.emit()

    def reject(self) -> None:
        self.rejected.emit()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(14)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(11)

        self.title_input = QLineEdit()
        self.title_input.setMaxLength(MAX_TASK_TITLE_LENGTH)
        self.description_input = QTextEdit()
        self.description_input.setMinimumHeight(90)
        self.description_input.textChanged.connect(
            lambda: self._limit_text(self.description_input, MAX_TASK_DESCRIPTION_LENGTH)
        )
        self.category_combo = QComboBox()
        self.priority_combo = QComboBox()
        self.status_combo = QComboBox()
        self.icon_input = QLineEdit("tasks")
        self.icon_input.setMaxLength(MAX_TASK_ICON_LENGTH)
        self.due_enabled = QCheckBox("Usar prazo")
        self.due_input = QDateTimeEdit(QDateTime.currentDateTime())
        self.due_input.setCalendarPopup(True)
        self.estimated_input = QSpinBox()
        self.estimated_input.setRange(0, 24 * 60)
        self.estimated_input.setSuffix(" min")
        self.timer_enabled = QCheckBox("Ativar foco/timer")
        self.recurrence_combo = QComboBox()
        self.notes_input = QTextEdit()
        self.notes_input.setMinimumHeight(70)
        self.notes_input.textChanged.connect(lambda: self._limit_text(self.notes_input, MAX_TASK_NOTES_LENGTH))
        self.sync_google = QCheckBox("Sincronizar com Google Calendar")
        self.sync_google.setEnabled(self.services.google_auth.is_connected())
        self.sync_google.setVisible(self.services.google_auth.is_connected())

        self.category_combo.addItem("Sem categoria", None)
        for category in self.services.category_service.list_categories():
            self.category_combo.addItem(category.name, category.id)
        self.priority_combo.addItem("Sem prioridade", None)
        for priority in self.services.priority_service.list_priorities():
            self.priority_combo.addItem(priority.name, priority.id)
        for status in TaskStatus:
            self.status_combo.addItem(status.label, status.value)
        for recurrence in ["Nenhuma", "Diária", "Semanal", "Mensal", "Personalizada"]:
            self.recurrence_combo.addItem(recurrence, "" if recurrence == "Nenhuma" else recurrence.lower())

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

        self.ai_button = QPushButton("Sugerir com IA")
        self.ai_button.setIcon(icon("ai"))
        self.ai_button.setEnabled(self.services.gemini.has_key())
        self.ai_button.setVisible(self.services.gemini.has_key())
        self.ai_button.clicked.connect(self._suggest_with_ai)

        form.addRow("Título", self.title_input)
        form.addRow("Descrição", self.description_input)
        form.addRow("Categoria", self.category_combo)
        form.addRow("Prioridade", self.priority_combo)
        form.addRow("Status", self.status_combo)
        form.addRow("Ícone", self.icon_input)
        form.addRow("Imagem", image_row)
        form.addRow("", self.due_enabled)
        form.addRow("Prazo", self.due_input)
        form.addRow("Estimativa", self.estimated_input)
        form.addRow("", self.timer_enabled)
        form.addRow("Repetição", self.recurrence_combo)
        form.addRow("Notas", self.notes_input)
        form.addRow("", self.sync_google)
        form.addRow("", self.ai_button)
        layout.addLayout(form)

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
        layout.addLayout(buttons)

    def _fill(self, task: Task) -> None:
        self.title_input.setText(task.title)
        self.description_input.setPlainText(task.description)
        self._set_combo_data(self.category_combo, task.category_id)
        self._set_combo_data(self.priority_combo, task.priority_id)
        self._set_combo_data(self.status_combo, task.status)
        self.icon_input.setText(task.icon_name or "tasks")
        self.due_enabled.setChecked(bool(task.due_datetime))
        if task.due_datetime:
            self.due_input.setDateTime(QDateTime.fromString(task.due_datetime, "yyyy-MM-ddTHH:mm:sszzz"))
        self.estimated_input.setValue(task.estimated_minutes or 0)
        self.timer_enabled.setChecked(task.timer_enabled)
        self._set_combo_data(self.recurrence_combo, task.recurrence_rule or "")
        self.notes_input.setPlainText(task.notes)
        self.sync_google.setChecked(task.sync_enabled)

    def _set_combo_data(self, combo: QComboBox, value) -> None:
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return

    def _suggest_with_ai(self) -> None:
        # The dialog only improves draft text. Applying suggestions still requires the user to save.
        draft = self.title_input.text().strip() or self.description_input.toPlainText().strip()
        if draft:
            self.description_input.append(
                "\n\nSugestão IA: quebre esta tarefa em passos pequenos e defina um prazo realista."
            )

    def choose_image(self) -> None:
        path = pick_task_image(self)
        if path:
            self.image_input.setText(str(path))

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
            "sync_enabled": self.sync_google.isChecked() and self.services.google_auth.is_connected(),
            "sync_status": "pending"
            if self.sync_google.isChecked() and self.services.google_auth.is_connected()
            else "local_only",
        }
