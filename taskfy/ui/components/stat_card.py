from __future__ import annotations

from PySide6.QtWidgets import QVBoxLayout

from taskfy.ui.components.widgets import ElidedLabel, Panel, label


class StatCard(Panel):
    def __init__(self, title: str, value: str = "0", subtitle: str = "", parent=None):
        super().__init__(parent=parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(15, 10, 15, 12)
        layout.setSpacing(2)
        self.value_label = ElidedLabel(value, "StatValue")
        self.subtitle_label = ElidedLabel(subtitle, "StatSubtitle")
        layout.addWidget(label(title, "StatTitle", wrap=False))
        layout.addWidget(self.value_label)
        layout.addWidget(self.subtitle_label)
        layout.addStretch(1)

    def set_values(self, value: str, subtitle: str = "") -> None:
        self.value_label.setText(value)
        self.subtitle_label.setText(subtitle)
