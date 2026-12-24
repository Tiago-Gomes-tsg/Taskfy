from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QVBoxLayout, QWidget

from taskfy.ui.components.widgets import button, label
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme

ICON = "holoIcon"  # The property of a page with the name of its icon.


class Projection(QWidget):
    """The icon of the page as a hologram, over the light that projects it. Only in the hologram theme."""

    LINE = 8

    def __init__(self, parent=None):
        super().__init__(parent)
        self._shown: tuple | None = None
        self._picture = None
        self.setFixedHeight(self.sizeHint().height())

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(170, 128 if theme.is_hologram() else 0)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.setFixedHeight(self.sizeHint().height())

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:
            self.setFixedHeight(self.sizeHint().height())

    def _name(self) -> str:
        above = self.parentWidget()
        while above:
            if name := above.property(ICON):
                return name
            above = above.parentWidget()
        return "app_icon"

    def _render(self, ratio: float):
        import numpy as np

        from taskfy.ui.holo import ascii

        cell = ascii.cell_of(round(self.LINE * ratio))
        columns, rows = int(170 * ratio) // cell[0], int(128 * ratio) // cell[1]
        body = rows - 4
        light = np.zeros((rows, columns), np.float32)
        light[:body] = ascii.trace(icon(self._name()), columns, body, cell) * 0.85
        # The light opens from the projector below to the picture.
        x = np.abs(np.arange(columns) - (columns - 1) / 2) / columns
        for index in range(4):
            light[body + index] = np.where(x < 0.36 - index * 0.07, 0.42 + index * 0.12, 0)
        ink = np.empty((rows, columns, 3), np.float32)
        ink[:] = ascii.rgb(theme.color("primary"))
        ink[body:] = ascii.rgb(theme.color("secondary"))
        picture = ascii.compose(light, ink, cell, haze=0.12)
        picture.setDevicePixelRatio(ratio)
        return picture

    def paintEvent(self, _event) -> None:  # noqa: N802
        if not theme.is_hologram():
            return
        shown = (theme.color("primary"), self.devicePixelRatioF())
        if shown != self._shown:
            self._shown, self._picture = shown, self._render(shown[1])
        size = self._picture.deviceIndependentSize()
        QPainter(self).drawImage(round((self.width() - size.width()) / 2), 0, self._picture)


class EmptyState(QWidget):
    action_requested = Signal()

    def __init__(self, title: str, description: str, action_text: str = "", *, projection: bool = True, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 44, 20, 44)
        layout.setSpacing(8)
        if projection:
            layout.addWidget(Projection())
        self.title, self.description = label(title, "SectionTitle"), label(description)
        for widget in (self.title, self.description):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(widget)
        if action_text:
            action = button(action_text, self.action_requested.emit, primary=True)
            layout.addSpacing(6)
            layout.addWidget(action, 0, Qt.AlignmentFlag.AlignCenter)
        layout.addStretch(1)  # The texts stay together when the page gives this the whole height.
