"""Locks a text to this Windows user (DPAPI). A copy of the file opens nowhere else, not even with the key beside it."""

from __future__ import annotations

import base64
import ctypes
import sys
from ctypes import wintypes

from taskfy.core.errors import SecretStorageError

MARK = "dpapi:"
NO_WINDOW = 1  # Never ask anything on screen.


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def _run(name: str, content: bytes) -> bytes:
    given = _Blob(len(content), ctypes.cast(ctypes.create_string_buffer(content, len(content)), ctypes.POINTER(ctypes.c_char)))
    made = _Blob()
    work = getattr(ctypes.WinDLL("crypt32"), name)
    if not work(ctypes.byref(given), None, None, None, None, NO_WINDOW, ctypes.byref(made)):
        raise SecretStorageError("O Windows não conseguiu proteger ou abrir o acesso guardado.")
    try:
        return ctypes.string_at(made.data, made.size)
    finally:
        free = ctypes.WinDLL("kernel32").LocalFree
        free.argtypes = [ctypes.c_void_p]
        free(made.data)


def lock(text: str) -> str:
    if sys.platform != "win32":
        return text
    return MARK + base64.b64encode(_run("CryptProtectData", text.encode())).decode()


def lock_needed(text: str) -> bool:
    return sys.platform == "win32" and not text.startswith(MARK)


def unlock(text: str) -> str:
    if not text.startswith(MARK):
        return text
    if sys.platform != "win32":
        raise SecretStorageError("Este acesso foi guardado em outro computador.")
    return _run("CryptUnprotectData", base64.b64decode(text[len(MARK) :])).decode()
