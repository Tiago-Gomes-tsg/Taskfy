"""Reads facts about this computer. Nothing here changes the system or needs administrator rights."""

from __future__ import annotations

import base64
import ctypes
import json
import logging
import platform
import struct
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime

import psutil

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 60
PROGRAMS_SHOWN = 6
SYSTEM_PROCESSES = {
    "MemCompression",
    "Memory Compression",
    "Registry",
    "Secure System",
    "System",
    "System Idle Process",
}

# Each part fails on its own, and a part that fails is left out instead of being guessed.
WINDOWS_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$facts = @{}
function Read-Fact($name, $block) { try { $facts[$name] = & $block } catch { } }
Read-Fact 'processor' { (Get-CimInstance Win32_Processor | Select-Object -First 1).Name.Trim() }
Read-Fact 'system' { (Get-CimInstance Win32_OperatingSystem).Caption }
Read-Fact 'graphics' { ,@(Get-CimInstance Win32_VideoController | ForEach-Object { $_.Name }) }
Read-Fact 'disks' { ,@(Get-PhysicalDisk | ForEach-Object {
    @{ name = $_.FriendlyName; kind = "$($_.MediaType)"; health = "$($_.HealthStatus)" } }) }
Read-Fact 'antivirus' { ,@(Get-CimInstance -Namespace root/SecurityCenter2 AntiVirusProduct | ForEach-Object {
    @{ name = $_.displayName
       enabled = (($_.productState -shr 12) -band 15) -eq 1
       updated = (($_.productState -shr 4) -band 15) -eq 0 } }) }
Read-Fact 'firewall' { $all = @{}; Get-NetFirewallProfile -PolicyStore ActiveStore | ForEach-Object {
    $all[$_.Name] = "$($_.Enabled)" -eq 'True' }; $all }
Read-Fact 'faulty_devices' { ,@(Get-CimInstance Win32_PnPEntity -Filter 'ConfigManagerErrorCode<>0' |
    Where-Object { $_.ConfigManagerErrorCode -notin 22, 45 } | ForEach-Object { "$($_.Name)" }) }
