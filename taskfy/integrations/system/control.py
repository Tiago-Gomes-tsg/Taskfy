"""What another device of the person may do with this computer: sound, media keys, programs and power.

Everything here acts on the real computer, so the tests replace this module's functions.
"""

from __future__ import annotations

import ctypes
import json
import logging
import subprocess
import sys
from contextlib import suppress
from ctypes import POINTER, byref, c_float, c_int, c_uint32, c_void_p

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.integrations.cyber.windows import powershell

logger = logging.getLogger(__name__)
WINDOWS = sys.platform == "win32"
MEDIA_KEYS = {"media_next": 0xB0, "media_previous": 0xB1, "media_toggle": 0xB3}
LIST_PROGRAMS = (
    "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false\n"
    "ConvertTo-Json -Compress @(Get-StartApps | Select-Object Name, AppID)"
)
UNWANTED = ("desinstal", "uninstall", "remover ")


# Sound of the whole computer, through Core Audio


class _Guid(ctypes.Structure):
    _fields_ = (("data", ctypes.c_ubyte * 16),)

    @classmethod
    def of(cls, text: str) -> _Guid:
        from uuid import UUID

        return cls((ctypes.c_ubyte * 16)(*UUID(text).bytes_le))


_ENUMERATOR = "bcde0395-e52f-467c-8e3d-c4579291692e"
_IENUMERATOR = "a95664d2-9614-4f35-a746-de8db63617e6"
_IVOLUME = "5cdf2c82-841e-4546-9722-0cf74078229a"


def _call(pointer: c_void_p, position: int, types: tuple, *values) -> None:
    """Call a COM method by its position in the interface."""
    table = ctypes.cast(pointer, POINTER(POINTER(c_void_p))).contents
    method = ctypes.WINFUNCTYPE(ctypes.HRESULT, c_void_p, *types)(table[position])
    method(pointer, *values)


def _release(pointer: c_void_p) -> None:
    if pointer:
        table = ctypes.cast(pointer, POINTER(POINTER(c_void_p))).contents
        ctypes.WINFUNCTYPE(c_uint32, c_void_p)(table[2])(pointer)


class _Volume:
    """The default output. It is opened for each use, because it changes when headphones are plugged in."""

    def __enter__(self) -> c_void_p:
        ole = ctypes.OleDLL("ole32")
        self._ole, self._mine = ole, ctypes.WinDLL("ole32").CoInitializeEx(None, 0) >= 0
        enumerator, device, self._volume = c_void_p(), c_void_p(), c_void_p()
        try:
            ole.CoCreateInstance(
                byref(_Guid.of(_ENUMERATOR)), None, 1, byref(_Guid.of(_IENUMERATOR)), byref(enumerator)
            )
            _call(enumerator, 4, (c_int, c_int, POINTER(c_void_p)), 0, 1, byref(device))
            _call(
                device,
                3,
                (POINTER(_Guid), c_uint32, c_void_p, POINTER(c_void_p)),
                byref(_Guid.of(_IVOLUME)),
                1,
                None,
                byref(self._volume),
            )
        except OSError:
            self._close()
            raise
        finally:
            _release(device)
            _release(enumerator)
        return self._volume

    def __exit__(self, *_error) -> None:
        _release(self._volume)
        self._close()

    def _close(self) -> None:
        if self._mine:
            ctypes.WinDLL("ole32").CoUninitialize()


def sound() -> dict | None:
    """Volume from 0 to 100 and whether it is muted. None without a sound output."""
    if not WINDOWS:
        return None
    level, muted = c_float(), c_int()
    try:
        with _Volume() as volume:
            _call(volume, 9, (POINTER(c_float),), byref(level))
            _call(volume, 15, (POINTER(c_int),), byref(muted))
    except OSError:
        return None
    return {"volume": round(level.value * 100), "muted": bool(muted.value)}


def set_volume(value: int) -> None:
    _change_sound(7, (c_float, c_void_p), max(0, min(100, value)) / 100, None)


def set_muted(muted: bool) -> None:
    _change_sound(14, (c_int, c_void_p), int(muted), None)


def _change_sound(position: int, types: tuple, *values) -> None:
    try:
        if not WINDOWS:
            raise OSError
        with _Volume() as volume:
            _call(volume, position, types, *values)
    except OSError as exc:
        raise TaskfyError("Este computador não tem uma saída de som ligada.") from exc


def press_media_key(name: str) -> None:
    """The same as the key of the keyboard: it reaches the browser, Spotify or whatever is playing."""
    if not WINDOWS:
        raise TaskfyError("Este computador não aceita as teclas de mídia.")
    user32 = ctypes.WinDLL("user32")
    user32.keybd_event(MEDIA_KEYS[name], 0, 1, 0)
    user32.keybd_event(MEDIA_KEYS[name], 0, 3, 0)


# Programs


def programs() -> list[dict]:
    """The programs of the Start menu. It takes about a second."""
    if not WINDOWS:
        return []
    try:
        found = json.loads(powershell(LIST_PROGRAMS, timeout=30))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        logger.warning("A lista de programas não respondeu.", exc_info=True)
        return []
    listed = {
        str(item["AppID"]): {"id": str(item["AppID"]), "name": str(item["Name"])}
        for item in found
        if item.get("Name")
        and item.get("AppID")
        and "://" not in item["AppID"]
        and not item["Name"].casefold().startswith(UNWANTED)
    }
    return sorted(listed.values(), key=lambda item: item["name"].casefold())


def open_program(app_id: str) -> None:
    """`app_id` must come from `programs`."""
    try:
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app_id}"])
    except OSError as exc:
        raise TaskfyError("Não foi possível abrir este programa.") from exc


# Power


def power_actions() -> list[str]:
    if not WINDOWS:
        return []
    can_sleep = False
    with suppress(OSError):
        can_sleep = bool(ctypes.WinDLL("powrprof").IsPwrSuspendAllowed())
    return ["lock", *(["sleep"] if can_sleep else []), "restart", "shutdown"]


def do_power(action: str) -> None:
    if action not in power_actions():
        raise ValidationError("Este computador não aceita esta ação.")
    if action == "lock":
        done = ctypes.WinDLL("user32").LockWorkStation()
    elif action == "sleep":
        done = ctypes.WinDLL("powrprof").SetSuspendState(0, 0, 0)
    else:
        # Without a waiting time Windows does not force: a program with unsaved work can still hold it.
        flag = "/r" if action == "restart" else "/s"
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        done = subprocess.run(["shutdown.exe", flag, "/t", "0"], creationflags=flags).returncode == 0
    if not done:
        raise TaskfyError("O Windows não aceitou esta ação.")
