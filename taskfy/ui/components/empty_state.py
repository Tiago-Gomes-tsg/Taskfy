from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget


class EmptyState(QWidget):
    action_requested = Signal()

    def __init__(self, title: str, description: str, action_text: str = "", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.addStretch(1)

        title_label = QLabel(title)
        title_label.setObjectName("PageTitle")
        title_label.setWordWrap(True)
        layout.addWidget(title_label)

        description_label = QLabel(description)
        description_label.setObjectName("Muted")
        description_label.setWordWrap(True)
        layout.addWidget(description_label)

        if action_text:
            button = QPushButton(action_text)
            button.setObjectName("PrimaryButton")
            button.clicked.connect(self.action_requested.emit)
            layout.addWidget(button)

        layout.addStretch(2)
