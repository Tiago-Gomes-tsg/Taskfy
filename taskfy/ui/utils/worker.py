from __future__ import annotations

import traceback
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from PySide6.QtCore import QObject, QRunnable, Signal, Slot


class WorkerSignals(QObject):
    finished = Signal(object)
    failed = Signal(str)


class Worker(QRunnable):
    def __init__(self, callback: Callable[..., Any], *args, **kwargs):
        super().__init__()
        self.callback = callback
        self.args = args
        self.kwargs = kwargs
        self.signals = WorkerSignals()

    @Slot()
    def run(self) -> None:
        try:
            result = self.callback(*self.args, **self.kwargs)
            self._emit_finished(result)
        except Exception as exc:
            message = str(exc).strip() or traceback.format_exc()
            self._emit_failed(message)

    def _emit_finished(self, result: object) -> None:
        with suppress(RuntimeError):
            self.signals.finished.emit(result)

    def _emit_failed(self, message: str) -> None:
        with suppress(RuntimeError):
            self.signals.failed.emit(message)
