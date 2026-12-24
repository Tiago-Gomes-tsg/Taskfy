from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QSlider, QStyle, QStyleOptionSlider


class SeekSlider(QSlider):
    """Position bar: a click goes straight to that point, and the arrow keys move in small steps."""

    seek_requested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.setRange(0, 0)
        self.setSingleStep(5_000)
        self.setPageStep(15_000)
        self.actionTriggered.connect(lambda _action: self.seek_requested.emit(self.sliderPosition()))

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            style, control = self.style(), QStyle.ComplexControl.CC_Slider
            groove = style.subControlRect(control, option, QStyle.SubControl.SC_SliderGroove, self)
            handle = style.subControlRect(control, option, QStyle.SubControl.SC_SliderHandle, self)
            if not handle.contains(event.position().toPoint()):
                self.setSliderPosition(
                    QStyle.sliderValueFromPosition(
                        self.minimum(),
                        self.maximum(),
                        int(event.position().x()) - groove.x() - handle.width() // 2,
                        groove.width() - handle.width(),
                    )
                )
                self.triggerAction(QSlider.SliderAction.SliderMove)
        # The handle is under the pointer now, so the same press can go on as a drag.
        super().mousePressEvent(event)
