from __future__ import annotations

import traceback
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal, Slot
from shiboken6 import isValid

from taskfy.ui.motion import track_work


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


_running: set[Worker] = set()


def run_in_background(
    owner: QObject,
    callback: Callable[[], Any],
    done: Callable[[Any], object] | None = None,
    failed: Callable[[str], object] | None = None,
    pool: QThreadPool | None = None,
) -> None:
    """Run `callback` in a thread and report back in the interface thread.

    Nothing is reported when `owner` was destroyed in the meantime.
    """
    worker = Worker(callback)
    _running.add(worker)
    ended = track_work()

    def report(handler: Callable | None, value: object, good: bool) -> None:
        _running.discard(worker)
        ended(good)
        if handler and isValid(owner):
            handler(value)

    worker.signals.finished.connect(lambda result: report(done, result, True))
    worker.signals.failed.connect(lambda error: report(failed, error, False))
    (pool or QThreadPool.globalInstance()).start(worker)
