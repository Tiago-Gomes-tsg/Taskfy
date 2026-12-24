from __future__ import annotations

from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

from taskfy.core.quick_add import parse_quick_task
from taskfy.ui.components.widgets import button, label, row


class QuickAdd(QWidget):
    """Creates a task from one sentence, and shows what it understood while the user types."""

    HINT = "Entende datas, horários, repetição, #categoria e !prioridade. Ex.: Pagar luz amanhã 18h #casa"

    def __init__(self, services, actions, parent=None):
        super().__init__(parent)
        self.services = services
        self.actions = actions
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Adicionar tarefa e teclar Enter")
        self.input.setMaxLength(200)
        self.input.setMinimumHeight(30)
        self.input.textChanged.connect(self._preview)
        self.input.returnPressed.connect(self.submit)
        entry = row(self.input, button("Adicionar", self.submit, "plus", primary=True))
        entry.setStretch(0, 1)
        self.preview = label(self.HINT)
        layout.addLayout(entry)
        layout.addWidget(self.preview)

    def _parse(self):
        return parse_quick_task(
            self.input.text(),
            categories=self.services.category_service.list_categories(),
            priorities=self.services.priority_service.list_priorities(),
        )

    def _preview(self, text: str) -> None:
        chips = self._parse().chips if text.strip() else []
        self.preview.setText("Entendi: " + "  ·  ".join(chips) if chips else self.HINT)

    def submit(self) -> None:
        if not self.input.text().strip():
            self.input.setFocus()
            return
        task = self._parse()
        if not task.title:
            self.preview.setText("Falta o título da tarefa.")
            return
        if self.actions.create_from(task.payload()):
            self.input.clear()
