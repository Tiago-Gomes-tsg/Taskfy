"""The screen of another device, drawn to fit, and what the person does over it."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from taskfy.integrations.system.key_catcher import KeyCatcher
from taskfy.ui.components.remote_keys import Typist
from taskfy.ui.themes import theme

BUTTONS = {
    Qt.MouseButton.LeftButton: "left",
    Qt.MouseButton.RightButton: "right",
    Qt.MouseButton.MiddleButton: "middle",
}
MORE_BUTTONS = {Qt.MouseButton.BackButton: "back", Qt.MouseButton.ForwardButton: "forward"}
KEYS = {
    Qt.Key.Key_Return: "Enter", Qt.Key.Key_Enter: "Enter", Qt.Key.Key_Escape: "Escape", Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Tab: "Tab", Qt.Key.Key_Backtab: "Tab", Qt.Key.Key_Delete: "Delete", Qt.Key.Key_Insert: "Insert",
    Qt.Key.Key_Home: "Home", Qt.Key.Key_End: "End", Qt.Key.Key_PageUp: "PageUp", Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Left: "Left", Qt.Key.Key_Up: "Up", Qt.Key.Key_Right: "Right", Qt.Key.Key_Down: "Down",
    Qt.Key.Key_Print: "PrintScreen", Qt.Key.Key_Menu: "Menu", Qt.Key.Key_CapsLock: "CapsLock", Qt.Key.Key_Space: "Space",
} | {getattr(Qt.Key, f"Key_F{number}"): f"F{number}" for number in range(1, 13)}  # fmt: skip
# Each key that stays down there while it is down here.
HELD = {
    Qt.Key.Key_Control: "Control", Qt.Key.Key_Shift: "Shift", Qt.Key.Key_Alt: "Alt", Qt.Key.Key_AltGr: "Alt",
    Qt.Key.Key_Meta: "Win",
}  # fmt: skip
LOCKED = {Qt.Key.Key_NumLock: "NumLock", Qt.Key.Key_ScrollLock: "ScrollLock", Qt.Key.Key_Pause: "Pause"}
# The drawing of the mouse there, that the mouse here copies.
SHAPES = {
    "arrow": Qt.CursorShape.ArrowCursor, "text": Qt.CursorShape.IBeamCursor, "wait": Qt.CursorShape.WaitCursor,
    "cross": Qt.CursorShape.CrossCursor, "hand": Qt.CursorShape.PointingHandCursor, "busy": Qt.CursorShape.BusyCursor,
    "no": Qt.CursorShape.ForbiddenCursor, "move": Qt.CursorShape.SizeAllCursor, "sides": Qt.CursorShape.SizeHorCursor,
    "ends": Qt.CursorShape.SizeVerCursor, "falling": Qt.CursorShape.SizeFDiagCursor,
    "rising": Qt.CursorShape.SizeBDiagCursor,
}  # fmt: skip
ALONE = (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_AltGr, Qt.Key.Key_Meta)
POINTER = ((0, 0), (0, 16), (4, 12.5), (6.5, 18), (9, 17), (6.5, 11.5), (11, 11.5))


def with_keys(modifiers) -> list[str]:
    names = (
        (Qt.KeyboardModifier.ControlModifier, "ctrl"), (Qt.KeyboardModifier.AltModifier, "alt"),
        (Qt.KeyboardModifier.ShiftModifier, "shift"), (Qt.KeyboardModifier.MetaModifier, "win"),
    )  # fmt: skip
    return [name for flag, name in names if modifiers & flag]


def read_key(key: int, text: str, modifiers) -> dict | None:
    """What to send for a key: the letters as text, so that the two keyboards may be different, or the key itself."""
    if key in ALONE:
        return None
    extra = with_keys(modifiers)
    # AltGr arrives as Ctrl and Alt together.
    writes = text.isprintable() and text and "win" not in extra and ("ctrl" in extra) == ("alt" in extra)
    if writes and key != Qt.Key.Key_Space:
        return {"do": "text", "text": text}
    if name := KEYS.get(key):
        return {"do": "key", "key": name, "with": extra}
    if 0x21 <= key <= 0x7E:
        return {"do": "key", "key": chr(key), "with": extra}
    return None


def key_name(key: int) -> str:
    """The key as the other computer knows it, or nothing for what only exists as text."""
    return KEYS.get(key) or LOCKED.get(key) or (chr(key) if 0x21 <= key <= 0x7E else "")


class RemoteView(QWidget):
    touched = Signal(object)  # One event for the other computer.
    leave_asked = Signal()
    full_asked = Signal()
    focused = Signal()  # The keyboard is now of the other computer.
    pointed = Signal(QPointF)  # Where the mouse is here.
    dropped = Signal(list)  # Files dragged from this computer.
    _caught = Signal(str, bool, tuple)  # From the thread of the keys that Windows keeps.

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = QImage()
        self._cursor: list[float] | None = None
        self.controls = False
        self.holds = False  # Whether the other Taskfy knows keys that stay down.
        self.typist = Typist()
        self.pasting: Callable[[], bool] = lambda: False  # Ctrl+V here. True when the files have to travel first.
        self.real: tuple[int, int] | None = None  # The size of the other screen, to show it in its own size.
        self._mouse = QPointF()
        self._pointer = "arrow"
        self._catcher = KeyCatcher(self._caught.emit)
        self._caught.connect(self._take_caught)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(240, 135)

    def show_image(self, image: QImage, cursor: list[float] | None = None) -> None:
        self._image, self._cursor = image, cursor
        self.update()

    def point_as(self, name: str) -> None:
        if name != self._pointer:
            self._pointer = name
            self.setCursor(SHAPES.get(name, Qt.CursorShape.ArrowCursor))

    def show_real(self, size: tuple[int, int] | None) -> None:
        if size != self.real:
            self.real = size
            self.update()

    def allow(self, controls: bool, holds: bool = False) -> None:
        self.controls, self.holds = controls, holds
        self.typist.free()  # Whatever was down belongs to a session that ended.
        self._catch(self.hasFocus())
        if not controls:
            self.point_as("arrow")
        self.setAccessibleName("Tela do outro computador. " + ("Clique para usar o teclado nele." if controls else "Só para ver."))

    def area(self) -> QRectF:
        """Where the image is, with the same proportions and centred.

        In its own size it may not fit. Then the mouse in a corner shows the corner, without any bar to drag.
        """
        width, height = self._image.width(), self._image.height()
        if not width or not height:
            return QRectF()
        scale = min(self.width() / width, self.height() / height)
        size = (width * scale, height * scale)
        if self.real:
            points = self.devicePixelRatioF()
            size = (self.real[0] / points, self.real[1] / points)
            return QRectF(
                _slide(self.width(), size[0], self._mouse.x()), _slide(self.height(), size[1], self._mouse.y()), *size
            )
        return QRectF((self.width() - size[0]) / 2, (self.height() - size[1]) / 2, *size)

    def spot(self, position: QPointF) -> tuple[float, float] | None:
        area = self.area()
        if area.isEmpty():
            return None
        x, y = (position.x() - area.x()) / area.width(), (position.y() - area.y()) / area.height()
        return round(min(1.0, max(0.0, x)), 5), round(min(1.0, max(0.0, y)), 5)

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(theme.color("bg")))
        area = self.area()
        if area.isEmpty():
            return
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(area, self._image)
        if self._cursor and not (self.controls and self.underMouse()):
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.translate(area.x() + self._cursor[0] * area.width(), area.y() + self._cursor[1] * area.height())
            painter.setPen(QPen(QColor("black"), 1.2))
            painter.setBrush(QColor("white"))
            painter.drawPolygon(QPolygonF([QPointF(x, y) for x, y in POINTER]))
            painter.resetTransform()
        if self.hasFocus() and self.controls:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(theme.color("primary")), 2))
            painter.drawRect(area.adjusted(1, 1, -1, -1))

    # The mouse

    def _tell(self, kind: str, event, **more) -> None:
        self._mouse = event.position()
        spot = self.spot(event.position())
        if self.controls and spot:
            self.touched.emit({"do": kind, "x": spot[0], "y": spot[1]} | more)

    def _press(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if self.holds and (button := (BUTTONS | MORE_BUTTONS).get(event.button())):
            self._lean()
            self._tell("down", event, button=button)
        elif button := BUTTONS.get(event.button()):
            extra = with_keys(event.modifiers())
            if extra and button == "left":
                # Ctrl and Shift choose several things. There is no drag with them.
                self._tell("click", event, button=button, **{"with": extra})
            else:
                self._tell("down", event, button=button)

    mousePressEvent = _press  # noqa: N815
    # The second press of a double click. The other computer counts them by itself.
    mouseDoubleClickEvent = _press  # noqa: N815

    def _lean(self) -> None:
        if self.controls and (events := self.typist.lean()):
            self._send(events)

    def _send(self, events: list[dict]) -> None:
        for event in events:
            self.touched.emit(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if button := (BUTTONS | (MORE_BUTTONS if self.holds else {})).get(event.button()):
            self._tell("up", event, button=button)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._tell("move", event)
        self.pointed.emit(event.position())
        if self.real:
            self.update()

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.controls:
            turn = event.angleDelta()
            extra = [] if self.holds else with_keys(event.modifiers())
            if self.holds:
                self._lean()
            self.touched.emit({"do": "wheel", "x": -turn.x() / 120, "y": -turn.y() / 120, "with": extra})
        event.accept()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    # Files dragged over it

    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if self.controls and any(url.isLocalFile() for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:  # noqa: N802
        event.acceptProposedAction()
        self.dropped.emit([Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()])

    # The keyboard

    def _catch(self, on: bool) -> None:
        """Win and Alt+Tab go there too, only while the keyboard is there."""
        if on and self.controls and self.holds and QGuiApplication.platformName() == "windows":
            self._catcher.start()
        else:
            self._catcher.stop()

    def _take_caught(self, name: str, down: bool, held: tuple) -> None:
        if not self.controls or not self.hasFocus():
            return
        if name == "Win":
            self._send(self.typist.hold(name) if down else self.typist.drop(name))
        elif down:
            # The event of Alt may still be on its way.
            before = [event for held_one in held for event in self.typist.hold(held_one)]
            self._send(before + self.typist.press(-hash(name), name, ""))
        else:
            self._send(self.typist.release(-hash(name)))

    def _press_held(self, event) -> None:
        if event.key() in HELD:
            if not event.isAutoRepeat():
                self._send(self.typist.hold(HELD[event.key()]))
            return
        name = key_name(event.key())
        if name == "V" and self.typist.modifiers() == ["Control"] and self.pasting():
            return
        self._send(self.typist.press(event.nativeScanCode() or event.key(), name, event.text()))

    def keyReleaseEvent(self, event) -> None:  # noqa: N802
        if not self.controls or not self.holds:
            super().keyReleaseEvent(event)
        elif event.key() in HELD:
            if not event.isAutoRepeat():
                self._send(self.typist.drop(HELD[event.key()]))
        elif not event.isAutoRepeat():
            self._send(self.typist.release(event.nativeScanCode() or event.key()))

    def focusNextPrevChild(self, _forward: bool) -> bool:  # noqa: N802
        return not self.controls  # Tab belongs to the other computer.

    def event(self, event) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride and self.controls:
            event.accept()  # Otherwise Ctrl+N would create a task here.
            return True
        return super().event(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        both = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier
        if event.key() == Qt.Key.Key_Q and event.modifiers() == both:
            self.leave_asked.emit()
        elif event.key() == Qt.Key.Key_F11 and not event.modifiers():
            self.full_asked.emit()
        elif not self.controls:
            super().keyPressEvent(event)
        elif self.holds:
            self._press_held(event)
        elif wanted := read_key(event.key(), event.text(), event.modifiers()):
            self.touched.emit(wanted)

    def inputMethodEvent(self, event) -> None:  # noqa: N802
        """Accents typed with two keys arrive ready here."""
        if self.controls and event.commitString():
            self.touched.emit({"do": "text", "text": event.commitString()})
        event.accept()

    def inputMethodQuery(self, query):  # noqa: N802
        if query == Qt.InputMethodQuery.ImEnabled:
            return self.controls
        return super().inputMethodQuery(query)

    def focusInEvent(self, event) -> None:  # noqa: N802
        super().focusInEvent(event)
        self._catch(True)
        self.focused.emit()
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self._catch(False)
        if self.controls:
            self._send(self.typist.free())
        self.update()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._catch(False)


def _slide(room: float, size: float, mouse: float) -> float:
    if size <= room:
        return (room - size) / 2
    return (room - size) * min(1.0, max(0.0, mouse / max(1.0, room)))
