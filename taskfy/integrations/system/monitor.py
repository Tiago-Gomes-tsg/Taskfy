"""What the computer is doing now: processor, memory, disk, network, graphics and each program."""

from __future__ import annotations

import ctypes
import logging
import os
import re
import sys
import time
from collections import defaultdict
from ctypes import byref, c_void_p, wintypes
from dataclasses import dataclass, field

import psutil

from taskfy.core.errors import ValidationError
from taskfy.integrations.system import probe

logger = logging.getLogger(__name__)
# Without these Windows stops, restarts or shows a blue screen.
NEEDED = frozenset(
    ["csrss.exe", "dwm.exe", "explorer.exe", "fontdrvhost.exe", "lsaiso.exe", "lsass.exe", "services.exe", "sihost.exe", "smss.exe", "svchost.exe", "wininit.exe", "winlogon.exe", "msmpeng.exe", "audiodg.exe", "conhost.exe", "ctfmon.exe"]
) | {name.lower() for name in probe.SYSTEM_PROCESSES}
END_SECONDS = 4


@dataclass(frozen=True)
class ProgramUse:
    name: str
    windows: int  # How many processes it has.
    cpu: float
    memory: int
    disk: float  # Bytes a second.


@dataclass(frozen=True)
class Sample:
    cpu: float
    cores: list[float]
    memory: float
    memory_used: int
    memory_total: int
    read: float = 0.0
    written: float = 0.0
    received: float = 0.0
    sent: float = 0.0
    graphics: float | None = None
    clock: float = 0.0
    battery: tuple[int, bool, int] | None = None  # Percent, plugged in, seconds left or a negative number.
    programs: list[ProgramUse] = field(default_factory=list)


class DetailedMonitor:
    """Each reading compares with the one before, so the first has only what does not depend on time."""

    def __init__(self):
        self._graphics = _Graphics()
        self._moment = 0.0
        self._cores: list = []
        self._totals: tuple[int, int, int, int] = (0, 0, 0, 0)
        self._processes: dict[tuple[int, str], probe.Process] = {}

    def read(self) -> Sample:
        now = time.monotonic()
        passed, self._moment = (now - self._moment if self._moment else 0.0), now
        cores, before = psutil.cpu_times(percpu=True), self._cores
        self._cores = cores
        used = [_busy(old, new) for old, new in zip(before, cores, strict=False)]
        disk, network = psutil.disk_io_counters(), psutil.net_io_counters()
        totals = (
            disk.read_bytes if disk else 0, disk.write_bytes if disk else 0,
            network.bytes_recv if network else 0, network.bytes_sent if network else 0,
        )  # fmt: skip
        rates = [max(0, new - old) / passed if passed else 0.0 for old, new in zip(self._totals, totals, strict=True)]
        self._totals = totals
        memory = psutil.virtual_memory()
        clock, battery = psutil.cpu_freq(), psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
        return Sample(
            sum(used) / len(used) if used else 0.0, used, memory.percent, memory.total - memory.available, memory.total, *rates,
            graphics=self._graphics.read(), clock=clock.current if clock else 0.0,
            battery=(round(battery.percent), bool(battery.power_plugged), int(battery.secsleft)) if battery else None,
            programs=self._programs(passed),
        )  # fmt: skip

    def _programs(self, passed: float) -> list[ProgramUse]:
        before, found = self._processes, {}
        groups: dict[str, list[float]] = defaultdict(lambda: [0, 0.0, 0, 0.0])
        for process in probe.processes():
            if process.name in ("System Idle Process", ""):
                continue
            key = (process.pid, process.name)
            found[key] = process
            group = groups[process.name]
            group[0] += 1
            group[2] += process.memory
            if passed and (old := before.get(key)):
                group[1] += max(0.0, process.seconds - old.seconds) / passed / (psutil.cpu_count() or 1) * 100
                group[3] += max(0, process.moved - old.moved) / passed
        self._processes = found
        return [ProgramUse(name, int(count), min(100.0, cpu), int(memory), disk) for name, (count, cpu, memory, disk) in groups.items()]

    def close(self) -> None:
        self._graphics.close()