Read-Fact 'reboot_pending' {
    Test-Path 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired' }
function Measure-Events($provider, $id) {
    $since = (Get-Date).AddDays(-30)
    try { @(Get-WinEvent -FilterHashtable @{ LogName = 'System'; ProviderName = $provider; Id = $id; StartTime = $since }).Count }
    catch { if ($_.FullyQualifiedErrorId -like 'NoMatchingEventsFound*') { 0 } else { throw } }
}
Read-Fact 'shutdowns' { Measure-Events 'Microsoft-Windows-Kernel-Power' 41 }
Read-Fact 'blue_screens' { Measure-Events 'Microsoft-Windows-WER-SystemErrorReporting' 1001 }
Read-Fact 'battery' {
    $null = [Windows.Devices.Power.Battery, Windows.Devices.Power, ContentType = WindowsRuntime]
    $report = [Windows.Devices.Power.Battery]::AggregateBattery.GetReport()
    if ("$($report.Status)" -ne 'NotPresent') {
        @{ design = $report.DesignCapacityInMilliwattHours; full = $report.FullChargeCapacityInMilliwattHours } } }
$facts | ConvertTo-Json -Depth 4 -Compress
"""


def collect() -> dict:
    """Everything `health.evaluate` understands. It takes several seconds, so keep it out of the interface."""
    facts = quick()
    if sys.platform == "win32":
        facts |= {key: value for key, value in _windows_facts().items() if value is not None}
    return facts


def quick() -> dict:
    """The part that does not need to ask Windows, and is ready at once."""
    memory = psutil.virtual_memory()
    return {
        "name": platform.node(),
        "system": platform.platform(terse=True),
        "processor": platform.processor(),
        "threads": psutil.cpu_count(),
        "memory": {"total": memory.total, "available": memory.available},
        "volumes": volumes(),
        "booted_at": datetime.fromtimestamp(psutil.boot_time(), UTC).isoformat(timespec="seconds"),
    }


def volumes() -> list[dict]:
    found = []
    for part in psutil.disk_partitions():
        # Discs, card readers and network folders do not say anything about this computer.
        if "cdrom" in part.opts or "removable" in part.opts or not part.fstype or part.fstype == "squashfs":
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:
            continue
        found.append({"name": part.mountpoint.rstrip("\\"), "path": part.mountpoint, "free": usage.free, "total": usage.total})
    return found


def _windows_facts() -> dict:
    command = base64.b64encode(WINDOWS_SCRIPT.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=TIMEOUT_SECONDS,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        return json.loads(result.stdout.decode("utf-8-sig"))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        logger.warning("Parte da análise do computador não respondeu.", exc_info=True)
        return {}


@dataclass(frozen=True)
class Process:
    pid: int
    name: str
    memory: int
    seconds: float = 0.0  # Of processor, since it opened.
    moved: int = 0  # Bytes read and written, since it opened.


def program_memory() -> list[tuple[str, int]]:
    """Name and memory of every program that is open."""
    return [(process.name, process.memory) for process in processes()]


def processes() -> list[Process]:
    if sys.platform == "win32" and sys.maxsize > 2**32 and (found := _windows_programs()):
        return found
    found = []
    for process in psutil.process_iter(["name", "memory_info", "cpu_times"]):
        name, memory, times = (process.info[key] for key in ("name", "memory_info", "cpu_times"))
        if name and memory:
            found.append(Process(process.pid, name, memory.rss, times.user + times.system if times else 0.0))
    return found


def _windows_programs() -> list[Process]:
    """Ask Windows for all the programs at once.

    For each program it may not open, psutil asks for this same whole list again. With more than a hundred of
    those, every reading stopped the interface for a moment.
    """
    query = ctypes.WinDLL("ntdll").NtQuerySystemInformation
    query.argtypes = [ctypes.c_ulong, ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_ulong)]
    query.restype = ctypes.c_long
    size, needed = 1 << 20, ctypes.c_ulong()
    for _attempt in range(5):
        buffer = ctypes.create_string_buffer(size)
        if (status := query(5, buffer, size, ctypes.byref(needed))) == 0:  # SystemProcessInformation
            break
        if status & 0xFFFFFFFF != 0xC0000004:  # Anything but "the list did not fit".
            return []
        size = needed.value + (1 << 18)
    else:
        return []
    found, start = [], 0
    while True:
        # The positions are of SYSTEM_PROCESS_INFORMATION in 64 bits: processor times at 40, name at 56, pid at 80,
        # memory at 144, bytes read and written at 232.
        length, address = struct.unpack_from("<H6xQ", buffer, start + 56)
        if length and address:
            used = sum(struct.unpack_from("<2q", buffer, start + 40)) / 10_000_000
            pid, memory = (struct.unpack_from("<Q", buffer, start + place)[0] for place in (80, 144))
            moved = sum(struct.unpack_from("<2q", buffer, start + 232))
            found.append(Process(pid, ctypes.wstring_at(address, length // 2), memory, used, moved))
        following = struct.unpack_from("<I", buffer, start)[0]
        if not following:
            return found
        start += following


class Monitor:
    """What is being used right now.

    psutil.cpu_percent() compares with the last call of the same thread, and each reading here
    comes from another one, so the comparison is made by hand.
    """

    def __init__(self):
        self._times = psutil.cpu_times()

    def _processor(self) -> float:
        before, self._times = self._times, psutil.cpu_times()
        # On Windows "system" already includes interrupt and dpc.
        idle = self._times.idle - before.idle
        total = idle + self._times.user - before.user + self._times.system - before.system
        return max(0.0, min(100.0, 100 * (1 - idle / total))) if total > 0 else 0.0

    def read(self) -> dict:
        memory = psutil.virtual_memory()
        groups: dict[str, int] = {}
        for name, used in program_memory():
            if name not in SYSTEM_PROCESSES:
                groups[name] = groups.get(name, 0) + used
        heaviest = sorted(groups.items(), key=lambda item: -item[1])[:PROGRAMS_SHOWN]
        return {"cpu": self._processor(), "memory": memory.percent, "programs": heaviest}
