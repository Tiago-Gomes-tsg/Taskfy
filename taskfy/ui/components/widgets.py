"""Small building blocks shared by the pages."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from functools import wraps

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.motion import Button, open_dialog, picture_of
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

PAGE_MARGINS = (26, 18, 26, 18)
HEADER_HEIGHT = 36


class ElidedLabel(QLabel):
    """One-line label that ends in '…' when it does not fit. The full text goes to the tooltip."""

    elide = Qt.TextElideMode.ElideRight

    def __init__(self, text: str = "", name: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802
        super().setText(text.replace("\n", " "))

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(40, super().minimumSizeHint().height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        clipped = self.fontMetrics().horizontalAdvance(self.text()) > self.width()
        self.setToolTip(plain_tip(self.text()) if clipped else "")

    def paintEvent(self, _event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setPen(self.palette().color(self.foregroundRole()))
        text = self.fontMetrics().elidedText(self.text(), self.elide, self.width())
        painter.drawText(self.rect(), self.alignment() | Qt.AlignmentFlag.AlignVCenter, text)


class Panel(QFrame):
    """The frame of a card. In the hologram theme its corners shine."""

    CORNER = 11

    def __init__(self, name: str = "Card", parent=None):
        super().__init__(parent)
        self.setObjectName(name)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if not theme.is_hologram():
            return
        painter = QPainter(self)
        light = QColor(theme.color("primary"))
        right, bottom, long = self.width() - 2, self.height() - 2, self.CORNER
        for x, left in ((0, 0), (right, self.width() - long)):
            for y, top in ((0, 0), (bottom, self.height() - long)):
                painter.fillRect(left, y, long, 2, light)
                painter.fillRect(x, top, 2, long, light)


def label(text: str = "", name: str = "Muted", *, wrap: bool = True) -> QLabel:
    widget = QLabel(text)
    widget.setObjectName(name)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setWordWrap(wrap)
    return widget


def button(
    text: str,
    callback: Callable[[], object],
    icon_name: str = "",
    *,
    primary: bool = False,
    danger: bool = False,
    tooltip: str = "",
) -> Button:
    """Push button. Without text it becomes a small icon button, and the tooltip names it."""
    widget = Button(text)
    if primary:
        widget.setObjectName("PrimaryButton")
    elif not text:
        widget.setObjectName("IconButton")
    if danger:
        widget.setProperty("buttonRole", "danger")
    if icon_name:
        widget.setIcon(icon(icon_name, "on_primary" if primary else "danger" if danger else "text"))
        widget.setIconSize(QSize(17, 17))
    if tooltip:
        widget.setToolTip(plain_tip(tooltip))
        widget.setAccessibleName(tooltip)
    widget.clicked.connect(lambda _checked=False: widget.answer(callback))
    return widget


def tab_bar(entries: Iterable[tuple[str, str, str]], chosen: Callable[[str], object]) -> dict[str, QPushButton]:
    """Buttons that switch what a page shows, by key. Each entry is (key, text, icon)."""
    tabs = {}
    for key, text, icon_name in entries:
        tab = tabs[key] = button(text, lambda k=key: chosen(k), icon_name)
        tab.setCheckable(True)
    return tabs


def check_tab(tabs: dict[str, QPushButton], key: str) -> None:
    for name, tab in tabs.items():
        tab.setChecked(name == key)


def row(*items: QWidget | QLayout | int, spacing: int = 8) -> QHBoxLayout:
    """Horizontal layout. An int adds a stretch of that weight."""
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    _fill(layout, items)
    return layout


def _fill(layout: QBoxLayout, items) -> None:
    for item in items:
        if isinstance(item, int):
            layout.addStretch(item)
        elif isinstance(item, QLayout):
            layout.addLayout(item)
        else:
            layout.addWidget(item)


def page_layout(page: QWidget, title: str, *actions: QWidget) -> QVBoxLayout:
    root = QVBoxLayout(page)
    root.setContentsMargins(*PAGE_MARGINS)
    root.setSpacing(12)
    # Tabs stay by the title and actions at the other side, so a chosen tab does not look like the main action.
    tabs = [item for item in actions if isinstance(item, QPushButton) and item.isCheckable()]
    heading = label(title, "PageTitle", wrap=False)
    heading.setMinimumHeight(HEADER_HEIGHT)  # The same with and without buttons.
    header = row(heading, *tabs, 1, *(item for item in actions if item not in tabs))
    if tabs:
        header.insertSpacing(1, 10)
    root.addLayout(header)
    return root


def card(title: str = "", *items: QWidget | QLayout | int, name: str = "Card") -> tuple[QFrame, QVBoxLayout]:
    frame = Panel(name)
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 13, 16, 15)
    layout.setSpacing(9)
    if title:
        layout.addWidget(label(title, "SectionTitle", wrap=False))
    _fill(layout, items)
    return frame, layout


def scroll_column(*, margins: tuple[int, int, int, int] = (0, 0, 6, 0)) -> tuple[QScrollArea, QVBoxLayout]:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    content = QWidget()
    layout = QVBoxLayout(content)
    layout.setContentsMargins(*margins)
    layout.setSpacing(8)
    area.setWidget(content)
    return area, layout


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if widget := item.widget():
            widget.hide()
            widget.deleteLater()
        elif child := item.layout():
            clear_layout(child)


@contextmanager
def filling(layout: QLayout) -> Iterator[None]:
    """Change many items of a layout that is on screen in one go.

    Qt arranges the whole window again for each widget that appears in it. Here they get ready while their
    parent is hidden, and the window is arranged once.
    """
    parent = layout.parentWidget()
    if parent is None or not parent.isVisible():
        yield
        return
    focused = parent.window().focusWidget()
    if focused and not parent.isAncestorOf(focused):
        focused = None
    around = parent.parentWidget() or parent
    around.setUpdatesEnabled(False)
    parent.hide()
    try:
        yield
        _show_children(layout)
    finally:
        parent.show()
        around.setUpdatesEnabled(True)
        if focused and isValid(focused) and focused.isVisible():
            focused.setFocus()


def refills(find: Callable[[object], QLayout]) -> Callable:
    """Decorator for a method that rebuilds the list that `find` answers. See `filling`."""

    def wrap(method: Callable) -> Callable:
        @wraps(method)
        def run(self, *args, **kwargs):
            with filling(find(self)):
                return method(self, *args, **kwargs)

        return run

    return wrap


def _show_children(layout: QLayout) -> None:
    for index in range(layout.count()):
        item = layout.itemAt(index)
        if widget := item.widget():
            if not widget.testAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide):
                widget.show()
        elif child := item.layout():
            _show_children(child)


def last_line(error: object, fallback: str) -> str:
    lines = str(error).strip().splitlines()
    return lines[-1] if lines else fallback


def modal_parent(widget: QWidget) -> QWidget:
    window = widget.window()
    central = window.centralWidget() if hasattr(window, "centralWidget") else None
    return central or widget


def open_modal(source: QWidget, content: QWidget) -> ModalOverlay:
    parent = modal_parent(source)
    overlay = ModalOverlay(content, parent)
    behind = picture_of(parent)
    overlay.show()
    open_dialog(overlay, content, behind)
    return overlay


def confirm(
    source: QWidget, title: str, message: str, confirm_text: str, callback: Callable[[], object], *, destructive: bool = True
) -> ModalOverlay:
    dialog = ConfirmDialog(title, message, confirm_text=confirm_text, destructive=destructive)
    overlay = open_modal(source, dialog)
    dialog.cancelled.connect(overlay.close)

    def run() -> None:
        overlay.close()
        callback()

    dialog.confirmed.connect(run)
    return overlay


def toast(source: QWidget, message: str) -> None:
    show = getattr(source.window(), "toast", None)
    if show:
        show(message)


def run_busy(
    source: QWidget,
    message: str,
    callback: Callable[[], object],
    done: Callable[[object], object],
    failure: str = "A operação não foi concluída.",
) -> None:
    """Run slow work behind a loading panel. Errors are shown as a short message."""
    loading = source.window().show_loading(message)

    def finish(result: object) -> None:
        loading.close()
        done(result)

    def fail(error: str) -> None:
        loading.close()
        toast(source, last_line(error, failure))

    run_in_background(source, callback, finish, fail)
