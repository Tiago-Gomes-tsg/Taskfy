from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPropertyAnimation, QSize, Qt
from PySide6.QtWidgets import QPushButton


class ButtonMotionFilter(QObject):
    enabled = True

    def eventFilter(self, obj, event) -> bool:  # noqa: N802
        if not self.enabled or not isinstance(obj, QPushButton):
            return False
        if event.type() == QEvent.Type.Enter:
            self._animate_icon(obj, QSize(24, 24))
        elif event.type() == QEvent.Type.Leave:
            self._animate_icon(obj, QSize(20, 20))
        elif event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._animate_icon(obj, QSize(18, 18), duration=70)
        elif event.type() == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            self._animate_icon(obj, QSize(24, 24), duration=90)
        return False

    def _animate_icon(self, button: QPushButton, end: QSize, duration: int = 140) -> None:
        if button.icon().isNull():
            return
        animation = QPropertyAnimation(button, b"iconSize", button)
        animation.setStartValue(button.iconSize())
        animation.setEndValue(end)
        animation.setDuration(duration)
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
