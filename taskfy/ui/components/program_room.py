from __future__ import annotations

import subprocess
from time import monotonic

from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from taskfy.integrations.system import guest
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.widgets import label

SEARCH_MS, WATCH_MS = 15, 250
LONG_WAIT = 25  # seconds
GOODBYE = 3.0  # seconds


class _Floor(QWidget):
    """The native window that holds the program."""

    pressed = Signal()

    def __init__(self):
        super().__init__()
        self.setAttribute(Qt.WidgetAttribute.WA_DontCreateNativeAncestors)
        self.setAttribute(Qt.WidgetAttribute.WA_NativeWindow)

    def nativeEvent(self, kind, message):  # noqa: N802
        if guest.AVAILABLE and guest.was_pressed(int(message)):
            self.pressed.emit()
        return super().nativeEvent(kind, message)


class ProgramRoom(QWidget):
    """Shows a program that is running inside Taskfy, in place of a window of its own."""

    arrived = Signal()
    left = Signal(bool)  # whether it had appeared

    def __init__(self, name: str, parent=None):
        super().__init__(parent)
        self.name = name
        self.process: subprocess.Popen | None = None
        self.wanted = True  # Someone may give up before the program starts.
        self.handle = 0
        self._appeared = self._closed = False
        self._started = monotonic()
        self._shell: QWidget | None = None
        self._icons: tuple[int, int] | None = None
        self.notice = label(f"Abrindo o {name}...")
        self.notice.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.floor = _Floor()
        self.floor.hide()
        self.floor.pressed.connect(self.take_keyboard)
        self.floor.installEventFilter(self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.notice, 1)
        layout.addWidget(self.floor, 1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._watch)

    def receive(self, process: subprocess.Popen | None) -> None:
        """The program started. Its window comes in as soon as it exists."""
        if process is None:
            self._leave()
            return
        self.process = process
        self._started = monotonic()
        self._icons = guest.icons(int(self.window().winId()))
        self.timer.start(SEARCH_MS)

    def ask_to_close(self) -> None:
        if self.handle:
            guest.ask_to_close(self.handle)
            self.take_keyboard()
        else:  # It has not opened yet, so there is nothing to lose.
            self.wanted = False
            if self.process:
                self.process.terminate()

    def take_keyboard(self) -> None:
        if self.handle and self.floor.isVisible() and self.window().isActiveWindow():
            guest.focus(self.handle)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        kind = event.type()
        if watched is self.floor and kind == QEvent.Type.Resize:
            self._fit()
        elif watched is self._shell and kind in (QEvent.Type.ChildAdded, QEvent.Type.ChildRemoved):
            QTimer.singleShot(0, self, self._make_way)
        elif watched is self.window() and kind == QEvent.Type.WindowActivate:
            QTimer.singleShot(0, self, self.take_keyboard)
        return False

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        window = self.window()
        if self._shell is None and hasattr(window, "centralWidget") and window.centralWidget():
            self._shell = window.centralWidget()
            self._shell.installEventFilter(self)
            window.installEventFilter(self)
        QTimer.singleShot(0, self, self._make_way)

    def _watch(self) -> None:
        if self._icons and monotonic() - self._started < LONG_WAIT:
            guest.keep_icons(int(self.window().winId()), self._icons)
        if self.process.poll() is not None:
            self._leave()
        elif self.handle and guest.alive(self.handle):
            if guest.keep_in(self.handle):
                self._fit()
            if self._has_way() == self.floor.isHidden():
                self._make_way()
        elif handle := guest.find(self.process.pid):
            self.handle = handle
            guest.bring_in(handle, int(self.floor.winId()), *self._size())
            self.timer.setInterval(WATCH_MS)
            self._make_way()
            if not self._appeared:
                self._appeared = True
                self.arrived.emit()
        else:
            self.handle = 0
            self.timer.setInterval(SEARCH_MS)
            if monotonic() - self._started > LONG_WAIT:
                self.notice.setText(f"O {self.name} está demorando para abrir. Pode esperar ou fechar.")

    def _leave(self) -> None:
        self.timer.stop()
        self.handle = 0
        if not self._closed:
            self._closed = True
            self.left.emit(self._appeared)

    def _has_way(self) -> bool:
        above = self._shell.children() if self._shell else []
        above = [item for item in above if isinstance(item, ModalOverlay) or getattr(item, "covers_programs", False)]
        return bool(self.handle) and not any(item.isVisible() for item in above)

    def _make_way(self) -> None:
        """The program is drawn over everything of Taskfy, so it steps aside while a dialog or the game is open."""
        free = self._has_way()
        if self.handle:
            self.notice.setText("")
        self.notice.setVisible(not free)
        self.floor.setVisible(free)
        if free:
            self._fit()
            self.take_keyboard()

    def _size(self) -> tuple[int, int]:
        scale = self.devicePixelRatioF()
        return max(1, round(self.width() * scale)), max(1, round(self.height() * scale))

    def _fit(self) -> None:
        if self.handle:
            guest.fit(self.handle, *self._size())


def say_goodbye(rooms: list[ProgramRoom]) -> None:
    """Taskfy is closing. Programs with nothing to save close too, and the others go on in their own window."""
    for room in rooms:
        room.timer.stop()
        room.wanted = False
        if room.handle:
            guest.send_out(room.handle)
            guest.ask_to_close(room.handle)
        elif room.process and room.process.poll() is None:
            room.process.terminate()
    limit = monotonic() + GOODBYE
    for room in (room for room in rooms if room.process):
        try:
            room.process.wait(max(0.0, limit - monotonic()))
        except subprocess.TimeoutExpired:
            if room.handle:
                guest.show(room.handle)
    for room in rooms:
        room.handle, room.process = 0, None  # Taskfy has nothing more to do with them.
