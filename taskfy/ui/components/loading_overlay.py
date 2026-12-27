from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QProgressBar, QVBoxLayout

from taskfy.ui.components.modal_overlay import ModalOverlay


class LoadingOverlay(ModalOverlay):
    dismissible = False

    def __init__(self, parent, message: str = "Carregando..."):
        panel = QFrame()
        panel.setObjectName("LoadingPanel")
        panel.setMinimumWidth(340)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(24, 20, 24, 22)
        layout.setSpacing(12)
        text = QLabel(message)
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setObjectName("SectionTitle")
        text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        progress = QProgressBar()
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        layout.addWidget(text)
        layout.addWidget(progress)
        super().__init__(panel, parent)
