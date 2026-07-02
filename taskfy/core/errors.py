from __future__ import annotations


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
