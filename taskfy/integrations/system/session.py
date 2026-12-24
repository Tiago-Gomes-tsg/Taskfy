"""Whether the screen of this computer is locked."""

from __future__ import annotations

import ctypes
import sys
from ctypes import byref, c_int, c_long, c_ulong, c_void_p

_SESSION_INFO_EX = 25


class _Info(ctypes.Structure):
    # WTSINFOEXW up to SessionFlags. The union after Level holds 64-bit numbers, so it starts at byte 8.
    _fields_ = (("level", c_ulong), ("_gap", c_ulong), ("session", c_ulong), ("state", c_int), ("flags", c_long))


def is_locked() -> bool:
    if sys.platform != "win32":
        return False
    try:
        windows = ctypes.WinDLL("wtsapi32")
        query = windows.WTSQuerySessionInformationW
        query.argtypes = [c_void_p, c_ulong, c_int, ctypes.POINTER(c_void_p), ctypes.POINTER(c_ulong)]
        windows.WTSFreeMemory.argtypes = [c_void_p]
        found, size = c_void_p(), c_ulong()
        if not query(None, 0xFFFFFFFF, _SESSION_INFO_EX, byref(found), byref(size)):
            return False
        try:
            return size.value >= ctypes.sizeof(_Info) and ctypes.cast(found, ctypes.POINTER(_Info)).contents.flags == 0
        finally:
            windows.WTSFreeMemory(found)
    except OSError:
        return False
