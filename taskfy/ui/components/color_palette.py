from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import normalize_hex_color

PALETTE_COLORS = [
    "#FF79A8",
    "#FFC170",
    "#55D48B",
    "#7FD7FF",
    "#D7A4FF",
    "#FF8F70",
    "#F7E06E",
    "#9BE7C2",
    "#FFFFFF",
    "#2A2233",
    "#181218",
    "#EFA1B5",
]


class ColorPalette(QWidget):
    color_changed = Signal(str)

    def __init__(self, initial: str = "#FF79A8", parent=None):
        super().__init__(parent)
        self.current_color = normalize_hex_color(initial, "#FF79A8")
        self.buttons: list[QPushButton] = []
        self._build()
        self.set_color(self.current_color)

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(6)

        self.preview = QLabel(self.current_color)
        self.preview.setObjectName("ColorPreview")
        self.preview.setMinimumHeight(28)
        root.addWidget(self.preview)

        grid = QGridLayout()
        grid.setSpacing(6)
        for index, color in enumerate(PALETTE_COLORS):
            button = QPushButton("")
            button.setFixedSize(28, 28)
            button.setToolTip(color)
            button.clicked.connect(lambda checked=False, value=color: self.set_color(value, emit=True))
            self.buttons.append(button)
            grid.addWidget(button, index // 6, index % 6)
        root.addLayout(grid)

    def set_color(self, color: str, *, emit: bool = False) -> None:
        try:
            self.current_color = normalize_hex_color(color, "#FF79A8")
        except ValidationError:
            return
        self.preview.setText(self.current_color)
        self.preview.setStyleSheet(
            f"background: {self.current_color}; color: #050407; "
            "border: 3px solid #050407; border-radius: 10px; padding: 4px 8px; font-weight: 900;"
        )
        for button in self.buttons:
            color_value = button.toolTip()
            marker = "5px" if color_value == self.current_color else "3px"
            button.setStyleSheet(
                f"background: {color_value}; border: {marker} solid #050407; border-radius: 10px;"
            )
        if emit:
            self.color_changed.emit(self.current_color)
