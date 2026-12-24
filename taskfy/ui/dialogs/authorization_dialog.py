from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QVBoxLayout, QWidget

from taskfy.core.cyber.lessons import RULES
from taskfy.core.cyber.targets import BASES, INTERNET, PLACES, Authorization
from taskfy.ui.components.widgets import button, label, row


class AuthorizationDialog(QWidget):
    """Shows exactly what will be tested and asks the person to answer for it."""

    cancelled = Signal()
    accepted = Signal(object)

    def __init__(self, name: str, address: str, place: str, action: str, parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedWidth(500)
        self.address = address
        self.needs_note = place == INTERNET
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(10)
        root.addWidget(label("Você pode testar este alvo?", "DialogTitle"))
        shown = name if name == address else f"{name} ({address})"
        root.addWidget(label(f"{shown}\n{PLACES[place]}. {action}", ""))
        root.addWidget(label(RULES))
        root.addWidget(label("Por que você pode testar", "GroupTitle"))
        self.basis = QComboBox()
        self.basis.setAccessibleName("Por que você pode testar")
        for key, text in BASES.items():
            self.basis.addItem(text, key)
        root.addWidget(self.basis)
        text = "Quem autorizou, ou qual laboratório é" + ("" if self.needs_note else " (opcional)")
        root.addWidget(label(text, "GroupTitle"))
        self.note = QLineEdit()
        self.note.setMaxLength(200)
        self.note.setAccessibleName(text)
        root.addWidget(self.note)
        self.confirm = QCheckBox("Confirmo que posso testar este alvo")
        root.addWidget(self.confirm)
        self.start = button("Começar", self._accept, "play", primary=True)
        root.addLayout(row(1, button("Cancelar", self.cancelled.emit), self.start))
        self.confirm.toggled.connect(self._update)
        self.note.textChanged.connect(self._update)
        self._update()
        self.initial_focus = self.basis

    def _update(self) -> None:
        noted = not self.needs_note or len(self.note.text().strip()) >= 3
        self.start.setEnabled(self.confirm.isChecked() and noted)

    def _accept(self) -> None:
        self.accepted.emit(Authorization(self.basis.currentData(), self.address, self.note.text(), True))
