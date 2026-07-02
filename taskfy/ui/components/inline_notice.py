from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QLabel


class InlineNotice(QLabel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("InlineNotice")
        self.setWordWrap(True)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, message: str, timeout_ms: int = 4500) -> None:
        self.setText(message)
        self.show()
        if timeout_ms:
            self._timer.start(timeout_ms)
