from __future__ import annotations

from taskfy.core.errors import TaskfyError


class LinkError(TaskfyError):
    """The other device refused or did not understand the request."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class UnreachableError(LinkError):
    def __init__(self, message: str = "O outro aparelho não respondeu."):
        super().__init__(message, 503)
