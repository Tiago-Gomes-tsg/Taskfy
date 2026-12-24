from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QFontDatabase
from PySide6.QtWidgets import QFrame, QVBoxLayout

from taskfy.core.cyber.protection import Check
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    label,
    row,
    scroll_column,
)

STATES = {"bad": "Problema", "warn": "Atenção", "ok": "Certo", "unknown": "Informação"}


def open_link(address: str) -> None:
    QDesktopServices.openUrl(QUrl(address))


class CheckRow(QFrame):
    """One result. `Entender` opens the lesson behind it."""

    def __init__(self, check: Check, action: tuple[str, str] | None = None, unknown: str = STATES["unknown"]):
        super().__init__()
        self.setObjectName("TaskCard")
        badge = label(unknown if check.state == "unknown" else STATES[check.state], "Badge", wrap=False)
        badge.setProperty("state", check.state)
        badge.setFixedWidth(86)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.explain = button("Entender", self.toggle)
        self.explain.setAccessibleName(f"Entender {check.title}")
        head = row(badge, ElidedLabel(check.title, "TaskTitle"), spacing=12)
        head.setStretch(1, 1)
        head.setAlignment(badge, Qt.AlignmentFlag.AlignVCenter)
        if action:
            text, address = action
            head.addWidget(button(text, lambda: open_link(address)))
        head.addWidget(self.explain)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 10, 9)
        layout.setSpacing(4)
        layout.addLayout(head)
        value = label(check.value, "")
        value.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        if "\n" in check.value:
            value.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            value.setStyleSheet("font-family: Consolas, monospace;")
        layout.addWidget(value)
        self.why = label(check.why)
        self.why.hide()
        layout.addWidget(self.why)
        if check.advice:
            layout.addWidget(label(f"O que fazer: {check.advice}", "Muted"))

    def toggle(self) -> None:
        self.why.setVisible(self.why.isHidden())
        self.explain.setText("Entender" if self.why.isHidden() else "Fechar")


class CheckList:
    """A scrolling column of results."""

    def __init__(self):
        self.area, self.column = scroll_column()
        self.column.addStretch(1)

    def show(self, rows: list[QFrame]) -> None:
        clear_layout(self.column)
        for item in rows:
            self.column.addWidget(item)
        self.column.addStretch(1)
        self.area.verticalScrollBar().setValue(0)
