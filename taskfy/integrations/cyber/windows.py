"""Reads how this computer is protected. Nothing here changes it or needs administrator rights."""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path

import psutil

logger = logging.getLogger(__name__)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Each part fails on its own, and a part that fails is left out instead of being guessed.
SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
$facts = @{}
function Read-Fact($name, $block) { try { $facts[$name] = & $block } catch { } }
Read-Fact 'defender' { $status = Get-MpComputerStatus
    @{ mode = "$($status.AMRunningMode)"; realtime = [bool]$status.RealTimeProtectionEnabled
       tamper = [bool]$status.IsTamperProtected; pua = (Get-MpPreference).PUAProtection -eq 1 } }
Read-Fact 'uac' { $key = Get-ItemProperty 'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System'
    @{ enabled = $key.EnableLUA -eq 1; prompt = $key.ConsentPromptBehaviorAdmin } }
Read-Fact 'encryption' { (New-Object -ComObject Shell.Application).NameSpace($env:SystemDrive).Self.ExtendedProperty(
    'System.Volume.BitLockerProtection') }
Read-Fact 'secure_boot' {
    (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\SecureBoot\State').UEFISecureBootEnabled -eq 1 }
Read-Fact 'memory_integrity' { $guard = Get-CimInstance -Namespace root\Microsoft\Windows\DeviceGuard Win32_DeviceGuard
    @($guard.SecurityServicesRunning) -contains 2 }
Read-Fact 'rdp' {
    (Get-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Control\Terminal Server').fDenyTSConnections -eq 0 }
Read-Fact 'smb1' { @(Get-CimInstance Win32_OptionalFeature -Filter "Name='SMB1Protocol' AND InstallState=1").Count -gt 0 }
Read-Fact 'guest' { [bool](Get-LocalUser | Where-Object { "$($_.SID)" -like '*-501' }).Enabled }
Read-Fact 'shares' { ,@(Get-CimInstance Win32_Share -Filter 'Type=0' | Where-Object { $_.Name -notlike '*$' } |
    ForEach-Object { "$($_.Name)" }) }
Read-Fact 'networks' { ,@(Get-NetConnectionProfile | ForEach-Object {
    @{ name = "$($_.Name)"; category = "$($_.NetworkCategory)" } }) }
Read-Fact 'last_patch' { (Get-HotFix | Where-Object InstalledOn | Sort-Object InstalledOn | Select-Object -Last 1
    ).InstalledOn.ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ss+00:00') }
$facts | ConvertTo-Json -Depth 4 -Compress
"""


def powershell(script: str, timeout: int = 60, env: dict | None = None) -> str:
    command = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", command],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=timeout,
        creationflags=NO_WINDOW,
        env={**os.environ, **(env or {})},
    )
    return result.stdout.decode("utf-8-sig", errors="replace")


def collect() -> dict:
    """Everything `protection.evaluate` understands. It takes several seconds."""
    facts: dict = {}
    if sys.platform == "win32":
        try:
            facts = {key: value for key, value in json.loads(powershell(SCRIPT)).items() if value is not None}
        except (OSError, subprocess.TimeoutExpired, ValueError):
            logger.warning("Parte da análise de proteção não respondeu.", exc_info=True)
        if wifi := _wifi():
            facts["wifi"] = wifi
    if (entries := hosts_entries()) is not None:
        facts["hosts"] = entries
    try:
        facts["listening"] = [item for item in connections() if item["exposed"]]
    except (OSError, psutil.Error):
        logger.warning("As portas abertas não puderam ser lidas.", exc_info=True)
    return facts


def _wifi() -> str:
    try:
        result = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"], capture_output=True, timeout=15, creationflags=NO_WINDOW
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    # The labels follow the language of Windows, the values of WPA do not.
    text = result.stdout.decode("cp850", errors="replace")
    found = re.search(r"^\s*(?:Autentica\S*|Authentication)\s*:\s*(.+?)\s*$", text, re.MULTILINE)
    return found.group(1) if found else ""


def hosts_entries(path: Path | None = None) -> list[str] | None:
    if path is None:
        root = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
        path = root / "System32/drivers/etc/hosts" if sys.platform == "win32" else Path("/etc/hosts")
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    entries = []
    for line in lines:
        address, *names = line.partition("#")[0].split() or [""]
        # Docker Desktop adds its own names, and localhost points where it should.
        entries += [f"{name} -> {address}" for name in names if name != "localhost" and not name.endswith("docker.internal")]
    return entries


def connections() -> list[dict]:
    """Ports that wait for contact and conversations that are open, with the program of each."""
    names: dict[int, str] = {}
    found: dict[tuple, dict] = {}
    for item in psutil.net_connections(kind="inet"):
        listening = item.status == psutil.CONN_LISTEN
        if not listening and item.status != psutil.CONN_ESTABLISHED:
            continue
        pid = item.pid or 0
        if pid not in names:
            try:
                names[pid] = psutil.Process(pid).name() if pid else ""
            except psutil.Error:
                names[pid] = ""
        local = item.laddr.ip
        loopback = local == "::1" or local.startswith("127.")
        entry = {
            "program": names[pid] or "Sistema",
            "port": item.laddr.port,
            "listening": listening,
            "exposed": listening and not loopback,
            "remote": item.raddr.ip if item.raddr else "",
            "remote_port": item.raddr.port if item.raddr else 0,
        }
        # The same port shows up once for IPv4 and once for IPv6.
        found.setdefault((entry["program"], entry["port"], entry["exposed"], entry["remote"], entry["remote_port"]), entry)
    return sorted(found.values(), key=lambda entry: (not entry["exposed"], not entry["listening"], entry["program"].lower(), entry["port"]))


def signature(path: Path) -> dict:
    """Who signed a program, and whether the file is still what was signed."""
    script = r"""
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false
    $found = Get-AuthenticodeSignature -LiteralPath $env:TASKFY_FILE
    @{ status = "$($found.Status)"; signer = "$($found.SignerCertificate.Subject)" } | ConvertTo-Json -Compress
    """
    try:
        return json.loads(powershell(script, 30, {"TASKFY_FILE": str(path)}))
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return {}
