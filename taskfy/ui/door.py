"""Base of what this computer answers to the other devices of the group, once its owner allows it."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout

from PySide6.QtCore import QObject, Signal

from taskfy.core.errors import ValidationError
from taskfy.link.errors import LinkError


def number(value: object, name: str) -> int:
    try:
        return int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError, OverflowError):
        raise ValidationError(f"Pedido inválido: {name}.") from None


class Door(QObject):
    """Requests arrive in threads of the connection, and what they touch lives in the interface thread.

    Each request goes there and waits for the answer.
    """

    allowed_key = ""
    refusal = ""

    _wanted = Signal(object, object)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self._settings = settings
        self._wanted.connect(self._work)

    def allowed(self) -> bool:
        return self._settings.get_bool(self.allowed_key)

    def _require_allowed(self) -> None:
        if not self.allowed():
            raise LinkError(self.refusal, 403)

    def _here(self, handler: Callable) -> Callable:
        def answer(request) -> dict:
            self._require_allowed()
            return self._in_interface(lambda: handler(request))

        return answer

    def _away(self, handler: Callable) -> Callable:
        """For what is slow and does not touch the interface."""

        def answer(request) -> dict:
            self._require_allowed()
            return handler(request)

        return answer

    def _in_interface(self, work: Callable[[], dict]) -> dict:
        future: Future = Future()
        try:
            self._wanted.emit(work, future)
            return future.result(timeout=20)
        except (FutureTimeout, RuntimeError) as exc:
            if isinstance(exc, FutureTimeout):
                future.cancel()  # Otherwise it could still be done after the device gave up.
            raise LinkError("O Taskfy do computador está ocupado. Tente de novo.", 503) from exc

    def _work(self, work: Callable[[], dict], future: Future) -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            future.set_result(work())
        except Exception as exc:
            future.set_exception(exc)
