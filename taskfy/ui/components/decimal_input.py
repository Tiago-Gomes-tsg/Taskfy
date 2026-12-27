from __future__ import annotations

from PySide6.QtCore import QLocale
from PySide6.QtWidgets import QDoubleSpinBox


class DecimalInput(QDoubleSpinBox):
    """A number as it is written in Brazil. Accepts a comma or a point."""

    def __init__(self, most: float, value: float = 0, step: float = 1, unit: str = "", *, optional: bool = False):
        """With `optional`, the field is empty instead of showing a zero."""
        super().__init__()
        self.setLocale(QLocale(QLocale.Language.Portuguese, QLocale.Country.Brazil))
        self.setRange(0, most)
        self.setSingleStep(step)
        self.setSuffix(f" {unit}" if unit else "")
        if optional:
            self.setSpecialValueText(" ")
        self.setValue(value)

    def validate(self, text: str, position: int):
        return super().validate(text.replace(".", ","), position)

    def textFromValue(self, value: float) -> str:  # noqa: N802
        return f"{value:.2f}".rstrip("0").rstrip(".").replace(".", ",")

    def wheelEvent(self, event) -> None:  # noqa: N802
        event.ignore()  # The wheel scrolls the page and must not change a number on the way.
