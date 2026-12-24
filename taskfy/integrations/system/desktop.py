"""The open windows of this computer: list them, bring one forward, minimize it and ask it to close.

Any part of the program may use these functions. They wait for other programs, so call them outside the
interface thread. Like `control`, they act on the real computer, so the tests replace them.
"""

from __future__ import annotations

import ctypes
import os
import sys
import time
from ctypes import byref, c_int, c_void_p, wintypes

import psutil

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError

WINDOWS = sys.platform == "win32"
ASK_SECONDS = 2.0
_OWNER, _EX_STYLE, _TOOL, _APP, _CLOAKED = 4, -20, 0x80, 0x40000, 14
_RESTORE, _MINIMIZE, _CLOSE = 9, 6, 0x10
_SHELL = ("Progman", "WorkerW", "Shell_TrayWnd")


def _user32() -> ctypes.WinDLL:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    for name in ("IsWindow", "IsWindowVisible", "IsIconic", "GetWindowTextLengthW", "SetForegroundWindow"):
        getattr(user32, name).argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes, user32.GetWindow.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowLongW.argtypes = [wintypes.HWND, c_int]
    user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.ShowWindowAsync.argtypes = [wintypes.HWND, c_int]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    return user32


def _process(user32, handle: int) -> int:
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, byref(process))
    return process.value


def _on_taskbar(user32, handle: int) -> bool:
    """The same windows the person sees in the taskbar, without the hidden ones that programs keep."""
    if not user32.IsWindowVisible(handle) or not user32.GetWindowTextLengthW(handle):
        return False
    style = user32.GetWindowLongW(handle, _EX_STYLE)
    if style & _TOOL or (user32.GetWindow(handle, _OWNER) and not style & _APP):
        return False
    kind = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(handle, kind, 64)
    # Suspended Store programs and windows of other virtual desktops stay "visible", but cloaked.
    cloaked = c_int()
    ctypes.WinDLL("dwmapi").DwmGetWindowAttribute(c_void_p(handle), _CLOAKED, byref(cloaked), 4)
    return kind.value not in _SHELL and not cloaked.value


def list_windows() -> list[dict]:
    """`id`, `title`, `program`, `active`, `minimized` and `own` (a window of this Taskfy), the front one first."""
    if not WINDOWS:
        return []
    user32 = _user32()
    handles: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def add(handle, _value):
        if _on_taskbar(user32, handle):
            handles.append(handle)
        return True

    user32.EnumWindows(add, 0)
    front = user32.GetForegroundWindow()
    found = []
    for handle in handles:
        title = ctypes.create_unicode_buffer(256)
        user32.GetWindowTextW(handle, title, 256)
        process = _process(user32, handle)
        try:
            program = psutil.Process(process).name().removesuffix(".exe")
        except (psutil.Error, ValueError):
            program = ""
        found.append(
            {
                # Windows reuses the number of a closed window. With the process it cannot become another one.
                "id": f"{handle}-{process}",
                "title": title.value,
                "program": program,
                "active": handle == front,
                "minimized": bool(user32.IsIconic(handle)),
                "own": process == os.getpid(),
            }
        )
    return found


def _find(window_id: str) -> tuple[ctypes.WinDLL, int, int]:
    if not WINDOWS:
        raise ValidationError("Este computador não deixa mexer nas janelas.")
    handle, _, process = str(window_id).partition("-")
    if handle.isdecimal() and process.isdecimal() and 0 < int(handle) < 2**63:
        user32 = _user32()
        if _process(user32, int(handle)) == int(process) and _on_taskbar(user32, int(handle)):
            return user32, int(handle), int(process)
    raise NotFoundError("Esta janela não está mais aberta.")


def focus_window(window_id: str) -> None:
    user32, handle, _process_id = _find(window_id)
    if user32.IsIconic(handle):
        user32.ShowWindowAsync(handle, _RESTORE)
    # Windows only lets the program that received the last input change the front window. A movement of zero counts.
    user32.mouse_event(1, 0, 0, 0, 0)
    if not user32.SetForegroundWindow(handle):
        raise TaskfyError("O Windows não deixou trazer esta janela para a frente.")


def minimize_window(window_id: str) -> None:
    user32, handle, _process_id = _find(window_id)
    if not user32.ShowWindowAsync(handle, _MINIMIZE):
        raise TaskfyError("O Windows não deixou minimizar esta janela.")


def close_window(window_id: str) -> bool:
    """Ask it to close, as the X of the window does. False if it is still open, usually asking whether to save."""
    user32, handle, process = _find(window_id)
    if process == os.getpid():
        raise ValidationError("Fechar o Taskfy cortaria o controle deste computador.")
    if not user32.PostMessageW(handle, _CLOSE, 0, 0):
        raise TaskfyError("O Windows não deixou fechar esta janela. O programa pode estar aberto como administrador.")
    until = time.monotonic() + ASK_SECONDS
    while time.monotonic() < until:
        if not user32.IsWindow(handle) or not user32.IsWindowVisible(handle):
            return True
        time.sleep(0.05)
    return False


ACTIONS = {"focus": focus_window, "minimize": minimize_window, "close": close_window}
