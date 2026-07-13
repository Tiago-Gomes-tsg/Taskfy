from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


class ConfirmDialog(QWidget):
    confirmed = Signal()
    cancelled = Signal()

    def __init__(
        self,
        title: str,
        message: str,
        *,
        confirm_text: str = "Confirmar",
        cancel_text: str = "Cancelar",
        destructive: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setMinimumWidth(420)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        title_label = QLabel(title)
        title_label.setObjectName("DialogTitle")
        title_label.setWordWrap(True)
        root.addWidget(title_label)

        message_label = QLabel(message)
        message_label.setObjectName("Muted")
        message_label.setWordWrap(True)
        root.addWidget(message_label)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton(cancel_text)
        cancel.clicked.connect(self.cancelled.emit)
        confirm = QPushButton(confirm_text)
        if destructive:
            confirm.setProperty("buttonRole", "danger")
        else:
            confirm.setObjectName("PrimaryButton")
        confirm.clicked.connect(self.confirmed.emit)
        actions.addWidget(cancel)
        actions.addWidget(confirm)
        root.addLayout(actions)
