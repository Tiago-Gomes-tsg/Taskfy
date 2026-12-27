"""Runs a program as administrator. Windows itself asks the person, in a window that no program can click."""

from __future__ import annotations

import ctypes
import sys
from ctypes import byref, c_void_p, wintypes
from pathlib import Path

from taskfy.core.errors import TaskfyError

WINDOWS = sys.platform == "win32"
_CANCELLED = 1223


class _Execute(ctypes.Structure):
    _fields_ = (
        ("size", wintypes.DWORD), ("mask", wintypes.ULONG), ("window", wintypes.HWND), ("verb", wintypes.LPCWSTR),
        ("file", wintypes.LPCWSTR), ("parameters", wintypes.LPCWSTR), ("folder", wintypes.LPCWSTR), ("show", ctypes.c_int),
        ("instance", c_void_p), ("list", c_void_p), ("kind", wintypes.LPCWSTR), ("key", c_void_p), ("hot", wintypes.DWORD),
        ("icon", c_void_p), ("process", c_void_p),
    )  # fmt: skip


def run(path: Path, parameters: str) -> int | None:
    """Wait for the program and answer its exit code, or None when the person said no."""
    if not WINDOWS:
        raise TaskfyError("Isto só funciona no Windows.")
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_Execute)]
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.WaitForSingleObject.argtypes = [c_void_p, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [c_void_p, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [c_void_p]
    # It keeps the process, and shows no window of its own when it fails.
    asked = _Execute(
        size=ctypes.sizeof(_Execute), mask=0x40 | 0x400, verb="runas", file=str(path), parameters=parameters,
        folder=str(path.parent), show=1,
    )  # fmt: skip
    if not shell32.ShellExecuteExW(byref(asked)):
        if ctypes.get_last_error() == _CANCELLED:
            return None
        raise TaskfyError("O Windows não abriu o pedido de administrador.")
    try:
        kernel32.WaitForSingleObject(asked.process, 0xFFFFFFFF)
        code = wintypes.DWORD(1)
        kernel32.GetExitCodeProcess(asked.process, byref(code))
    finally:
        kernel32.CloseHandle(asked.process)
    return code.value
