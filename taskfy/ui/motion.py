"""Short animations that show what just happened.

They must never make anyone wait. What moves is a picture taken once, so that each step only copies pixels
instead of drawing the page again, and the real widgets below already answer to the mouse and the keyboard.
"""

from __future__ import annotations

import ctypes
import math
import random
import sys
from collections import Counter
from time import perf_counter

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtWidgets import QPushButton, QWidget
from shiboken6 import isValid

from taskfy.ui.themes import theme

SETTING = "ui.animations"
PAGE_MS = 170
SCAN_MS = 230  # In the hologram theme a line of light reveals the page.
THEME_MS = 520
DIALOG_MS = 150
PULSE_MS = 320
RESULT_MS = 900
BUSY_AFTER_MS = 120  # Quick work ends before this, and a flash of "loading" would only distract.
SLOW_PICTURE_MS = 90  # A page that takes longer than this to draw, twice, opens without animation.

_state = {"on": True}
_slow: Counter[str] = Counter()  # How many times the picture of each page took too long.


def use(enabled: bool) -> None:
    """Follow the setting of Taskfy and the one of Windows ("Efeitos de animação")."""
    _state["on"] = enabled and _system_allows()


def on() -> bool:
    return _state["on"]


def _system_allows() -> bool:
    if sys.platform != "win32":
        return True
    wanted = ctypes.c_int(1)
    if not ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(wanted), 0):  # SPI_GETCLIENTAREAANIMATION
        return True
    return bool(wanted.value)


def tween(owner: QWidget, milliseconds: int, step, done=None, *, curve=QEasingCurve.Type.OutCubic) -> QVariantAnimation:
    """Call `step` with a number that goes from 0 to 1."""
    animation = QVariantAnimation(owner)
    animation.setDuration(milliseconds)
    animation.setStartValue(0.0)
    animation.setEndValue(1.0)
    animation.setEasingCurve(curve)
    animation.valueChanged.connect(step)
    if done:
        animation.finished.connect(done)
    animation.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return animation


class _Curtain(QWidget):
    """A picture on top of a widget while it moves into place. It lets the mouse through."""

    def __init__(self, parent: QWidget, area: QRect):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.progress = 0.0
        self.setGeometry(area)
        parent.installEventFilter(self)

    def play(self, milliseconds: int) -> None:
        self.show()
        self.raise_()
        tween(self, milliseconds, self._step, self.finish)

    def _step(self, value: float) -> None:
        self.progress = value
        self.update()

    def finish(self) -> None:
        self.hide()
        self.deleteLater()

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize:
            self.finish()  # The picture has the old size.
        return False


class _PageCurtain(_Curtain):
    def __init__(self, page: QWidget):
        super().__init__(page.parentWidget(), page.geometry())
        self.picture = page.grab()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        if theme.is_hologram():
            self._scan(painter)
            return
        painter.fillRect(self.rect(), QColor(theme.color("bg")))
        painter.setOpacity(0.25 + 0.75 * self.progress)
        painter.drawPixmap(QPointF(0, 14 * (1 - self.progress)), self.picture)


    def _scan(self, painter: QPainter) -> None:
        from taskfy.ui.holo.shell import paint_backdrop

        shell = self.window().centralWidget() if hasattr(self.window(), "centralWidget") else self.window()
        paint_backdrop(painter, shell, QRect(self.mapTo(shell, QPoint(0, 0)), self.size()), QPoint(0, 0))
        reach = round(self.height() * self.progress)
        painter.save()
        painter.setClipRect(0, 0, self.width(), reach)
        painter.drawPixmap(0, 0, self.picture)
        painter.restore()
        _scan_line(painter, self.width(), reach, 1 - self.progress**4)


def _scan_line(painter: QPainter, width: int, y: int, strength: float) -> None:
    light = QColor(theme.color("primary"))
    painter.setOpacity(strength)
    painter.fillRect(0, y - 1, width, 2, light)
    for step in range(1, 5):
        light.setAlpha(70 - 14 * step)
        painter.fillRect(0, y - 1 - 5 * step, width, 5, light)
    painter.setOpacity(1)


class _ThemeCurtain(_Curtain):
    """The window as it was, that a line of light turns into the hologram."""

    def __init__(self, shell: QWidget, before: QPixmap):
        self.before, self.after = before, shell.grab()
        super().__init__(shell, shell.rect())

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        reach = round(self.height() * self.progress)
        painter.drawPixmap(0, 0, self.before)
        painter.save()
        painter.setClipRect(0, 0, self.width(), reach)
        painter.drawPixmap(0, 0, self.after)
        painter.restore()
        _scan_line(painter, self.width(), reach, 1 - self.progress**4)


def turn_on(shell: QWidget, before: QPixmap | None) -> None:
    """The hologram theme was chosen. `before` is the picture of the window without it."""
    if before and on() and shell.isVisible():
        _ThemeCurtain(shell, before).play(THEME_MS)


