"""The full access of the remote screen: administrator prompts, administrator windows and the lock screen.

Windows only gives them to a service. The person turns it on here, in the window of Windows that asks for the
administrator, and `packaging/acesso/TaskfyAcesso.cs` does the work. It trusts the signature of the device and not this
program, so whoever controls Taskfy does not get the administrator with it. See `docs/acesso-completo.md`.
"""

from __future__ import annotations

import base64
import ctypes
import json
import logging
import math
import os
import sys
import threading
import time
from collections.abc import Callable
from ctypes import byref, c_void_p, wintypes
from dataclasses import dataclass, field
from pathlib import Path

from taskfy.core.errors import TaskfyError
from taskfy.integrations.system import administrator

logger = logging.getLogger(__name__)
WINDOWS = sys.platform == "win32"
VERSION = "1"  # The one of `TaskfyAcesso.cs`.
PIPE = r"\\.\pipe\taskfy-acesso"
PLACE = r"SOFTWARE\Taskfy\Acesso"
# Whoever else could have made a pipe with this name would get what the device types.
OWNERS = ("S-1-5-18", "S-1-5-32-544")  # Windows itself and the administrators.
RETRY_SECONDS = 2
MOST_ANSWER = 100_000
MOST_IMAGE = 16384 * 16384 * 4
_READ_WRITE = 0x0012019B  # To read, write and see the owner. The general right to write also asks to create pipes.
_OPEN_EXISTING, _IDENTIFY_ONLY = 3, 0x00110000


@dataclass(frozen=True)
class State:
    installed: bool = False
    current: bool = True  # Whether it is the version that comes with this Taskfy.
    mine: bool = True  # Whether it is for the person who is using Windows now.
    keys: dict[str, str] = field(default_factory=dict)  # Each device that may, and its public key.


def program() -> Path | None:
    """The helper that came with Taskfy."""
    inside = getattr(sys, "_MEIPASS", None)
    folder = Path(inside) / "acesso" if inside else Path(__file__).resolve().parents[3] / "build" / "acesso"
    path = folder / "TaskfyAcesso.exe"
    return path if WINDOWS and path.is_file() else None


def state() -> State:
    """What the administrator wrote. Everyone may read it."""
    if not WINDOWS:
        return State()
    import winreg

    how = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PLACE, 0, how) as root:
            user, version = winreg.QueryValueEx(root, "Usuario")[0], winreg.QueryValueEx(root, "Versao")[0]
    except OSError:
        return State()
    keys: dict[str, str] = {}
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, PLACE + r"\Aparelhos", 0, how) as devices:
            for index in range(winreg.QueryInfoKey(devices)[0]):
                name = winreg.EnumKey(devices, index)
                with winreg.OpenKey(devices, name) as one:
                    keys[name] = str(winreg.QueryValueEx(one, "Chave")[0])
    except OSError:
        logger.info("Nenhum aparelho com acesso completo")
    mine = user == _own_sid()
    return State(True, version == VERSION, mine, keys if mine else {})


def turn_on(device_id: str, name: str, key: str) -> bool:
    """Opens the question of Windows and then the one of the helper. False when the person said no. It waits."""
    return _as_administrator("--ligar", device_id, base64.b64encode(name.encode()).decode(), key, _own_sid())


def turn_off() -> bool:
    return _as_administrator("--desligar")


def forget(device_id: str) -> bool:
    pipe = _Pipe.open()
    if not pipe:
        return False
    try:
        return "error" not in pipe.ask({"do": "esquecer", "device": device_id})[0]
    except OSError:
        return False
    finally:
        pipe.close()


class FullAccess:
    """The helper, during one visit of one device. When it is not there, everything goes on without it."""

    def __init__(self, device_id: str, key: str, on_stop: Callable[[], None]):
        self._device_id, self._key, self._on_stop = device_id, key, on_stop
        self._lock = threading.Lock()
        self._pipe: _Pipe | None = None
        self._tried = -math.inf
        self._closed = False
        self.challenge = ""

    def check(self) -> None:
        """Connects when the person turns it on in the middle of a visit, or when the helper comes back."""
        self._ask({"do": "ola"})

    def act(self, signed: dict) -> bool | None:
        """None when it was not the helper that did it."""
        answer = self._ask({
            "do": "mao", "device": self._device_id, "count": signed.get("count"), "text": signed.get("text"),
            "sign": signed.get("sign"),
        })  # fmt: skip
        if not answer or "done" not in answer[0]:
            return None
        return bool(answer[0]["done"])

    def picture(self, monitor):
        """The lock screen or the administrator prompt, and where the mouse is there. None when it cannot be seen."""
        import numpy as np

        answer = self._ask({"do": "tela", "x": monitor.x, "y": monitor.y, "w": monitor.width, "h": monitor.height})
        if not answer or not answer[0].get("secure") or len(answer[1]) != monitor.width * monitor.height * 4:
            return None
        spot = answer[0].get("cursor")
        image = np.frombuffer(answer[1], np.uint8).reshape(monitor.height, monitor.width, 4)
        return image, tuple(spot) if spot else None

    def forget(self, device_id: str) -> bool:
        answer = self._ask({"do": "esquecer", "device": device_id})
        return bool(answer) and "error" not in answer[0]

    def close(self) -> None:
        self._ask({"do": "soltar"}, connect=False)
        with self._lock:
            self._closed = True
            self._drop()

    def _drop(self) -> None:
        self.challenge = ""
        if self._pipe:
            self._pipe.close()
            self._pipe = None

    def _ask(self, question: dict, *, connect: bool = True) -> tuple[dict, bytes] | None:
        with self._lock:
            if self._closed:
                return None
            if not self._pipe:
                now = time.monotonic()
                if not connect or now - self._tried < RETRY_SECONDS:
                    return None
                self._tried = now
                if state().keys.get(self._device_id) != self._key:
                    return None
                self._pipe = _Pipe.open()
                if not self._pipe:
                    return None
            try:
                answer, body = self._pipe.ask(question)
            except OSError:
                logger.info("O acesso completo parou de responder")
                self._drop()
                return None
            self.challenge = str(answer.get("full") or "")
        if answer.get("error"):
            logger.warning("O acesso completo não conseguiu: %s", answer["error"])
        if answer.get("stopped"):
            self._on_stop()
        return answer, body


