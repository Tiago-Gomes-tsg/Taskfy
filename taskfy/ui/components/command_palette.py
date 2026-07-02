from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QLineEdit, QPushButton, QVBoxLayout


class CommandPalette(QFrame):
    command_requested = Signal(str)

    def __init__(self, actions: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.actions = actions
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Digite um comando")
        self.search.textChanged.connect(self._filter)
        layout.addWidget(self.search)
        self.buttons: list[QPushButton] = []
        for key, label in self.actions:
            button = QPushButton(label)
            button.setProperty("buttonRole", "toolbar")
            button.clicked.connect(lambda checked=False, k=key: self.command_requested.emit(k))
            layout.addWidget(button)
            self.buttons.append(button)

    def _filter(self, text: str) -> None:
        term = text.strip().lower()
        for button, (_key, label) in zip(self.buttons, self.actions, strict=True):
            button.setVisible(term in label.lower())
