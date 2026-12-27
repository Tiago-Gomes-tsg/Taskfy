"""Pieces shared by the panels of the maintenance page."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import Event

from PySide6.QtCore import QRectF, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QHeaderView,
    QStyledItemDelegate,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from taskfy.integrations.system.places import size_text
from taskfy.ui.components.widgets import button, label, last_line, row, toast
from taskfy.ui.themes import theme
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

VALUE = Qt.ItemDataRole.UserRole
SHARE = Qt.ItemDataRole.UserRole + 1


class Work(QWidget):
    """Slow work of a panel: says how it goes and has a Stop button. One at a time."""

    _told = Signal(str)

    def __init__(self, *buttons: QWidget):
        super().__init__()
        self.buttons = buttons  # They wait while something runs.
        self.stop = Event()
        self.running = False
        self.text = label("", "Muted")
        self.stop_button = button("Parar", self._stop, "stop")
        self.hide()
        layout = row(self.text, self.stop_button)
        layout.setStretch(0, 1)
        layout.setContentsMargins(0, 0, 0, 0)
        self.setLayout(layout)
        self._told.connect(self.text.setText)
        QApplication.instance().aboutToQuit.connect(self._ending)

    def _ending(self) -> None:
        self.stop.set()

    def _stop(self) -> None:
        self.stop.set()
        self.text.setText("Parando...")

    def say(self, text: str) -> None:
        """May be called from any thread."""
        self._told.emit(text)

    def start(self, message: str, work: Callable[[Event], object], done: Callable[[object], object], failure: str) -> None:
        if self.running:
            return
        self.running, self.stop = True, Event()
        self.text.setText(message)
        self._switch()
        stop = self.stop

        def finish(found: object) -> None:
            self.running = False
            self.text.setText("")
            self._switch()
            done(found)

        def fail(error: str) -> None:
            self.running = False
            self.text.setText("")
            self._switch()
            toast(self, last_line(error, failure))

        run_in_background(self, lambda: work(stop), finish, fail)

    def _switch(self) -> None:
        self.setVisible(self.running)
        for one in self.buttons:
            one.setEnabled(not self.running)


class Tree(QTreeWidget):
    """Lines with a size, under groups. Marking a group marks what is inside."""

    def __init__(self, name: str, columns: tuple[tuple[str, int], ...]):
        """The first column takes what is left. The others have a width."""
        super().__init__()
        self.setAccessibleName(name)
        self.setColumnCount(len(columns))
        self.setHeaderLabels([text for text, _width in columns])
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setUniformRowHeights(True)
        self.setAlternatingRowColors(True)
        header = self.header()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(40)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for place, (_text, width) in enumerate(columns[1:], start=1):
            self.setColumnWidth(place, width)

    def line(self, parent: QTreeWidgetItem | None, texts: list[str], value: object = None, *, mark: bool = True) -> QTreeWidgetItem:
        item = QTreeWidgetItem(self if parent is None else parent, texts)
        item.setData(0, VALUE, value)
        for place, text in enumerate(texts):
            item.setToolTip(place, plain_tip(text))
        if mark:
            item.setCheckState(0, Qt.CheckState.Unchecked)
        return item

    def group(self, texts: list[str], *, opened: bool = True) -> QTreeWidgetItem:
        item = self.line(None, texts)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsAutoTristate)
        font = item.font(0)
        font.setBold(True)
        for place in range(len(texts)):
            item.setFont(place, font)
        item.setExpanded(opened)
        return item

    def groups(self) -> list[QTreeWidgetItem]:
        return [self.topLevelItem(place) for place in range(self.topLevelItemCount())]

    def lines(self) -> list[QTreeWidgetItem]:
        return [group.child(place) for group in self.groups() for place in range(group.childCount())]

    def marked(self) -> list[QTreeWidgetItem]:
        return [item for item in self.lines() if item.checkState(0) == Qt.CheckState.Checked]

    def mark(self, wanted: Callable[[object], bool]) -> None:
        for item in self.lines():
            if item.data(0, Qt.ItemDataRole.CheckStateRole) is not None:
                item.setCheckState(0, Qt.CheckState.Checked if wanted(item.data(0, VALUE)) else Qt.CheckState.Unchecked)


class ShareBar(QStyledItemDelegate):
    """A bar with the part of the whole that a line takes, from 0 to 1."""

    def paint(self, painter: QPainter, option, index) -> None:
        share = index.data(SHARE)
        if share is None:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        area = QRectF(option.rect).adjusted(6, 0, -10, 0)
        area = QRectF(area.left(), area.center().y() - 4, area.width(), 8)
        painter.setBrush(QColor(theme.color("surface_3")))
        painter.drawRoundedRect(area, 4, 4)
        area.setWidth(max(4.0, area.width() * share))
        painter.setBrush(QColor(theme.color("primary")))
        painter.drawRoundedRect(area, 4, 4)
        painter.restore()


def show_folder(path: Path) -> None:
    folder = path if path.is_dir() else path.parent
    QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))


def total_text(sizes: list[int]) -> str:
    return size_text(sum(sizes))
