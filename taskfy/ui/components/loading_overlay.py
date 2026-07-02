from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QProgressBar, QVBoxLayout

from taskfy.ui.components.modal_overlay import ModalOverlay


class LoadingOverlay(ModalOverlay):
    def __init__(self, parent, message: str = "Carregando..."):
        self.message = message
        super().__init__(self._content(), parent)

    def _content(self):
        from PySide6.QtWidgets import QFrame

        panel = QFrame()
        panel.setObjectName("LoadingPanel")
        panel.setMinimumWidth(360)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(12)
        label = QLabel(self.message)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 18px; font-weight: 700; background: transparent;")
        progress = QProgressBar()
        progress.setRange(0, 0)
        layout.addWidget(label)
        layout.addWidget(progress)
        return panel
