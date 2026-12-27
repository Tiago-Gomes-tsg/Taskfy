from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from taskfy.ui.motion import Button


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
        self.setFixedWidth(440)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 20)
        root.setSpacing(12)
        for text, name in ((title, "DialogTitle"), (message, "Muted")):
            line = QLabel(text)
            line.setObjectName(name)
            line.setTextFormat(Qt.TextFormat.PlainText)
            line.setWordWrap(True)
            root.addWidget(line)
        self.extra = QVBoxLayout()
        root.addLayout(self.extra)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = Button(cancel_text)
        cancel.clicked.connect(self.cancelled.emit)
        self.accept_button = accept = Button(confirm_text)
        if destructive:
            accept.setProperty("buttonRole", "danger")
        else:
            accept.setObjectName("PrimaryButton")
        accept.clicked.connect(self.confirmed.emit)
        actions.addWidget(cancel)
        actions.addWidget(accept)
        root.addLayout(actions)
        # The safe choice has the focus, so a stray Space or Enter deletes nothing.
        self.initial_focus = cancel
