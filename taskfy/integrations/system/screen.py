"""The image of a screen of this computer, taken many times a second, and the changes between two images.

Only public functions of Windows are used. They cannot see the lock screen nor the administrator prompt, which Windows
draws apart so that no program reaches them.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from ctypes import byref, c_int, c_uint32, c_void_p, wintypes
from dataclasses import dataclass

import numpy as np

from taskfy.core.errors import TaskfyError

WINDOWS = sys.platform == "win32"
TILE = 32
_COPY = 0x00CC0020
_DESKTOP_READ = 0x0001
# Of the token of a process.
_QUERY_LIMITED, _TOKEN_QUERY, _ELEVATION = 0x1000, 0x0008, 20
_DENIED = 5
_POINTERS = {
    32512: "arrow", 32513: "text", 32514: "wait", 32515: "cross", 32649: "hand", 32650: "busy", 32648: "no",
    32646: "move", 32644: "sides", 32645: "ends", 32642: "falling", 32643: "rising",
}  # fmt: skip
SAME = object()  # What a grabber answers when nothing changed since its last image.


@dataclass(frozen=True)
class Monitor:
    x: int
    y: int
    width: int
    height: int
    main: bool = False


class _Info(ctypes.Structure):
    _fields_ = (("size", wintypes.DWORD), ("area", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD))


class _Cursor(ctypes.Structure):
    _fields_ = (("size", wintypes.DWORD), ("flags", wintypes.DWORD), ("handle", c_void_p), ("spot", wintypes.POINT))


class _Bitmap(ctypes.Structure):
    _fields_ = (
        ("size", c_uint32), ("width", c_int), ("height", c_int), ("planes", wintypes.WORD), ("bits", wintypes.WORD),
        ("compression", c_uint32), ("bytes", c_uint32), ("x", c_int), ("y", c_int), ("used", c_uint32),
        ("important", c_uint32), ("colors", c_uint32 * 3),
    )  # fmt: skip


def _user32() -> ctypes.WinDLL:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.GetDC.argtypes, user32.GetDC.restype = [wintypes.HWND], wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.GetMonitorInfoW.argtypes = [c_void_p, ctypes.POINTER(_Info)]
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.OpenInputDesktop.restype = c_void_p
    user32.CloseDesktop.argtypes = [c_void_p]
    user32.GetCursorInfo.argtypes = [ctypes.POINTER(_Cursor)]
    user32.LoadCursorW.argtypes, user32.LoadCursorW.restype = [c_void_p, c_void_p], c_void_p
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    return user32


def _gdi32() -> ctypes.WinDLL:
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.POINTER(_Bitmap), wintypes.UINT, ctypes.POINTER(c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]  # fmt: skip
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [wintypes.HDC, c_void_p], c_void_p
    gdi32.DeleteObject.argtypes = [c_void_p]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.BitBlt.argtypes = [wintypes.HDC, c_int, c_int, c_int, c_int, wintypes.HDC, c_int, c_int, wintypes.DWORD]
    return gdi32


def monitors() -> list[Monitor]:
    """In pixels of the whole desktop, the main one first and the others from left to right."""
    if not WINDOWS:
        return []
    user32 = _user32()
    found: list[Monitor] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, c_void_p, wintypes.HDC, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    def add(handle, _dc, _area, _value):
        info = _Info(size=ctypes.sizeof(_Info))
        if user32.GetMonitorInfoW(handle, byref(info)):
            area = info.area
            found.append(
                Monitor(area.left, area.top, area.right - area.left, area.bottom - area.top, bool(info.flags & 1))
            )
        return True

    user32.EnumDisplayMonitors(None, None, add, 0)
    return sorted(found, key=lambda one: (not one.main, one.x, one.y))


def cursor() -> tuple[int, int] | None:
    """Where the mouse is, in pixels of the whole desktop."""
    point = wintypes.POINT()
    if WINDOWS and _user32().GetCursorPos(byref(point)):
        return point.x, point.y
    return None


def pointer() -> str:
    """The drawing of the mouse, among the ones that every system has. Any other counts as the arrow."""
    if not WINDOWS:
        return "arrow"
    user32 = _user32()
    now = _Cursor(size=ctypes.sizeof(_Cursor))
    if not user32.GetCursorInfo(byref(now)) or not now.handle:
        return "arrow"
    for number, name in _POINTERS.items():
        # Windows keeps one of each and gives the same back, even after the person changes the drawings.
        if user32.LoadCursorW(None, c_void_p(number)) == now.handle:
            return name
    return "arrow"


def out_of_reach() -> bool:
    """Whether the lock screen or the administrator prompt is in front. No program sees or touches them."""
    if not WINDOWS:
        return False
    user32 = _user32()
    desktop = user32.OpenInputDesktop(0, False, _DESKTOP_READ)
    if not desktop:
        return True
    user32.CloseDesktop(desktop)
    return False


def own_processes() -> set[int]:
    return {os.getpid()}


def owner_at(x: int, y: int) -> int:
    """The program whose window is at this point of the whole desktop, or 0."""
    if not WINDOWS:
        return 0
    user32 = _user32()
    user32.WindowFromPoint.argtypes, user32.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
    return _owner(user32, user32.WindowFromPoint(wintypes.POINT(x, y)))


def front_owner() -> int:
    """The program that receives what is typed, or 0."""
    if not WINDOWS:
        return 0
    user32 = _user32()
    return _owner(user32, user32.GetForegroundWindow())


def _owner(user32, handle) -> int:
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(handle, byref(process))
    return process.value


def front_is_administrator() -> bool:
    """Whether the front window has more power than Taskfy. Windows ignores what Taskfy types and clicks there."""
    if not WINDOWS or ctypes.WinDLL("shell32").IsUserAnAdmin():
        return False
    user32 = _user32()
    process = wintypes.DWORD()
    user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), byref(process))
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes, kernel32.OpenProcess.restype = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], c_void_p
    kernel32.CloseHandle.argtypes = [c_void_p]
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [c_void_p, wintypes.DWORD, ctypes.POINTER(c_void_p)]
    advapi32.GetTokenInformation.argtypes = [c_void_p, c_int, c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    handle = kernel32.OpenProcess(_QUERY_LIMITED, False, process.value)
    if not handle:
        return False
    token = c_void_p()
    try:
        if not advapi32.OpenProcessToken(handle, _TOKEN_QUERY, byref(token)):
            return ctypes.get_last_error() == _DENIED
        elevated, size = wintypes.DWORD(), wintypes.DWORD()
        try:
            advapi32.GetTokenInformation(token, _ELEVATION, byref(elevated), 4, byref(size))
        finally:
            kernel32.CloseHandle(token)
        return bool(elevated.value)
    finally:
        kernel32.CloseHandle(handle)


def stay_awake() -> None:
    """Restart the count that turns the screen off. Someone is watching from another device."""
    if WINDOWS:
        ctypes.WinDLL("kernel32").SetThreadExecutionState(0x00000002 | 0x00000001)


class Grabber:
    """Copies one monitor to memory. Each one belongs to a single thread at a time."""

    def __init__(self, monitor: Monitor):
        self.monitor = monitor
        self._gdi = _gdi32()
        self._user = _user32()
        info = _Bitmap(size=40, width=monitor.width, height=-monitor.height, planes=1, bits=32)
        place = c_void_p()
        self._memory = self._gdi.CreateCompatibleDC(None)
        self._bitmap = self._gdi.CreateDIBSection(self._memory, byref(info), 0, byref(place), None, 0)
        if not self._bitmap:
            self._gdi.DeleteDC(self._memory)
            raise TaskfyError("Não foi possível ver a tela deste computador.")
        self._before = self._gdi.SelectObject(self._memory, self._bitmap)
        size = monitor.width * monitor.height * 4
        self._pixels = np.frombuffer((ctypes.c_ubyte * size).from_address(place.value), np.uint8)

    def grab(self) -> np.ndarray | None:
        """Height x width x 4, in blue, green, red. It is reused by the next call. None when Windows refuses."""
        if not self._bitmap:
            return None
        one = self.monitor
        screen = self._user.GetDC(None)
        try:
            done = self._gdi.BitBlt(
                self._memory, 0, 0, one.width, one.height, screen, one.x, one.y, _COPY
            )
        finally:
            self._user.ReleaseDC(None, screen)
        self._gdi.GdiFlush()
        return self._pixels.reshape(one.height, one.width, 4) if done else None

    def close(self) -> None:
        if self._bitmap:
            self._pixels = np.zeros(0, np.uint8)
            self._gdi.SelectObject(self._memory, self._before)
            self._gdi.DeleteObject(self._bitmap)
            self._gdi.DeleteDC(self._memory)
            self._bitmap = None


def open_grabber(monitor: Monitor):
    """The one that asks the graphics card for what changed, or the common one where that does not work."""
    from taskfy.integrations.system.duplication import Duplicator

    try:
        return Duplicator(monitor)
    except OSError:
        return Grabber(monitor)


# What goes over the network


def changed_tiles(before: np.ndarray, now: np.ndarray) -> np.ndarray:
    """True for each square of TILE pixels that is different."""
    height, width = now.shape[:2]
    rows, columns = -(-height // TILE), -(-width // TILE)
    # Four bytes at a time are compared much faster than one by one.
    different = before.view(np.uint32)[..., 0] != now.view(np.uint32)[..., 0]
    full = np.zeros((rows * TILE, columns * TILE), bool)
    full[:height, :width] = different
    return full.reshape(rows, TILE, columns, TILE).any(axis=(1, 3))


def areas(tiles: np.ndarray, width: int, height: int) -> list[tuple[int, int, int, int]]:
    """Few rectangles (x, y, width, height) that cover the marked squares."""
    if tiles.mean() > 0.6:
        return [(0, 0, width, height)]
    open_runs: dict[tuple[int, int], int] = {}
    found = []
    for row in range(tiles.shape[0] + 1):
        runs = set()
        if row < tiles.shape[0]:
            edges = np.flatnonzero(np.diff(np.concatenate(([0], tiles[row].astype(np.int8), [0]))))
            runs = {(int(a), int(b)) for a, b in zip(edges[::2], edges[1::2], strict=True)}
        for run in [known for known in open_runs if known not in runs]:
            top = open_runs.pop(run)
            x, y = run[0] * TILE, top * TILE
            found.append((x, y, min(run[1] * TILE, width) - x, min(row * TILE, height) - y))
        for run in runs:
            open_runs.setdefault(run, row)
    return found


def pack(header: dict, pieces: list[bytes]) -> bytes:
    """The size of the header in 4 bytes, the header in JSON and the pieces one after the other."""
    text = json.dumps(header, ensure_ascii=False, separators=(",", ":")).encode()
    return b"".join((len(text).to_bytes(4, "big"), text, *pieces))


def unpack(data: bytes) -> tuple[dict, bytes]:
    size = int.from_bytes(data[:4], "big")
    return json.loads(data[4 : 4 + size]), data[4 + size :]