def enter_page(page: QWidget) -> None:
    """The page that has just opened slides up a little."""
    name = type(page).__name__
    if not on() or _slow[name] >= 2 or not page.isVisible():
        return
    for old in page.parentWidget().findChildren(_PageCurtain, options=Qt.FindChildOption.FindDirectChildrenOnly):
        old.finish()
    started = perf_counter()
    curtain = _PageCurtain(page)
    if (perf_counter() - started) * 1000 > SLOW_PICTURE_MS:
        _slow[name] += 1
    curtain.play(SCAN_MS if theme.is_hologram() else PAGE_MS)


class _DialogCurtain(_Curtain):
    def __init__(self, overlay: QWidget, content: QWidget, behind: QPixmap):
        parent = overlay.parentWidget()
        self.behind = behind
        self.panel = content.grab()
        self.place = QPointF(content.mapTo(parent, QPoint(0, 0)))
        super().__init__(parent, overlay.geometry())
        red, green, blue, alpha = _backdrop()
        self.shade = QColor(red, green, blue)
        self.alpha = alpha

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(0, 0, self.behind)
        self.shade.setAlpha(round(self.alpha * self.progress))
        painter.fillRect(self.rect(), self.shade)
        painter.setOpacity(self.progress)
        painter.drawPixmap(self.place + QPointF(0, 22 * (1 - self.progress)), self.panel)


def _backdrop() -> list[int]:
    return [int(part) for part in theme.color("backdrop").removeprefix("rgba(").removesuffix(")").split(",")]


class _Burst(QWidget):
    """Small pieces that fly from a point, for something worth a little party."""

    SIDE = 190

    def __init__(self, parent: QWidget, center: QPoint):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setGeometry(center.x() - self.SIDE // 2, center.y() - self.SIDE // 2, self.SIDE, self.SIDE)
        self.progress = 0.0
        colors = [theme.color(name) for name in ("primary", "accent", "secondary")]
        self.pieces = [
            (angle + random.uniform(-0.15, 0.15), random.uniform(0.55, 1.0), random.uniform(3, 6), colors[index % 3])
            for index, angle in enumerate(math.tau * step / 18 for step in range(18))
        ]
        self.show()
        self.raise_()
        tween(self, 620, self._step, self.deleteLater)

    def _step(self, value: float) -> None:
        self.progress = value
        self.update()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        middle = self.SIDE / 2
        painter.setOpacity(max(0.0, 1 - self.progress**3))
        for angle, reach, size, color in self.pieces:
            distance = 12 + (middle - 20) * reach * self.progress
            x = middle + math.cos(angle) * distance
            y = middle + math.sin(angle) * distance + 16 * self.progress**2
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(x, y), size * (1 - 0.5 * self.progress), size * (1 - 0.5 * self.progress))


def celebrate(widget: QWidget) -> None:
    window = widget.window()
    if on() and widget.isVisible():
        _Burst(window, widget.mapTo(window, widget.rect().center()))


def picture_of(window: QWidget) -> QPixmap | None:
    """What a dialog is about to cover. Taken before the dialog appears."""
    handle = window.window().windowHandle()
    # Reading the pixels of a window that was never on screen ends the program.
    if not on() or not window.isVisible() or not handle or not handle.isExposed():
        return None
    # The pixels already drawn on the window, copied in 3 ms. Drawing everything again took 40.
    store = window.backingStore() if window.isWindow() else None
    drawn = store.paintDevice() if store else None
    if isinstance(drawn, QImage) and not drawn.isNull():
        return QPixmap.fromImage(drawn.copy())
    return window.grab()


def open_dialog(overlay: QWidget, content: QWidget, behind: QPixmap | None) -> None:
    if behind and overlay.isVisible():
        _DialogCurtain(overlay, content, behind).play(DIALOG_MS)


# Buttons

_clicked: list[Button] = []  # The button whose click is being answered.