class _Pipe:
    """The conversation with the helper: a size, a question in JSON, and an answer in JSON followed by an image."""

    def __init__(self, file):
        self._file = file

    @classmethod
    def open(cls) -> _Pipe | None:
        file = _open_pipe(PIPE, OWNERS) if WINDOWS else None
        return cls(file) if file else None

    def ask(self, question: dict) -> tuple[dict, bytes]:
        data = json.dumps(question).encode()
        self._file.write(len(data).to_bytes(4, "little") + data)
        head, body = int.from_bytes(self._read(4), "little"), int.from_bytes(self._read(4), "little")
        if head > MOST_ANSWER or body > MOST_IMAGE:
            raise OSError("O acesso completo respondeu algo estranho.")
        answer = json.loads(self._read(head))
        return answer, self._read(body)

    def _read(self, size: int) -> bytes:
        data = bytearray(size)
        view, at = memoryview(data), 0
        while at < size:
            got = self._file.readinto(view[at:])
            if not got:
                raise OSError("O acesso completo fechou.")
            at += got
        return bytes(data)

    def close(self) -> None:
        self._file.close()


# Windows


def _open_pipe(name: str, owners: tuple[str, ...]):
    import msvcrt

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, c_void_p, wintypes.DWORD, wintypes.DWORD, c_void_p,
    ]  # fmt: skip
    kernel32.CreateFileW.restype = c_void_p
    kernel32.CloseHandle.argtypes = [c_void_p]
    handle = kernel32.CreateFileW(name, _READ_WRITE, 0, None, _OPEN_EXISTING, _IDENTIFY_ONLY, None)
    if handle in (None, c_void_p(-1).value):
        return None
    if _owner(handle) not in owners:
        logger.warning("Outro programa usa o nome do acesso completo")
        kernel32.CloseHandle(handle)
        return None
    return os.fdopen(msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY), "r+b", buffering=0)


def _text_of(sid) -> str:
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.ConvertSidToStringSidW.argtypes = [c_void_p, ctypes.POINTER(c_void_p)]
    text = c_void_p()
    if not advapi32.ConvertSidToStringSidW(sid, byref(text)):
        return ""
    try:
        return ctypes.wstring_at(text.value)
    finally:
        _free(text)


def _free(place) -> None:
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = [c_void_p]
    kernel32.LocalFree(place)


def _owner(handle: int) -> str:
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.GetSecurityInfo.argtypes = [c_void_p, ctypes.c_int, wintypes.DWORD, *[ctypes.POINTER(c_void_p)] * 5]
    owner, rules = c_void_p(), c_void_p()
    if advapi32.GetSecurityInfo(handle, 6, 1, byref(owner), None, None, None, byref(rules)):  # A kernel object, its owner.
        return ""
    try:
        return _text_of(owner)
    finally:
        _free(rules)


def _own_sid() -> str:
    """Who is using Windows. With the password of another administrator, the helper could not find out by itself."""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetCurrentProcess.restype = c_void_p
    kernel32.CloseHandle.argtypes = [c_void_p]
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.OpenProcessToken.argtypes = [c_void_p, wintypes.DWORD, ctypes.POINTER(c_void_p)]
    advapi32.GetTokenInformation.argtypes = [c_void_p, ctypes.c_int, c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD)]
    token = c_void_p()
    if not advapi32.OpenProcessToken(kernel32.GetCurrentProcess(), 0x0008, byref(token)):
        return ""
    try:
        data, size = ctypes.create_string_buffer(256), wintypes.DWORD()
        if not advapi32.GetTokenInformation(token, 1, data, len(data), byref(size)):
            return ""
        return _text_of(c_void_p.from_buffer(data).value)
    finally:
        kernel32.CloseHandle(token)


def _as_administrator(*words: str) -> bool:
    """Every word is a flag, a hexadecimal, a base64 or a SID, so none needs quotes."""
    path = program()
    if not path:
        raise TaskfyError("O programa do acesso completo não veio com este Taskfy.")
    code = administrator.run(path, " ".join(words))
    if code is None:
        return False
    if code not in (0, 2):
        raise TaskfyError("O acesso completo não mudou.")
    return code == 0
