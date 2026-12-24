"""The screen of another device, drawn to fit, and what the person does over it."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from taskfy.ui.themes import theme

BUTTONS = {
    Qt.MouseButton.LeftButton: "left",
    Qt.MouseButton.RightButton: "right",
    Qt.MouseButton.MiddleButton: "middle",
}
KEYS = {
    Qt.Key.Key_Return: "Enter", Qt.Key.Key_Enter: "Enter", Qt.Key.Key_Escape: "Escape", Qt.Key.Key_Backspace: "Backspace",
    Qt.Key.Key_Tab: "Tab", Qt.Key.Key_Backtab: "Tab", Qt.Key.Key_Delete: "Delete", Qt.Key.Key_Insert: "Insert",
    Qt.Key.Key_Home: "Home", Qt.Key.Key_End: "End", Qt.Key.Key_PageUp: "PageUp", Qt.Key.Key_PageDown: "PageDown",
    Qt.Key.Key_Left: "Left", Qt.Key.Key_Up: "Up", Qt.Key.Key_Right: "Right", Qt.Key.Key_Down: "Down",
    Qt.Key.Key_Print: "PrintScreen", Qt.Key.Key_Menu: "Menu", Qt.Key.Key_CapsLock: "CapsLock", Qt.Key.Key_Space: "Space",
} | {getattr(Qt.Key, f"Key_F{number}"): f"F{number}" for number in range(1, 13)}  # fmt: skip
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


class RemoteView(QWidget):
    touched = Signal(object)  # One event for the other computer.
    leave_asked = Signal()
    full_asked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._image = QImage()
        self._cursor: list[float] | None = None
        self.controls = False
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_InputMethodEnabled)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(240, 135)

    def show_image(self, image: QImage, cursor: list[float] | None = None) -> None:
        self._image, self._cursor = image, cursor
        self.update()

    def allow(self, controls: bool) -> None:
        self.controls = controls
        self.setAccessibleName("Tela do outro computador. " + ("Clique para usar o teclado nele." if controls else "Só para ver."))

    def area(self) -> QRectF:
        """Where the image is, with the same proportions and centred."""
        width, height = self._image.width(), self._image.height()
        if not width or not height:
            return QRectF()
        scale = min(self.width() / width, self.height() / height)
        size = (width * scale, height * scale)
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
        spot = self.spot(event.position())
        if self.controls and spot:
            self.touched.emit({"do": kind, "x": spot[0], "y": spot[1]} | more)

    def _press(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if button := BUTTONS.get(event.button()):
            extra = with_keys(event.modifiers())
            if extra and button == "left":
                # Ctrl and Shift choose several things. There is no drag with them.
                self._tell("click", event, button=button, **{"with": extra})
            else:
                self._tell("down", event, button=button)

    mousePressEvent = _press  # noqa: N815
    # The second press of a double click. The other computer counts them by itself.
    mouseDoubleClickEvent = _press  # noqa: N815

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if button := BUTTONS.get(event.button()):
            self._tell("up", event, button=button)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        self._tell("move", event)

    def wheelEvent(self, event) -> None:  # noqa: N802
        if self.controls:
            turn = event.angleDelta()
            extra = with_keys(event.modifiers())
            self.touched.emit({"do": "wheel", "x": -turn.x() / 120, "y": -turn.y() / 120, "with": extra})
        event.accept()

    def leaveEvent(self, event) -> None:  # noqa: N802
        super().leaveEvent(event)
        self.update()

    # The keyboard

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
        self.update()

    def focusOutEvent(self, event) -> None:  # noqa: N802
        super().focusOutEvent(event)
        self.update()