class Button(QPushButton):
    """A button that shows the click, the work it started and how that ended.

    Work that starts during the click, through `run_in_background`, is noticed without anything else.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._pulse = 1.0
        self._wave: QVariantAnimation | None = None
        self._point = QPointF()
        self._works = 0
        self._phase = 0.0
        self._result: bool | None = None
        self._fading = 1.0
        self._spin: QVariantAnimation | None = None

    def answer(self, callback) -> None:
        """Run the callback of a click."""
        _clicked.append(self)
        try:
            callback()
        finally:
            _clicked.remove(self)

    def busy(self) -> bool:
        return self._works > 0

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self._start_pulse(event.position())
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in {Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter} and not event.isAutoRepeat():
            self._start_pulse(QPointF(self.rect().center()))
        super().keyPressEvent(event)

    def _start_pulse(self, point: QPointF) -> None:
        if not on() or not self.isEnabled():
            return
        self._point = point
        if self._wave and isValid(self._wave):
            self._wave.stop()

        def step(value: float) -> None:
            self._pulse = value
            self.update()

        step(0.0)
        self._wave = tween(self, PULSE_MS, step)

    def work_started(self) -> None:
        self._works += 1
        if self._works == 1:
            self._result = None
            self._spin = QVariantAnimation(self)
            self._spin.setDuration(1100)
            self._spin.setStartValue(0.0)
            self._spin.setEndValue(1.0)
            self._spin.setLoopCount(-1)
            self._spin.valueChanged.connect(self._turn)
            started = perf_counter()
            self._waited = lambda: (perf_counter() - started) * 1000 > BUSY_AFTER_MS
            self._spin.start()

    def _turn(self, value: float) -> None:
        self._phase = value
        if self._waited():
            self.update()

    def work_ended(self, good: bool) -> None:
        self._works -= 1
        if self._works:
            return
        shown = self._waited()
        self._spin.stop()
        self._spin.deleteLater()
        self._spin = None
        self.update()
        if shown or not good:
            self._show_result(good)

    def _show_result(self, good: bool) -> None:
        self._result = good

        def step(value: float) -> None:
            self._fading = value
            self.update()

        def done() -> None:
            self._result = None
            self.update()

        tween(self, RESULT_MS, step, done, curve=QEasingCurve.Type.InQuad)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        turning = self._works and self._waited()
        if self._pulse >= 1 and not turning and self._result is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        inside = QRectF(self.rect()).adjusted(2, 2, -2, -4)
        ink = QColor(self.palette().color(self.foregroundRole()))
        if self._pulse < 1:
            shape = QPainterPath()
            shape.addRoundedRect(inside, 8, 8)
            painter.save()
            painter.setClipPath(shape)
            wave = QColor(ink)
            wave.setAlpha(round(70 * (1 - self._pulse)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(wave)
            reach = math.hypot(self.width(), self.height()) * (0.15 + 0.85 * self._pulse)
            painter.drawEllipse(self._point, reach, reach)
            painter.restore()
        line = QRectF(inside.left() + 7, inside.bottom() - 4, inside.width() - 14, 3)
        if turning:
            faint = QColor(ink)
            faint.setAlpha(50)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(faint)
            painter.drawRoundedRect(line, 1.5, 1.5)
            painter.setBrush(ink)
            width = line.width() * 0.38
            left = line.left() + (line.width() - width) * (0.5 - 0.5 * math.cos(math.tau * self._phase))
            painter.drawRoundedRect(QRectF(left, line.top(), width, 3), 1.5, 1.5)
        elif self._result is not None:
            self._draw_result(painter)

    def _draw_result(self, painter: QPainter) -> None:
        """A tick or a cross in the corner, in colours that also differ without colour vision."""
        side = min(16.0, self.height() - 6.0)
        box = QRectF(self.width() - side - 2, 1, side, side)
        painter.setOpacity(1 - self._fading)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#2E7D4F" if self._result else "#B3261E"))
        painter.drawEllipse(box)
        pen = QPen(QColor("#FFFFFF"), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        middle, reach = box.center(), side * 0.2
        if self._result:
            knee = middle + QPointF(-reach * 0.3, reach * 0.8)
            painter.drawLine(middle + QPointF(-reach * 1.1, 0), knee)
            painter.drawLine(knee, middle + QPointF(reach * 1.2, -reach * 0.8))
        else:
            painter.drawLine(middle - QPointF(reach, reach), middle + QPointF(reach, reach))
            painter.drawLine(middle + QPointF(-reach, reach), middle + QPointF(reach, -reach))


def track_work():
    """Tell the button being clicked that work began. Returns what to call, with the success, when it ends."""
    button = _clicked[-1] if _clicked else None
    if button is None:
        return lambda _good: None
    button.work_started()

    def ended(good: bool) -> None:
        if isValid(button):
            button.work_ended(good)

    return ended


class Dots(QWidget):
    """Three dots that breathe while someone works, such as the agent."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(34, 18)
        self._phase = 0.0
        self._loop = QVariantAnimation(self)
        self._loop.setDuration(1200)
        self._loop.setStartValue(0.0)
        self._loop.setEndValue(1.0)
        self._loop.setLoopCount(-1)
        self._loop.valueChanged.connect(self._turn)

    def _turn(self, value: float) -> None:
        self._phase = value
        self.update()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if on():
            self._loop.start()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._loop.stop()

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(theme.color("primary")))
        for index in range(3):
            lift = max(0.0, math.sin(math.tau * (self._phase - index * 0.15)))
            painter.setOpacity(0.45 + 0.55 * lift)
            painter.drawEllipse(QPointF(6 + index * 10, 10 - 4 * lift), 3.2, 3.2)
