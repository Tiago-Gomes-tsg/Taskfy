"""Runs a routine asked in this window, by the page or by the quick command, and tells how it went."""

from __future__ import annotations

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QGuiApplication

from taskfy.ui.components.widgets import last_line
from taskfy.ui.utils.worker import run_in_background


class RoutineRunner(QObject):
    changed = Signal()

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.service = window.services.routine_service
        self.running = ""  # The id of the one being prepared.
        self.problems: dict[str, list[str]] = {}  # What failed the last time, by routine.

    def run(self, routine_id: str) -> None:
        if self.running:
            return
        self.running = routine_id
        self.problems.pop(routine_id, None)
        self.changed.emit()
        screens = len(QGuiApplication.screens())
        run_in_background(
            self,
            lambda: (self.service.routine(routine_id).name, self.service.run(routine_id, screens)),
            lambda result: self._ended(routine_id, *result),
            lambda error: self._ended(routine_id, "", [last_line(error, "A rotina não funcionou.")]),
        )

    def _ended(self, routine_id: str, name: str, problems: list[str]) -> None:
        self.running = ""
        if problems:
            self.problems[routine_id] = problems
        self.changed.emit()
        if not problems:
            self.window.toast(f"{name}: tudo pronto.")
        elif name:
            self.window.toast(f"{name}: uma parte não funcionou. Veja em Rotinas.")
        else:
            self.window.toast(problems[0])
