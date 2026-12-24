"""Puts the window of another program inside a window of Taskfy, and gives it back.

The program keeps running by itself: only its window changes place. Everything here answers at once.
"""

from __future__ import annotations

import ctypes
import sys
from ctypes import byref, c_int, c_ssize_t, wintypes

AVAILABLE = sys.platform == "win32"
# A frame, a title, buttons and the states of a window that stands alone.
_ALONE = 0x80CF0000 | 0x20000000 | 0x01000000
_CHILD, _STYLE = 0x40000000, -16
_KEEP_PLACE, _REFRAME = 0x0001 | 0x0002, 0x0004 | 0x0010 | 0x0020  # no activation, no change of order, new frame
_HIDE, _SHOW, _CLOSE = 0, 5, 0x0010
_READ_ICON, _WRITE_ICON = 0x007F, 0x0080
_NOTICE, _PRESSES = 0x0210, (0x0201, 0x0204, 0x0207)
_CALLBACK = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM) if AVAILABLE else None


def _user32() -> ctypes.WinDLL:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    window = wintypes.HWND
    user32.IsWindow.argtypes = user32.SetFocus.argtypes = [window]
    user32.SetParent.argtypes, user32.SetParent.restype = [window, window], window
    user32.GetWindowLongPtrW.argtypes, user32.GetWindowLongPtrW.restype = [window, c_int], c_ssize_t
    user32.SetWindowLongPtrW.argtypes, user32.SetWindowLongPtrW.restype = [window, c_int, c_ssize_t], c_ssize_t
    user32.SetWindowPos.argtypes = [window, window, c_int, c_int, c_int, c_int, wintypes.UINT]
    user32.ShowWindowAsync.argtypes = [window, c_int]
    user32.SendMessageW.argtypes = [window, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = c_ssize_t
    user32.PostMessageW.argtypes = [window, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetWindowTextW.argtypes = user32.GetClassNameW.argtypes = [window, wintypes.LPWSTR, c_int]
    user32.GetWindowThreadProcessId.argtypes = [window, ctypes.POINTER(wintypes.DWORD)]
    return user32


def find(process: int) -> int:
    """The main window of a program, even before it appears on the screen. 0 while there is none."""
    user32, found = _user32(), []

    def look(handle: int, _extra: int) -> bool:
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(handle, byref(owner))
        if owner.value == process:
            kind, title = ctypes.create_unicode_buffer(64), ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(handle, kind, 64)
            user32.GetWindowTextW(handle, title, 128)
            # The other windows of these programs are helpers that the person never sees.
            if kind.value == "Window Class" and title.value and "bootstrap" not in title.value:
                found.append(handle)
        return not found

    user32.EnumWindows(_CALLBACK(look), 0)
    return found[0] if found else 0


def icons(window: int) -> tuple[int, int]:
    """The small and the large icon of a window of Taskfy."""
    user32 = _user32()
    return user32.SendMessageW(window, _READ_ICON, 0, 0), user32.SendMessageW(window, _READ_ICON, 1, 0)


def keep_icons(window: int, wanted: tuple[int, int]) -> None:
    """The programs put their icon in the active window when they start, and that window is the one of Taskfy."""
    user32 = _user32()
    for size, (icon, now) in enumerate(zip(wanted, icons(window), strict=True)):
        if icon != now:
            user32.SendMessageW(window, _WRITE_ICON, size, icon)


def alive(handle: int) -> bool:
    return bool(_user32().IsWindow(handle))


def bring_in(handle: int, room: int, width: int, height: int) -> None:
    user32 = _user32()
    _make_child(user32, handle)
    user32.SetParent(handle, room)
    fit(handle, width, height)


def keep_in(handle: int) -> bool:
    """The program puts its frame back when it changes state. Take it off again; True when it was needed."""
    user32 = _user32()
    style = user32.GetWindowLongPtrW(handle, _STYLE) & 0xFFFFFFFF
    if style & _CHILD and not style & _ALONE:
        return False
    _make_child(user32, handle)
    return True


def _make_child(user32, handle: int) -> None:
    style = user32.GetWindowLongPtrW(handle, _STYLE) & 0xFFFFFFFF
    user32.SetWindowLongPtrW(handle, _STYLE, style & ~_ALONE | _CHILD)


def fit(handle: int, width: int, height: int) -> None:
    _user32().SetWindowPos(handle, None, 0, 0, width, height, _REFRAME)


def focus(handle: int) -> None:
    _user32().SetFocus(handle)


def ask_to_close(handle: int) -> None:
    """The same as the X of the window: the program asks about what was not saved."""
    _user32().PostMessageW(handle, _CLOSE, 0, 0)


def send_out(handle: int) -> None:
    """Make it a window of its own again, out of sight."""
    user32 = _user32()
    user32.ShowWindowAsync(handle, _HIDE)
    user32.SetParent(handle, None)
    style = user32.GetWindowLongPtrW(handle, _STYLE) & 0xFFFFFFFF
    user32.SetWindowLongPtrW(handle, _STYLE, style & ~_CHILD & ~0x80000000 | 0x00CF0000)
    user32.SetWindowPos(handle, None, 80, 60, 1200, 760, _REFRAME)


def show(handle: int) -> None:
    _user32().ShowWindowAsync(handle, _SHOW)


def was_pressed(message: int) -> bool:
    """Whether a message of Windows tells that the mouse was pressed on the window of the program."""
    found = wintypes.MSG.from_address(message)
    return found.message == _NOTICE and found.wParam & 0xFFFF in _PRESSES
