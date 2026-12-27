"""The Taskfy that is already open: which version it is, and how to ask it to close.

The versions up to 2.28.0 only know how to show their window when another copy calls. What they do have is a window
that ends the program in the right way when it is closed, saving the focus session and leaving the other devices, as
long as the preference of staying by the clock is off. So this turns it off for a moment, asks the window to close, and
puts the preference back. Nothing is ever forced: a program that does not close stays open.
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import psutil

WINDOWS = sys.platform == "win32"
STAY = "runtime.keep_running_on_close"
PATIENCE = 30.0  # Seconds.
_CLOSE, _QUIT = 0x10, 0x12
logger = logging.getLogger(__name__)


def numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


@dataclass(frozen=True)
class Running:
    pid: int
    version: str  # Empty when there is no way to know.

    def should_give_way(self, version: str) -> bool:
        """The same program opened twice, or an older one opened later, only shows the window that is there."""
        if not WINDOWS or not self.pid:
            return False
        if self.version:
            return numbers(self.version) < numbers(version)
        try:
            return Path(psutil.Process(self.pid).exe()) != Path(psutil.Process().exe())
        except psutil.Error:
            return False


def owner(name: str) -> int:
    """The process that answers for a name of Windows, or zero."""
    if not WINDOWS:
        return 0
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE
    ]  # fmt: skip
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.GetNamedPipeServerProcessId.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.ULONG)]
    pid = wintypes.ULONG()
    # The old versions hang up at once, sometimes before the question. Then it calls again.
    for _ in range(20):
        pipe = kernel32.CreateFileW(rf"\\.\pipe\{name}", 0x80000000, 0, None, 3, 0, None)
        if pipe != wintypes.HANDLE(-1).value:
            found = kernel32.GetNamedPipeServerProcessId(pipe, ctypes.byref(pid))
            kernel32.CloseHandle(pipe)
            if found and pid.value:
                return pid.value
        time.sleep(0.05)
    return 0


def of_this_session(pid: int) -> bool:
    """Whether a program was opened by the person in front of the screen. Another account could take the name first."""
    if not WINDOWS or not pid:
        return True  # There is nothing to compare, and opening twice over the same data is worse.
    import ctypes

    found, own = ctypes.c_ulong(), ctypes.c_ulong()
    session = ctypes.WinDLL("kernel32").ProcessIdToSessionId
    known = session(pid, ctypes.byref(found)) and session(os.getpid(), ctypes.byref(own))
    return not known or found.value == own.value


def version_in_name(pid: int) -> str:
    """The programs are given out as Taskfy-2.26.1.exe."""
    try:
        found = re.search(r"(\d+\.\d+\.\d+)", Path(psutil.Process(pid).exe()).name)
    except psutil.Error:
        return ""
    return found[1] if found else ""


class Farewell:
    """Asks the open Taskfy to close. Call `step` now and then until it answers something."""

    def __init__(self, running: Running, database: Path):
        self.running, self.database = running, database
        self._began = self._asked = 0.0
        self._before: tuple | None = None
        self._changed = False
        self._thread = 0  # The one of its window, which no longer exists after being closed.
        try:
            self._process = psutil.Process(running.pid)
        except psutil.Error:
            self._process = None

    def begin(self) -> None:
        self._began = time.monotonic()
        try:
            with self._open() as connection:
                self._before = connection.execute("SELECT value FROM app_settings WHERE key = ?", (STAY,)).fetchone()
                connection.execute(
                    "INSERT INTO app_settings (key, value, updated_at) VALUES (?, 'false', datetime('now')) "
                    "ON CONFLICT(key) DO UPDATE SET value = 'false'",
                    (STAY,),
                )
            self._changed = True
        except sqlite3.Error:
            logger.warning("Não foi possível preparar o Taskfy aberto para sair", exc_info=True)

    def step(self) -> str:
        """`gone`, `stuck`, or empty while it is still closing."""
        if not self._process or not self._process.is_running():
            self.end()
            return "gone"
        now = time.monotonic()
        if now - self._began > PATIENCE:
            self.end()
            return "stuck"
        if self._changed and now - self._asked > 1:
            # Closing the window saves and leaves. Only then the program, which stayed without a window, is told to end.
            self._asked = now
            if self._thread:
                self._end_thread()
            else:
                self._close_window()
        return ""

    def end(self) -> None:
        """The preference goes back to what it was."""
        if not self._changed:
            return
        try:
            with self._open() as connection:
                if self._before:
                    connection.execute("UPDATE app_settings SET value = ? WHERE key = ?", (self._before[0], STAY))
                else:
                    connection.execute("DELETE FROM app_settings WHERE key = ?", (STAY,))
            self._changed = False
        except sqlite3.Error:
            logger.exception("A preferência de ficar ao lado do relógio não voltou ao que era")

    @contextlib.contextmanager
    def _open(self):
        # Not through the services of this version, which could change the format of data still in use.
        connection = sqlite3.connect(f"{self.database.as_uri()}?mode=rw", uri=True, timeout=5)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _end_thread(self) -> None:
        import ctypes
        from ctypes import wintypes

        post = ctypes.WinDLL("user32").PostThreadMessageW
        post.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        post(self._thread, _QUIT, 0, 0)

    def _close_window(self) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32")
        Visit = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # noqa: N806
        user32.EnumWindows.argtypes = [Visit, wintypes.LPARAM]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.GetClassNameW.argtypes = user32.GetWindowTextW.argtypes

        def visit(handle: int, _extra: int) -> bool:
            pid = wintypes.DWORD()
            thread = user32.GetWindowThreadProcessId(handle, ctypes.byref(pid))
            if pid.value != self.running.pid:
                return True
            title, kind = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(64)
            user32.GetWindowTextW(handle, title, 64)
            user32.GetClassNameW(handle, kind, 64)
            if title.value == "Taskfy" and kind.value.startswith("Qt"):
                user32.PostMessageW(handle, _CLOSE, 0, 0)
                self._thread = thread
            return True

        user32.EnumWindows(Visit(visit), 0)
