from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QPainterPath, QRegion
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QWidget

from taskfy.ui.motion import on, tween


class Toast(QFrame):
    """Short message at the bottom of the window, with an optional action such as 'Desfazer'."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("Toast")
        self._callback: Callable[[], object] | None = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(16, 9, 10, 9)
        self.text = QLabel()
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        self.action = QPushButton()
        self.action.clicked.connect(self._run)
        layout.addWidget(self.text)
        layout.addWidget(self.action)
        self._over_program = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)
        parent.installEventFilter(self)
        self.hide()

    def show_message(
        self, message: str, action: str = "", callback: Callable[[], object] | None = None
    ) -> None:
        limit = max(200, self.parentWidget().width() - 260)
        metrics = self.text.fontMetrics()
        self.text.setText(metrics.elidedText(message, Qt.TextElideMode.ElideMiddle, limit))
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self._callback = callback
        appearing = self.isHidden()
        self.show()
        self._place()
        if appearing and on():
            self._rising(0.0)
            tween(self, 200, self._rising)
        self.raise_()
        self._timer.start(7000 if action else 3500)

    def over_program(self) -> None:
        """From now on, appear also over a program of the Oficina, which Windows draws above the pages."""
        self._over_program = True
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return False

    def _rising(self, value: float) -> None:
        # The place is worked out at each step, because the message or the window may change meanwhile.
        self._place(round(26 * (1 - value)))

    def _place(self, below: int = 0) -> None:
        self.adjustSize()
        area = self.parentWidget().rect()
        self.move((area.width() - self.width()) // 2, area.height() - self.height() - 22 + below)
        if self._over_program:
            shape = QPainterPath()
            shape.addRoundedRect(self.rect(), 12, 12)
            self.setMask(QRegion(shape.toFillPolygon().toPolygon()))

    def _run(self) -> None:
        self.hide()
        if self._callback:
            self._callback()
