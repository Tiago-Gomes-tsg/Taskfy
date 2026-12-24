from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager


class TaskfyError(Exception):
    """Base application error."""


class ValidationError(TaskfyError):
    """Raised when user input is invalid."""


class NotFoundError(TaskfyError):
    """Raised when an entity is not found."""


class IntegrationUnavailableError(TaskfyError):
    """Raised when an optional external integration is not configured."""


class SecretStorageError(TaskfyError):
    """Raised when sensitive data cannot be stored safely."""


@contextmanager
def unique_name(label: str) -> Iterator[None]:
    """Turn a duplicate-name failure of the database into a message for the user."""
    try:
        yield
    except sqlite3.IntegrityError as exc:
        raise ValidationError(f"Já existe {label} com esse nome.") from exc
