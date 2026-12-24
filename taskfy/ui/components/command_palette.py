from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import QFrame, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout

from taskfy.core.text import fold
from taskfy.ui.icons.icon_loader import icon


class CommandPalette(QFrame):
    command_requested = Signal(str)
    cancelled = Signal()

    def __init__(
        self,
        actions: list[tuple[str, str, str]],
        search: Callable[[str], list[tuple[str, str, str]]] | None = None,
        parent=None,
    ):
        """`actions` holds (command, label, icon). `search` returns more of them for a typed text."""
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedSize(520, 420)
        self.actions = actions
        self.search_more = search
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 18)
        layout.setSpacing(10)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Ir para uma página ou buscar uma tarefa")
        self.search.textChanged.connect(self._filter)
        self.search.installEventFilter(self)
        self.results = QListWidget()
        self.results.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.results.itemClicked.connect(self._choose)
        layout.addWidget(self.search)
        layout.addWidget(self.results, 1)
        self.initial_focus = self.search
        self._filter("")

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.KeyPress:
            step = {Qt.Key.Key_Down: 1, Qt.Key.Key_Up: -1}.get(event.key())
            if step and self.results.count():
                self.results.setCurrentRow((self.results.currentRow() + step) % self.results.count())
                return True
            if event.key() in {Qt.Key.Key_Return, Qt.Key.Key_Enter}:
                self._choose(self.results.currentItem())
                return True
        return super().eventFilter(watched, event)

    def _filter(self, text: str) -> None:
        term = fold(text.strip())
        found = [action for action in self.actions if term in fold(action[1])]
        if term and self.search_more:
            found += self.search_more(text.strip())
        self.results.clear()
        for command, title, icon_name in found:
            item = QListWidgetItem(icon(icon_name), title)
            item.setData(Qt.ItemDataRole.UserRole, command)
            self.results.addItem(item)
        self.results.setCurrentRow(0)

    def _choose(self, item: QListWidgetItem | None) -> None:
        if item:
            self.command_requested.emit(item.data(Qt.ItemDataRole.UserRole))
