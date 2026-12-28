"""The graphics card of this computer, and whether another person is using the computer now."""

from __future__ import annotations

import ctypes
import re
import sys
from contextlib import suppress
from dataclasses import dataclass

ADAPTERS = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
MEMORY = "HardwareInformation.qwMemorySize"
GIGABYTE = 1024**3


@dataclass(frozen=True)
class Card:
    name: str
    memory: float  # Of its own, in GB. The one inside a processor only says what it reserved.


def best_card() -> Card | None:
    """The card with the most memory, as its driver wrote in the registry. Windows asks for no permission to read it."""
    if not sys.platform.startswith("win"):
        return None
    import winreg

    found = []
    with suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, ADAPTERS) as adapters:
        for index in range(winreg.QueryInfoKey(adapters)[0]):
            name = winreg.EnumKey(adapters, index)
            if not re.fullmatch(r"\d{4}", name):
                continue
            with suppress(OSError), winreg.OpenKey(adapters, name) as adapter:
                memory = winreg.QueryValueEx(adapter, MEMORY)[0]
                if isinstance(memory, bytes):  # Some drivers write the number as raw bytes.
                    memory = int.from_bytes(memory, "little")
                found.append(Card(str(winreg.QueryValueEx(adapter, "DriverDesc")[0]), memory / GIGABYTE))
    return max(found, key=lambda card: card.memory, default=None)


class _Session(ctypes.Structure):
    _fields_ = (("id", ctypes.c_uint32), ("station", ctypes.c_wchar_p), ("state", ctypes.c_int))


def used_by_another() -> bool:
    """Whether the screen is with another user of Windows, while this one stays signed in behind."""
    if not sys.platform.startswith("win"):
        return False
    with suppress(OSError, AttributeError):
        own = ctypes.c_uint32()
        kernel, terminal = ctypes.WinDLL("kernel32"), ctypes.WinDLL("wtsapi32")
        kernel.ProcessIdToSessionId(kernel.GetCurrentProcessId(), ctypes.byref(own))
        sessions, count = ctypes.POINTER(_Session)(), ctypes.c_uint32()
        if not terminal.WTSEnumerateSessionsW(None, 0, 1, ctypes.byref(sessions), ctypes.byref(count)):
            return False
        try:
            active = {sessions[index].id for index in range(count.value) if sessions[index].state == 0}
        finally:
            terminal.WTSFreeMemory(sessions)
        return bool(active) and own.value not in active
    return False
