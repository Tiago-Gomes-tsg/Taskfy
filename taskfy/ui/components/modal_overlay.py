from __future__ import annotations

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import QFrame, QVBoxLayout, QWidget

from taskfy.ui.themes import theme


class ModalOverlay(QFrame):
    """Covers the window with a dialog. Keeps the keyboard inside it and closes it with Esc."""

    dismissible = True

    def __init__(self, content: QWidget, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("ModalBackdrop")
        self.setStyleSheet(theme.sheet())
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.content = content
        content.setParent(self)
        content.setWindowFlags(Qt.WindowType.Widget)
        # Plain QWidget subclasses only paint their stylesheet background with this attribute.
        content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        if not content.objectName():
            content.setObjectName("InlineModal")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.addWidget(content, 0, Qt.AlignmentFlag.AlignCenter)

        self._previous_focus = parent.window().focusWidget()
        parent.installEventFilter(self)
        self.setGeometry(parent.rect())
        self.raise_()
        QTimer.singleShot(0, self, self._focus_content)

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Resize and watched is self.parentWidget():
            self.setGeometry(watched.rect())
        return False

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            if self.dismissible:
                self.dismiss()
            event.accept()
            return
        # Nothing typed here may reach the page underneath.
        event.accept()

    def dismiss(self) -> None:
        """Leave through the dialog's own way out, so it can warn about unsaved changes."""
        if reject := getattr(self.content, "reject", None):
            reject()
            return
        for name in ("cancelled", "closed"):
            if signal := getattr(self.content, name, None):
                signal.emit()
                return
        self.close()

    def focusNextPrevChild(self, forward: bool) -> bool:  # noqa: N802
        targets = self._focus_targets()
        if not targets:
            return True
        current = self.window().focusWidget()
        index = targets.index(current) if current in targets else (-1 if forward else 0)
        targets[(index + (1 if forward else -1)) % len(targets)].setFocus(Qt.FocusReason.TabFocusReason)
        return True

    def closeEvent(self, event) -> None:  # noqa: N802
        super().closeEvent(event)
        try:
            if self._previous_focus and self._previous_focus.isVisible():
                self._previous_focus.setFocus()
        except RuntimeError:
            pass  # The page was rebuilt and that widget no longer exists.

    def _focus_targets(self) -> list[QWidget]:
        found = []
        widget = self.nextInFocusChain()
        while widget is not self:
            if (
                widget.focusPolicy() & Qt.FocusPolicy.TabFocus
                and self.isAncestorOf(widget)
                and widget.isVisibleTo(self)
                and widget.isEnabled()
                and widget.focusProxy() is None
            ):
                found.append(widget)
            widget = widget.nextInFocusChain()
        return found

    def _focus_content(self) -> None:
        target = getattr(self.content, "initial_focus", None)
        (target if isinstance(target, QWidget) else self).setFocus()
