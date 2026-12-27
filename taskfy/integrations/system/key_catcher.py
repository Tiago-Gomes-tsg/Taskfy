"""The few keys that Windows keeps for itself, such as Win and Alt+Tab, while the person uses another computer here.

It is on only while the screen of the other computer has the keyboard. Nothing is written down: each key either goes on
its way or becomes one event for that screen. Ctrl+Alt+Del and Win+L always stay with Windows.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from collections.abc import Callable
from ctypes import c_int, c_long, c_ssize_t, c_void_p, wintypes

logger = logging.getLogger(__name__)
_KEYBOARD, _QUIT = 13, 0x0012
_ALT_DOWN, _GOES_UP = 0x20, 0x80
_CONTROL = 0x11
WIN = (0x5B, 0x5C)
WITH_ALT = {0x09: "Tab", 0x1B: "Escape", 0x73: "F4", 0x20: "Space"}
Told = Callable[[str, bool, tuple], None]  # The key, whether it went down, and what is held with it.


class Chooser:
    """Decides what is taken. What went down here has to go up here too."""

    def __init__(self):
        self._taken: dict[int, str] = {}

    def look(self, code: int, down: bool, alt: bool, control: bool) -> tuple[str, bool, tuple] | None:
        if not down:
            name = self._taken.pop(code, "")
            return (name, False, ()) if name else None
        held = tuple(name for name, on in (("Control", control), ("Alt", alt)) if on)
        if code in WIN:
            name = "Win"
        elif code == 0x2C:
            name = "PrintScreen"
        elif alt and code in WITH_ALT:
            name = WITH_ALT[code]
        elif control and code == 0x1B:
            name = "Escape"  # The menu of Windows, or its task manager.
        else:
            return None
        self._taken[code] = name
        return name, True, held


class _Key(ctypes.Structure):
    _fields_ = (("code", wintypes.DWORD), ("scan", wintypes.DWORD), ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("extra", c_void_p))  # fmt: skip


class KeyCatcher:
    def __init__(self, told: Told):
        self._told = told
        self._thread: threading.Thread | None = None
        self._id = 0
        self._ready = threading.Event()

    def start(self) -> None:
        if sys.platform != "win32" or self._thread:
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="taskfy-teclas", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        thread, self._thread = self._thread, None
        if thread:
            self._ready.wait(1)
            ctypes.WinDLL("user32").PostThreadMessageW(self._id, _QUIT, 0, 0)
            thread.join(1)

    def _run(self) -> None:
        # Windows calls this in the thread that asked for it, that has to be quick and to read its messages.
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kind = ctypes.WINFUNCTYPE(c_ssize_t, c_int, wintypes.WPARAM, wintypes.LPARAM)
        user32.SetWindowsHookExW.argtypes = [c_int, kind, c_void_p, wintypes.DWORD]
        user32.SetWindowsHookExW.restype = c_void_p
        user32.CallNextHookEx.argtypes = [c_void_p, c_int, wintypes.WPARAM, wintypes.LPARAM]
        user32.CallNextHookEx.restype = c_ssize_t
        user32.UnhookWindowsHookEx.argtypes = [c_void_p]
        user32.GetAsyncKeyState.restype = ctypes.c_short
        user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
        user32.GetMessageW.restype = c_long
        chooser = Chooser()

        def look(number: int, what: int, place: int) -> int:
            if number == 0:
                try:
                    key = ctypes.cast(place, ctypes.POINTER(_Key)).contents
                    control = user32.GetAsyncKeyState(_CONTROL) < 0
                    found = chooser.look(key.code, not key.flags & _GOES_UP, bool(key.flags & _ALT_DOWN), control)
                    if found:
                        self._told(*found)
                        return 1
                except Exception:
                    logger.exception("Falha ao ler uma tecla")
            return user32.CallNextHookEx(None, number, what, place)

        callback = kind(look)
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # Without a queue, nobody could tell it to stop.
        self._id = ctypes.WinDLL("kernel32").GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(_KEYBOARD, callback, None, 0)
        self._ready.set()
        if not hook:
            logger.warning("O Windows não deixou usar as teclas dele na tela remota")
            return
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                pass
        finally:
            user32.UnhookWindowsHookEx(hook)
