from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QLineEdit, QPushButton, QWidget

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import normalize_hex_color
from taskfy.ui.themes import theme

PALETTE_COLORS = {
    "#FF79A8": "Rosa",
    "#EFA1B5": "Rosa claro",
    "#FF8F70": "Coral",
    "#FFC170": "Dourado",
    "#F7E06E": "Amarelo",
    "#55D48B": "Verde",
    "#9BE7C2": "Verde claro",
    "#7FD7FF": "Azul",
    "#7C8CFF": "Anil",
    "#D7A4FF": "Lilás",
    "#B9A9BE": "Cinza",
    "#FFFFFF": "Branco",
}


class ColorPalette(QWidget):
    """Swatches plus a field for any other #RRGGBB colour."""

    color_changed = Signal(str)

    def __init__(self, initial: str = "#FF79A8", parent=None):
        super().__init__(parent)
        self.current_color = normalize_hex_color(initial, "#FF79A8")
        self.buttons: dict[str, QPushButton] = {}
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        grid = QGridLayout()
        grid.setSpacing(5)
        for index, (color, name) in enumerate(PALETTE_COLORS.items()):
            button = QPushButton()
            button.setFixedSize(28, 28)
            button.setToolTip(name)
            button.setAccessibleName(name)
            button.clicked.connect(lambda _checked=False, value=color: self.set_color(value, emit=True))
            self.buttons[color] = button
            grid.addWidget(button, index // 6, index % 6)
        self.code = QLineEdit(self.current_color)
        self.code.setMaxLength(7)
        self.code.setAccessibleName("Código da cor")
        self.code.textEdited.connect(lambda text: self.set_color(text, emit=True, typed=True))
        root.addLayout(grid)
        root.addWidget(self.code, 1)
        self.set_color(self.current_color)

    def set_color(self, color: str, *, emit: bool = False, typed: bool = False) -> None:
        try:
            self.current_color = normalize_hex_color(color, "#FF79A8")
        except ValidationError:
            return
        if not typed:
            self.code.setText(self.current_color)
        for value, button in self.buttons.items():
            chosen = value.upper() == self.current_color.upper()
            border = f"3px solid {theme.color('text')}" if chosen else f"2px solid {theme.color('border')}"
            button.setStyleSheet(
                f"background: {value}; border: {border}; border-radius: 9px; padding: 0; min-height: 0;"
            )
        if emit:
            self.color_changed.emit(self.current_color)
