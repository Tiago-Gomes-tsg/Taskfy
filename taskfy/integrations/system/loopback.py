"""The sound that this computer is playing, through the loopback of WASAPI. The microphone is never opened."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from collections import deque
from contextlib import suppress
from ctypes import POINTER, byref, c_int, c_int64, c_ubyte, c_uint32, c_void_p

import numpy as np

from taskfy.integrations.system.control import (
    _ENUMERATOR,
    _IENUMERATOR,
    WINDOWS,
    _call,
    _Guid,
    _release,
)

logger = logging.getLogger(__name__)
RATE = 24_000  # Two channels of 16 bits: 96 KB a second.
KEPT_SECONDS = 1.0
_CLIENT, _CAPTURE = "1cb9ad4c-dbfa-4c32-b178-c2f568a703b2", "c8adbd64-e71e-48a0-a4de-185c395cd317"
_LOOPBACK = 0x00020000
_SILENT = 0x2


class _Format(ctypes.Structure):
    _pack_ = 1
    _layout_ = "ms"
    _fields_ = (
        ("tag", ctypes.c_uint16), ("channels", ctypes.c_uint16), ("rate", c_uint32), ("bytes", c_uint32),
        ("block", ctypes.c_uint16), ("bits", ctypes.c_uint16), ("size", ctypes.c_uint16),
    )  # fmt: skip


def shrink(samples: np.ndarray, rate: int, left: np.ndarray) -> tuple[bytes, np.ndarray]:
    """From frames x channels, -1 to 1, to RATE with 16 bits. What does not fill a sample waits for the next piece."""
    if samples.shape[1] == 1:
        samples = np.repeat(samples, 2, axis=1)
    samples = np.concatenate((left, samples[:, :2]))
    if rate % RATE == 0:
        step = rate // RATE
        whole = len(samples) // step * step
        small = samples[:whole].reshape(-1, step, 2).mean(axis=1)
        left = samples[whole:]
    else:
        count = len(samples) * RATE // rate
        places = np.arange(count) * (rate / RATE)
        small = np.stack([np.interp(places, np.arange(len(samples)), samples[:, side]) for side in (0, 1)], axis=1)
        left = samples[:0]
    return (np.clip(small, -1, 1) * 32767).astype("<i2").tobytes(), left


class Listener:
    """Keeps the last second of sound in memory while someone listens."""

    def __init__(self):
        self._pieces: deque[tuple[int, bytes]] = deque()
        self._count = 0
        self._news = threading.Condition()
        self._stopped = threading.Event()
        self.failed = False
        self._thread = threading.Thread(target=self._run, name="taskfy-som", daemon=True)
        self._thread.start()

    def after(self, seen: int, wait: float = 1.0) -> tuple[int, bytes]:
        """What came after the piece `seen`, and the number of the last one."""
        with self._news:
            self._news.wait_for(lambda: self._count > seen or self._stopped.is_set(), wait)
            if seen > self._count:
                seen = 0
            return self._count, b"".join(data for number, data in self._pieces if number > seen)

    def close(self) -> None:
        self._stopped.set()
        with self._news:
            self._news.notify_all()

    def _add(self, data: bytes) -> None:
        with self._news:
            self._count += 1
            self._pieces.append((self._count, data))
            while sum(len(piece) for _number, piece in self._pieces) > RATE * 4 * KEPT_SECONDS:
                self._pieces.popleft()
            self._news.notify_all()

    def _run(self) -> None:
        while not self._stopped.is_set():
            try:
                self._listen()
                self.failed = False
            except OSError:
                # Without a sound output, or it was unplugged. The next one may already be there.
                self.failed = True
                self._stopped.wait(2)
            except Exception:
                logger.exception("Falha ao ouvir o som do computador")
                self.failed = True
                return

    def _listen(self) -> None:
        if not WINDOWS:
            raise OSError
        ole = ctypes.OleDLL("ole32")
        mine = ctypes.WinDLL("ole32").CoInitializeEx(None, 0) >= 0
        memory = ctypes.WinDLL("ole32").CoTaskMemFree
        memory.argtypes = [c_void_p]
        enumerator, device, client, capture, wave = (c_void_p() for _ in range(5))
        try:
            ole.CoCreateInstance(byref(_Guid.of(_ENUMERATOR)), None, 1, byref(_Guid.of(_IENUMERATOR)), byref(enumerator))
            _call(enumerator, 4, (c_int, c_int, POINTER(c_void_p)), 0, 1, byref(device))
            opened = (POINTER(_Guid), c_uint32, c_void_p, POINTER(c_void_p))
            _call(device, 3, opened, byref(_Guid.of(_CLIENT)), 1, None, byref(client))
            _call(client, 8, (POINTER(c_void_p),), byref(wave))
            kind = ctypes.cast(wave, POINTER(_Format)).contents
            channels, rate, block = kind.channels, kind.rate, kind.block
            # The format that Windows mixes in is always of 32 bits with a point.
            if kind.bits != 32 or not channels:
                raise OSError
            types = (c_int, c_uint32, c_int64, c_int64, c_void_p, c_void_p)
            _call(client, 3, types, 0, _LOOPBACK, 2_000_000, 0, wave, None)
            _call(client, 14, (POINTER(_Guid), POINTER(c_void_p)), byref(_Guid.of(_CAPTURE)), byref(capture))
            _call(client, 10, ())
            try:
                self._pump(capture, channels, rate, block)
            finally:
                with suppress(OSError):
                    _call(client, 11, ())
        finally:
            if wave:
                memory(wave)
            for pointer in (capture, client, device, enumerator):
                _release(pointer)
            if mine:
                ctypes.WinDLL("ole32").CoUninitialize()

    def _pump(self, capture: c_void_p, channels: int, rate: int, block: int) -> None:
        left = np.zeros((0, 2), np.float32)
        while not self._stopped.is_set():
            waiting = c_uint32()
            _call(capture, 5, (POINTER(c_uint32),), byref(waiting))
            found = []
            while waiting.value:
                data, frames, flags = c_void_p(), c_uint32(), c_uint32()
                types = (POINTER(c_void_p), POINTER(c_uint32), POINTER(c_uint32), c_void_p, c_void_p)
                _call(capture, 3, types, byref(data), byref(frames), byref(flags), None, None)
                size = frames.value * block
                if flags.value & _SILENT or not size:
                    piece = np.zeros((frames.value, channels), np.float32)
                else:
                    raw = (c_ubyte * size).from_address(data.value)
                    piece = np.frombuffer(bytes(raw), np.float32).reshape(-1, channels)
                _call(capture, 4, (c_uint32,), frames.value)
                found.append(piece)
                _call(capture, 5, (POINTER(c_uint32),), byref(waiting))
            if found:
                data, left = shrink(np.concatenate(found), rate, left)
                self._add(data)
            time.sleep(0.02)
