"""Shows, over every window, that OBS is recording. Whoever started it: the page, a routine or another device."""

from __future__ import annotations

import sys

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton

from taskfy.core.errors import TaskfyError
from taskfy.ui.utils.worker import run_in_background

OPEN_MS = 2000
CLOSED_MS = 6000  # Asking a closed OBS takes a second of a thread.
EXCLUDE_FROM_CAPTURE = 0x11
STYLE = """
QFrame#RecordingSign { background: #7f1020; border: 2px solid #ff5a6e; border-radius: 12px; }
QFrame#RecordingSign QLabel { color: #ffffff; font-weight: 600; }
QFrame#RecordingSign QPushButton { color: #ffffff; background: transparent; border: 1px solid #ffb3bd;
    border-radius: 7px; padding: 4px 12px; }
QFrame#RecordingSign QPushButton:hover, QFrame#RecordingSign QPushButton:focus { background: #a81c30; }
"""


def clock(seconds: int) -> str:
    hours, rest = divmod(max(0, seconds), 3600)
    return (f"{hours}:" if hours else "") + f"{rest // 60:02}:{rest % 60:02}"


class RecordingSign(QFrame):
    """The person sees it on the screen, and it stays out of the video."""

    def __init__(self):
        flags = Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
        super().__init__(None, flags | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setObjectName("RecordingSign")
        self.setWindowTitle("Taskfy: OBS gravando")
        self.setStyleSheet(STYLE)
        self.text = QLabel()
        self.stop = QPushButton("Parar")
        self.stop.setAccessibleName("Parar a gravação do OBS")
        line = QHBoxLayout(self)
        line.setContentsMargins(14, 8, 10, 8)
        line.setSpacing(12)
        line.addWidget(self.text)
        line.addWidget(self.stop)

    def tell(self, seconds: int, paused: bool) -> None:
        self.text.setText(f"●  OBS {'pausado' if paused else 'gravando'}  {clock(seconds)}")
        if self.isVisible():
            return
        self.adjustSize()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.top() + 10)
        self.show()
        if sys.platform == "win32" and QGuiApplication.platformName() == "windows":
            import ctypes

            ctypes.windll.user32.SetWindowDisplayAffinity(ctypes.c_void_p(int(self.winId())), EXCLUDE_FROM_CAPTURE)


class RecordingWatch(QObject):
    """Asks OBS, in a thread, whether it is recording."""

    changed = Signal()
    failed = Signal(str)

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.recording = False
        self.sign = RecordingSign()
        self.sign.stop.clicked.connect(self.stop)
        self._asking = False
        self._missed = 0
        self._timer = QTimer(self)
        self._timer.setInterval(OPEN_MS)
        self._timer.timeout.connect(self.look)
        self._timer.start()

    def look(self) -> None:
        if self._asking:
            return
        if not self.service.configured():
            self._show(None)
            return
        self._asking = True
        run_in_background(self, self._ask, self._answered, lambda _error: self._answered(None))

    def _ask(self) -> dict | None:
        try:
            return self.service.recording()
        except TaskfyError:
            return None

    def _answered(self, state: dict | None) -> None:
        self._asking = False
        self._missed = 0 if state else self._missed + 1
        if self.recording and self._missed == 1:
            return  # A slow OBS may still be recording. The sign only leaves when it does not answer twice.
        self._timer.setInterval(OPEN_MS if state else CLOSED_MS)
        self._show(state)

    def _show(self, state: dict | None) -> None:
        now = bool(state and state["recording"])
        if now:
            self.sign.tell(state["seconds"], state["paused"])
        else:
            self.sign.hide()
        if now != self.recording:
            self.recording = now
            self.changed.emit()

    def stop(self) -> None:
        self.sign.stop.setEnabled(False)

        def ended(error: str = "") -> None:
            self.sign.stop.setEnabled(True)
            if error:
                self.failed.emit(error)
            self.look()

        run_in_background(self, lambda: self.service.record(False), lambda _done: ended(), ended)

    def close(self) -> None:
        self._timer.stop()
        self.sign.close()
        self.sign.deleteLater()