def _busy(before, after) -> float:
    idle = after.idle - before.idle
    total = idle + after.user - before.user + after.system - before.system
    return max(0.0, min(100.0, 100 * (1 - idle / total))) if total > 0 else 0.0


def end_program(name: str) -> int:
    """End every process of one program of this person. What was not saved is lost, so the page asks first."""
    if name.lower() in NEEDED:
        raise ValidationError(f"{name} faz parte do Windows e precisa ficar aberto.")
    own = {os.getpid(), *(parent.pid for parent in psutil.Process().parents())}
    me = psutil.Process().username()
    chosen = []
    for process in psutil.process_iter(["name"]):
        if (process.info["name"] or "").lower() != name.lower():
            continue
        if process.pid in own:
            raise ValidationError("Este é o próprio Taskfy, ou o programa que o abriu.")
        try:
            if process.username() != me:
                raise ValidationError(f"{name} é do Windows ou de outro usuário.")
        except psutil.AccessDenied as exc:
            raise ValidationError(f"{name} é do Windows ou de outro usuário.") from exc
        except psutil.NoSuchProcess:
            continue
        chosen.append(process)
    ended = 0
    for process in chosen:
        try:
            process.terminate()
            ended += 1
        except psutil.NoSuchProcess:
            ended += 1
        except psutil.AccessDenied:
            logger.info("O Windows não deixou encerrar %s", name)
    psutil.wait_procs(chosen, timeout=END_SECONDS)
    if chosen and not ended:
        raise ValidationError(f"O Windows não deixou encerrar {name}.")
    return ended


class _Value(ctypes.Structure):
    _fields_ = [("status", wintypes.DWORD), ("value", ctypes.c_double)]


class _Item(ctypes.Structure):
    _fields_ = [("name", wintypes.LPWSTR), ("found", _Value)]


class _Graphics:
    """The use of the graphics card, from the same counters as the Task Manager."""

    MORE, DOUBLE = 0x800007D2, 0x00000200
    ENGINE = re.compile(r"_(luid_.+)$")

    def __init__(self):
        self._query = None
        if sys.platform != "win32":
            return
        try:
            self._pdh = pdh = ctypes.WinDLL("pdh")
            pdh.PdhOpenQueryW.argtypes = [c_void_p, c_void_p, ctypes.POINTER(c_void_p)]
            pdh.PdhAddEnglishCounterW.argtypes = [c_void_p, wintypes.LPCWSTR, c_void_p, ctypes.POINTER(c_void_p)]
            pdh.PdhCollectQueryData.argtypes = pdh.PdhCloseQuery.argtypes = [c_void_p]
            pdh.PdhGetFormattedCounterArrayW.argtypes = [
                c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), c_void_p,
            ]  # fmt: skip
            query, self._counter = c_void_p(), c_void_p()
            if pdh.PdhOpenQueryW(None, None, byref(query)):
                return
            self._query = query
            if pdh.PdhAddEnglishCounterW(query, r"\GPU Engine(*)\Utilization Percentage", None, byref(self._counter)):
                self.close()
                return
            pdh.PdhCollectQueryData(query)
        except (OSError, AttributeError):
            logger.info("Sem leitura da placa de vídeo", exc_info=True)

    def read(self) -> float | None:
        if not self._query or self._pdh.PdhCollectQueryData(self._query):
            return None
        size, count = wintypes.DWORD(), wintypes.DWORD()
        ask = self._pdh.PdhGetFormattedCounterArrayW
        if ask(self._counter, self.DOUBLE, byref(size), byref(count), None) & 0xFFFFFFFF != self.MORE:
            return None
        buffer = ctypes.create_string_buffer(size.value)
        if ask(self._counter, self.DOUBLE, byref(size), byref(count), buffer):
            return None
        engines: dict[str, float] = defaultdict(float)
        for item in ctypes.cast(buffer, ctypes.POINTER(_Item))[: count.value]:
            if item.found.status in (0, 1) and (engine := self.ENGINE.search(item.name or "")):
                engines[engine.group(1)] += item.found.value
        # As the Task Manager does: the busiest part of the card speaks for it.
        return min(100.0, max(engines.values(), default=0.0))

    def close(self) -> None:
        if self._query:
            self._pdh.PdhCloseQuery(self._query)
            self._query = None
