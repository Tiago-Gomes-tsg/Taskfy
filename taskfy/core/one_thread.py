"""Keeps the math library inside numpy and Vosk from reserving memory for every core.

OpenBLAS sets aside about 30 MB for each thread when it opens, and nothing in Taskfy does math big enough to use them.
"""

from __future__ import annotations

import ctypes
import os
from collections.abc import Iterator
from contextlib import contextmanager

NAME = "OPENBLAS_NUM_THREADS"


def _put(value: str) -> None:
    os.environ[NAME] = value
    if os.name == "nt":  # Vosk reads the copy kept by the older library of C.
        ctypes.cdll.msvcrt._putenv(f"{NAME}={value}".encode())


@contextmanager
def one_thread() -> Iterator[None]:
    """While the library opens. The programs that Taskfy starts later must not inherit this choice."""
    before = os.environ.get(NAME)
    _put(before or "1")
    try:
        yield
    finally:
        if before is None:
            _put("")
            os.environ.pop(NAME, None)


def open_numpy() -> None:
    """Before anything else opens it."""
    with one_thread():
        import numpy  # noqa: F401
