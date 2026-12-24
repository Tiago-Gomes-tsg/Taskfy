"""The eye that stands for the AI agents: a hologram made of characters that blinks and looks around."""

from __future__ import annotations

import random
import time

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QFont, QImage, QPainter
from PySide6.QtWidgets import QFrame, QSizePolicy, QVBoxLayout, QWidget

from taskfy.ui import motion
from taskfy.ui.agent_state import (
    ERROR,
    IDLE,
    LISTENING,
    SPEAKING,
    TEXTS,
    THINKING,
    WAITING,
    AgentState,
)
from taskfy.ui.themes import theme

FRAME_MS = {IDLE: 160, WAITING: 125, ERROR: 125, LISTENING: 66, THINKING: 100, SPEAKING: 66}
QUICK_MS = 40  # While it blinks or looks at something else.
AWAY_MS = 250  # Another program is in front.
BLINK = 0.24
MOUSE_SECONDS = 2.5
CAPTION = 18


class AgentEye(QWidget):
    """Follows an `AgentState`. It rests when nobody can see it, and stays still when animations are off."""

    def __init__(self, state: AgentState, *, line: int = 9, caption: bool = True, parent=None):
        super().__init__(parent)
        self.state = state
        self.line = line  # Height of a character. Smaller ones show more detail.
        self.caption = CAPTION if caption else 0
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setMinimumSize(96, 60)
        self.spent_ms = 0.0
        self._picture: QImage | None = None
        self._glow: QImage | None = None
        self._drawing = None
        self._made_for: tuple | None = None
        self._pose = None
        self._gaze = [0.0, 0.0]
        self._goal = (0.0, 0.0)
        self._look_at = self._blink_at = 0.0
        self._blinking = 0.0
        self._level = 0.0
        self._heard = 0.0  # When the last level arrived.
        self._turned = 0.0
        self._clock = time.perf_counter()
        self._mouse = (QPoint(), 0.0)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        state.changed.connect(self._state_changed)
        state.level_changed.connect(self._set_level)
        self._describe()

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(230, 134 + self.caption)

    def text(self) -> str:
        return TEXTS[self.state.state]

    def _describe(self) -> None:
        self.setAccessibleName(f"Agente: {self.text()}")

    def _state_changed(self) -> None:
        self._describe()
        if self.state.state in (WAITING, LISTENING):
            self._goal, self._look_at = (0.0, 0.0), time.perf_counter() + 2  # It looks at whoever is there.
        if self.isVisible():
            self._wake()

    def _set_level(self, value: float) -> None:
        self._level, self._heard = value, time.perf_counter()

    # When it moves

    def _wake(self) -> None:
        if motion.on():
            self._timer.start(QUICK_MS)
        else:
            self._timer.stop()
            self._render(still=True)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._clock = time.perf_counter()
        self._blink_at = self._clock + random.uniform(1, 3)
        self._wake()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._timer.stop()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._picture = None

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == QEvent.Type.StyleChange:  # Another theme, or the animations were turned on or off.
            self._picture = None
            if self.isVisible():
                self._wake()

    def _tick(self) -> None:
        window = self.window()
        handle = window.windowHandle()
        now = time.perf_counter()
        hidden = window.isMinimized() or (handle and not handle.isExposed()) or self.visibleRegion().isEmpty()
        if hidden or not motion.on():
            self._clock = now
            self._timer.setInterval(1000)
            return
        passed, self._clock = min(0.3, now - self._clock), now
        quick = self._move(now, passed)
        self._render()
        pace = QUICK_MS if quick else FRAME_MS[self.state.state]
        if not window.isActiveWindow():
            pace = max(pace, AWAY_MS)
        # The eye never takes more than a tenth of the time of the interface.
        self._timer.setInterval(int(max(pace, self.spent_ms * 10)))

    def _move(self, now: float, passed: float) -> bool:
        """Blink and look around. Returns whether something quick is happening."""
        state = self.state.state
        place = QCursor.pos()
        if place != self._mouse[0]:
            self._mouse = (place, now)
        if state in (IDLE, SPEAKING, WAITING) and now - self._mouse[1] < MOUSE_SECONDS and self.window().isActiveWindow():
            away = place - self.mapToGlobal(self.rect().center())
            self._goal = (max(-1.0, min(1.0, away.x() / 420)) * 0.62, max(-1.0, min(1.0, -away.y() / 320)) * 0.26)
            self._look_at = now + 1
        elif now > self._look_at:
            center = state in (LISTENING, WAITING) or random.random() < 0.35
            height = random.uniform(0.02, 0.22) if state == THINKING else random.uniform(-0.18, 0.18)
            self._goal = (0.0, 0.0) if center else (random.uniform(-0.6, 0.6), height)
            self._look_at = now + (random.uniform(0.7, 1.6) if state == THINKING else random.uniform(1.6, 4.5))
        part = 1 - 2.718 ** (-passed * 13)
        turning = False
        for axis in (0, 1):
            step = (self._goal[axis] - self._gaze[axis]) * part
            self._gaze[axis] += step
            turning = turning or abs(step) > 0.012
        if now > self._blink_at:
            self._blinking = now
            self._blink_at = now + (0.32 if random.random() < 0.18 else random.uniform(2.6, 6.5))
        return turning or now - self._blinking < BLINK

    def _lid(self) -> float:
        part = (time.perf_counter() - self._blinking) / BLINK
        if not 0 <= part < 1:
            return 1.0
        return abs(part - 0.42) / (0.42 if part < 0.42 else 0.58)

    # How it looks

    def _colors(self, variation):
        from taskfy.ui.holo.ascii import rgb

        def visible(color):  # On a light theme the characters are ink instead of light.
            return color * 0.62 if theme.is_light() else color

        main = rgb(theme.color(variation.role))
        main = main + (rgb("#B79CFF") - main) * variation.shift
        second = rgb(theme.color("secondary" if variation.role != "secondary" else "primary"))
        if self.state.state == ERROR:
            main = second = rgb(theme.color("danger"))
        elif self.state.state == WAITING:
            second = rgb(theme.color("text"))
        return visible(main), visible(second)

    def _render(self, *, still: bool = False) -> None:
        # numpy is only loaded when there is an eye to show.
        from taskfy.ui.holo import ascii, eye

        started = time.perf_counter()
        ratio = self.devicePixelRatioF()
        cell = ascii.cell_of(round(self.line * ratio))
        columns, rows = int(self.width() * ratio) // cell[0], int((self.height() - self.caption) * ratio) // cell[1]
        if columns < 12 or rows < 6:
            return
        # A wide place shows the eye in the middle, without empty characters at the sides.
        columns = min(columns, round(rows * cell[1] / cell[0] * 2.15))
        if self._made_for != (columns, rows, cell):
            self._made_for = (columns, rows, cell)
            self._drawing = eye.EyeDrawing(columns, rows, cell)
        goal = eye.POSES[self.state.state]
        if still or self._pose is None:
            self._pose = goal
        else:
            self._pose = self._pose.toward(goal, 0.22)
        clock = time.perf_counter() % 1000
        if still:
            clock, gaze, lid, level = 1.0, (0.0, 0.0), 1.0, 0.5
        else:
            self._turned = (self._turned + self._pose.spin * min(0.3, self._timer.interval() / 1000)) % 628.3185
            gaze, lid, level = (self._gaze[0], self._gaze[1]), self._lid(), self._voice(clock)
        variation = eye.variation_for(self.state.agent)
        light, signs, warm = self._drawing.draw(self._pose, variation, clock, self._turned, gaze, lid, level)
        if self.state.state == WAITING and not still:
            warm = warm * (0.55 + 0.45 * (int(clock * 1.6) % 2))
        main, second = self._colors(variation)
        ink = main + (second - main) * warm[:, :, None]
        self._picture = ascii.compose(light, ink, cell, signs, haze=0.05)
        self._picture.setDevicePixelRatio(ratio)
        self._glow = ascii.glow(light, ink)
        took = (time.perf_counter() - started) * 1000
        self.spent_ms += (took - self.spent_ms) * 0.2
        self.update()

    def _voice(self, clock: float) -> float:
        """How loud the voice is. Without a real one, a movement that resembles speech."""
        from math import sin

        if time.perf_counter() - self._heard < 0.6:
            return self._level
        if self.state.state == SPEAKING:
            return 0.35 + 0.3 * abs(sin(clock * 5.1)) * abs(sin(clock * 1.7)) + 0.2 * abs(sin(clock * 9.3))
        return 0.12

    def paintEvent(self, _event) -> None:  # noqa: N802
        if self._picture is None:
            self._render(still=not motion.on())
        painter = QPainter(self)
        if self._picture is not None:
            size = self._picture.deviceIndependentSize()
            place = QRectF(
                (self.width() - size.width()) / 2, (self.height() - self.caption - size.height()) / 2, size.width(), size.height()
            )
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.setOpacity(0.10 if theme.is_light() else 0.28)
            painter.drawImage(place, self._glow)
            painter.setOpacity(1)
            painter.drawImage(place.topLeft().toPoint(), self._picture)
        if self.caption:
            font = QFont("Consolas")
            font.setPixelSize(12)
            painter.setFont(font)
            painter.setPen(QColor(theme.color("danger" if self.state.state == ERROR else "text")))
            area = QRectF(0, self.height() - self.caption, self.width(), self.caption)
            painter.drawText(area, Qt.AlignmentFlag.AlignCenter, f"[ {self.text()} ]")


class EyeCorner(QFrame):
    """The eye in the corner of the window, while the agent needs the user and its own page is not open."""

    clicked = Signal()

    def __init__(self, parent: QWidget, state: AgentState, elsewhere):
        super().__init__(parent)
        self.setObjectName("EyeCorner")
        self.setFixedSize(244, 164)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("Abrir o agente")
        self.setAccessibleName("Abrir o agente")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.state = state
        self._elsewhere = elsewhere  # Tells whether the page of the agent is out of sight.
        self.eye = AgentEye(state)
        self.eye.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.addWidget(self.eye)
        parent.installEventFilter(self)
        state.changed.connect(self.review)
        self.hide()

    def review(self) -> None:
        wanted = self.state.state == WAITING or (self.state.source == "voice" and self.state.state != IDLE)
        self.setVisible(wanted and self._elsewhere())
        if self.isVisible():
            self._place()
            self.raise_()

    def _place(self) -> None:
        area = self.parentWidget().rect()
        self.move(area.width() - self.width() - 20, area.height() - self.height() - 20)

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self._place()
        return False

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.clicked.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        else:
            super().keyPressEvent(event)
