"""Short tests that measure this computer. Each one stops soon after `stop` is set."""

from __future__ import annotations

import ctypes
import hashlib
import mmap
import os
import socket
import statistics
import sys
import time
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from uuid import uuid4

from taskfy import __version__
from taskfy.core.errors import ValidationError

MIB = 1024 * 1024
SPEED_HOST = "speed.cloudflare.com"
CPU_SECONDS = 2.0
NETWORK_SECONDS = 6.0


class Stopped(ValidationError):
    def __init__(self):
        super().__init__("Teste interrompido.")


def _check(stop: Event) -> None:
    if stop.is_set():
        raise Stopped()


def cpu(stop: Event) -> dict:
    """Hashing speed with one thread and with all of them. Hashing runs outside Python's global lock."""
    block = os.urandom(4 * MIB)

    def work(until: float) -> int:
        done = 0
        while time.perf_counter() < until and not stop.is_set():
            hashlib.sha256(block).digest()
            done += len(block)
        return done

    def measure(threads: int) -> float:
        began = time.perf_counter()
        with ThreadPoolExecutor(threads) as pool:
            total = sum(pool.map(work, [began + CPU_SECONDS] * threads))
        _check(stop)
        return total / MIB / (time.perf_counter() - began)

    threads = os.cpu_count() or 1
    return {"one": round(measure(1)), "all": round(measure(threads)), "threads": threads}


def memory(stop: Event, available: int, size: int = 512 * MIB) -> dict:
    """Write patterns, read them back and count blocks that came back different."""
    size = min(size, available // 3 // (16 * MIB) * (16 * MIB))
    if size < 16 * MIB:
        raise ValidationError("Há pouca memória livre para este teste. Feche alguns programas.")
    block = 16 * MIB
    area = bytearray(size)
    view = memoryview(area)
    errors, moved, spent = 0, 0, 0.0
    for pattern in (b"\x00", b"\xff", b"\xaa", b"\x55", None):
        expected = os.urandom(block) if pattern is None else pattern * block
        for start in range(0, size, block):
            _check(stop)
            began = time.perf_counter()
            view[start : start + block] = expected
            spent += time.perf_counter() - began
            moved += block
        for start in range(0, size, block):
            _check(stop)
            errors += area[start : start + block] != expected
    return {"errors": errors, "tested": size // MIB, "speed": round(moved / MIB / spent)}


def disk(stop: Event, folder: Path, free: int, size: int = 256 * MIB) -> dict:
    """Sequential speed of the disk that holds `folder`. The file is removed at the end."""
    if free < size * 4:
        raise ValidationError("Este disco está cheio demais para o teste.")
    target = folder / f"taskfy-teste-{uuid4().hex}.tmp"
    block = os.urandom(4 * MIB)
    try:
        began = time.perf_counter()
        with target.open("xb", buffering=0) as file:
            for _ in range(size // len(block)):
                _check(stop)
                file.write(block)
            os.fsync(file.fileno())
        write = size / MIB / (time.perf_counter() - began)
        return {"write": round(write), "read": _read_speed(target, size, stop)}
    except OSError as exc:
        raise ValidationError("Não foi possível gravar neste disco.") from exc
    finally:
        target.unlink(missing_ok=True)


def _read_speed(path: Path, size: int, stop: Event) -> int | None:
    """Read without the system cache, which would measure the memory instead of the disk."""
    if sys.platform != "win32":
        return None
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CreateFileW.argtypes = [
        wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
        wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE,
    ]  # fmt: skip
    kernel.ReadFile.argtypes = [
        wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p,
    ]  # fmt: skip
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    generic_read, share_read, open_existing, no_buffering = 0x80000000, 1, 3, 0x20000000
    handle = kernel.CreateFileW(str(path), generic_read, share_read, None, open_existing, no_buffering, None)
    if handle == wintypes.HANDLE(-1).value:
        return None
    # Reading without the cache needs an aligned buffer, and mapped memory always is.
    area = mmap.mmap(-1, 4 * MIB)
    buffer = (ctypes.c_char * len(area)).from_buffer(area)
    total, count = 0, wintypes.DWORD()
    try:
        began = time.perf_counter()
        while total < size:
            _check(stop)
            if not kernel.ReadFile(handle, buffer, len(area), ctypes.byref(count), None) or not count.value:
                return None
            total += count.value
        return round(total / MIB / (time.perf_counter() - began))
    finally:
        kernel.CloseHandle(handle)
        del buffer
        area.close()


def network(stop: Event) -> dict:
    """Delay and speed to Cloudflare's public speed test. Only random or empty data is transferred."""
    try:
        delays = []
        address = socket.getaddrinfo(SPEED_HOST, 443, type=socket.SOCK_STREAM)[0]
        for _ in range(5):
            _check(stop)
            began = time.perf_counter()
            with socket.socket(address[0], address[1]) as connection:
                connection.settimeout(5)
                connection.connect(address[4])
            delays.append((time.perf_counter() - began) * 1000)
        return {
            "delay": round(statistics.median(delays)),
            "download": round(_download(stop), 1),
            "upload": round(_upload(stop), 1),
        }
    except OSError as exc:
        raise ValidationError("Sem resposta da internet. Confira a conexão e tente de novo.") from exc


def _request(path: str, data: bytes | None = None):
    headers = {"User-Agent": f"Taskfy/{__version__}", "Content-Type": "application/octet-stream"}
    request = urllib.request.Request(f"https://{SPEED_HOST}/{path}", data=data, headers=headers)
    return urllib.request.urlopen(request, timeout=10)


def _transfer(stop: Event, step: Callable[[float], int]) -> float:
    """Repeat `step` until the time is over and return megabits per second."""
    began = time.perf_counter()
    until, total = began + NETWORK_SECONDS, 0
    while time.perf_counter() < until:
        _check(stop)
        total += step(until)
    return total * 8 / 1_000_000 / (time.perf_counter() - began)


def _download(stop: Event) -> float:
    def step(until: float) -> int:
        size = 0
        with _request("__down?bytes=25000000") as response:
            while time.perf_counter() < until and not stop.is_set() and (chunk := response.read(64 * 1024)):
                size += len(chunk)
        return size

    return _transfer(stop, step)


def _upload(stop: Event) -> float:
    block = bytes(MIB)

    def step(_until: float) -> int:
        with _request("__up", block) as response:
            response.read()
        return len(block)

    return _transfer(stop, step)
