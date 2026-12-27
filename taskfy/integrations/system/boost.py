"""Settings and ready scripts that make Windows lighter, and the programs that open with it.

There is no "memory cleaner" and no registry cleaner on purpose: the first makes everything slower and the second only
brings risk.
"""

from __future__ import annotations

import base64
import contextlib
import os
import struct
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.integrations.system import administrator

WINDOWS = sys.platform == "win32"
SCRIPT_SECONDS = 120
_NOW = r"Software\Microsoft\Windows\CurrentVersion"


@dataclass(frozen=True)
class Tweak:
    """A setting of this Windows user. `values` are (folder, name, value when on, value Windows comes with)."""

    key: str
    title: str
    text: str
    values: tuple[tuple[str, str, int, int], ...]


@dataclass(frozen=True)
class Script:
    key: str
    title: str
    text: str
    code: str
    administrator: bool = False


TWEAKS = (
    Tweak("transparency", "Desligar a transparência das janelas", "Alivia a placa de vídeo, mais útil em notebook sem placa dedicada.",
          ((_NOW + r"\Themes\Personalize", "EnableTransparency", 0, 1),)),
    Tweak("recording", "Desligar a gravação de jogos em segundo plano",
          "A Barra de Jogos deixa de gravar. Se você usa Win+Alt+R para gravar, deixe como está.",
          ((r"System\GameConfigStore", "GameDVR_Enabled", 0, 1), (_NOW + r"\GameDVR", "AppCaptureEnabled", 0, 1))),
    Tweak("suggestions", "Desligar sugestões e aplicativos instalados sozinhos",
          "O Windows para de sugerir e de baixar aplicativos de propaganda.",
          tuple((_NOW + r"\ContentDeliveryManager", name, 0, 1) for name in (
              "SilentInstalledAppsEnabled", "SystemPaneSuggestionsEnabled", "SoftLandingEnabled",
              "SubscribedContent-338388Enabled", "SubscribedContent-338389Enabled"))),
)  # fmt: skip

SCRIPTS = (
    Script("dns", "Limpar a memória de endereços da internet", "Ajuda quando um site não abre só neste computador.", "ipconfig /flushdns"),
    Script("explorer", "Reiniciar a barra de tarefas e as pastas",
           "Resolve barra travada e ícones que sumiram. As janelas de pastas abertas se fecham, os programas continuam.",
           "Stop-Process -Name explorer -Force\nStart-Sleep -Seconds 3\n"
           "if (-not (Get-Process explorer -ErrorAction SilentlyContinue)) { Start-Process explorer }\n'Pronto.'"),
    Script("trim", "Otimizar o SSD (TRIM)", "Avisa o SSD quais partes estão livres, para ele continuar rápido. O Windows faz isso toda semana.",
           "Optimize-Volume -DriveLetter $env:SystemDrive[0] -ReTrim -Verbose", True),
    Script("components", "Limpar versões antigas do Windows Update",
           "Remove peças de atualizações já substituídas. Leva de 5 a 30 minutos e costuma liberar alguns GB.",
           "DISM.exe /Online /Cleanup-Image /StartComponentCleanup", True),
    Script("health", "Reparar a imagem do Windows", "Confere e conserta as peças do Windows usando a internet. Rode antes do próximo.",
           "DISM.exe /Online /Cleanup-Image /RestoreHealth", True),
    Script("files", "Conferir os arquivos do Windows", "Procura arquivos do sistema estragados e conserta. Leva de 10 a 20 minutos.",
           "sfc.exe /scannow", True),
    Script("disk", "Procurar erros no disco", "Confere o disco do Windows sem reiniciar. Só mostra os erros mais sérios, sem mexer neles.",
           "chkdsk.exe $env:SystemDrive /scan", True),
    Script("hibernate_off", "Desligar a hibernação",
           "Apaga o arquivo hiberfil.sys, que ocupa perto de 40% do tamanho da memória. Você perde a opção Hibernar e a inicialização rápida.",
           "powercfg.exe /hibernate off", True),
    Script("hibernate_on", "Ligar a hibernação de novo", "Desfaz o anterior.", "powercfg.exe /hibernate on", True),
)  # fmt: skip


def _only_windows() -> None:
    if not WINDOWS:
        raise ValidationError("Isto só funciona no Windows.")


# Settings


def is_on(tweak: Tweak) -> bool:
    """On only when every part is on. A setting that was never written has the value Windows comes with."""
    return WINDOWS and all(_read(folder, name, usual) == wanted for folder, name, wanted, usual in tweak.values)


def set_on(tweak: Tweak, on: bool) -> None:
    _only_windows()
    import winreg

    try:
        for folder, name, wanted, usual in tweak.values:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, folder, 0, winreg.KEY_SET_VALUE) as key:
                winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, wanted if on else usual)
    except OSError as exc:
        raise TaskfyError("O Windows não deixou mudar este ajuste.") from exc


def _read(folder: str, name: str, usual: int) -> object:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, folder) as key:
            return winreg.QueryValueEx(key, name)[0]
    except OSError:
        return usual


# Scripts


def _powershell() -> Path:
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"


def _encoded(code: str) -> str:
    return base64.b64encode(code.encode("utf-16-le")).decode("ascii")


def run(script: Script) -> str:
    """Run one of `SCRIPTS`. One for the administrator opens in a window of its own, where the person follows it."""
    _only_windows()
    if script not in SCRIPTS:
        raise ValidationError("Script desconhecido.")
    if script.administrator:
        code = (
            f"$Host.UI.RawUI.WindowTitle = 'Taskfy: {script.title}'\n{script.code}\n$ended = $LASTEXITCODE\n"
            "Read-Host 'Terminou. Aperte Enter para fechar'\nexit $ended"
        )
        ended = administrator.run(_powershell(), f"-NoProfile -EncodedCommand {_encoded(code)}")
        if ended is None:
            raise ValidationError("Nada foi feito: o pedido de administrador foi recusado.")
        return "Terminou." if ended == 0 else f"A janela fechou com o código {ended}. Pode não ter terminado."
    code = "[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false\n" + script.code + "\nexit $LASTEXITCODE"
    try:
        result = subprocess.run(
            [str(_powershell()), "-NoProfile", "-NonInteractive", "-EncodedCommand", _encoded(code)],
            capture_output=True, stdin=subprocess.DEVNULL, timeout=SCRIPT_SECONDS, creationflags=subprocess.CREATE_NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TaskfyError("O script não terminou.") from exc
    if result.returncode:
        raise TaskfyError(f"O script parou com o código {result.returncode}.")
    return "Terminou."


# What opens with Windows

_RUN = _NOW + r"\Run"
_RUN_32 = r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run"
_ALLOWED = _NOW + r"\Explorer\StartupApproved"
_FOLDER = r"Microsoft\Windows\Start Menu\Programs\Startup"


@dataclass(frozen=True)
class StartupEntry:
    name: str
    command: str
    on: bool
    mine: bool  # For this user only, so no administrator is needed to change it.
    place: str  # Where Windows keeps whether it is on: Run, Run32 or StartupFolder.


def startup_entries() -> list[StartupEntry]:
    if not WINDOWS:
        return []
    import winreg

    found = []
    for mine, folder, place in ((True, _RUN, "Run"), (False, _RUN, "Run"), (False, _RUN_32, "Run32")):
        root = winreg.HKEY_CURRENT_USER if mine else winreg.HKEY_LOCAL_MACHINE
        for name, command in _values(root, folder):
            found.append(StartupEntry(name, str(command), _allowed(mine, place, name), mine, place))
    for mine, base in ((True, os.environ.get("APPDATA")), (False, os.environ.get("PROGRAMDATA"))):
        with contextlib.suppress(OSError):
            for path in sorted((Path(base or "") / _FOLDER).iterdir()):
                if path.name.lower() != "desktop.ini":
                    on = _allowed(mine, "StartupFolder", path.name)
                    found.append(StartupEntry(path.name, str(path), on, mine, "StartupFolder"))
    return sorted(found, key=lambda entry: (not entry.on, entry.name.casefold()))


def _values(root: int, folder: str) -> list[tuple[str, object]]:
    import winreg

    try:
        with winreg.OpenKey(root, folder, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as key:
            return [winreg.EnumValue(key, place)[:2] for place in range(winreg.QueryInfoKey(key)[1])]
    except OSError:
        return []


def _allowed(mine: bool, place: str, name: str) -> bool:
    """The Task Manager writes an odd first byte when it turns something off."""
    import winreg

    root = winreg.HKEY_CURRENT_USER if mine else winreg.HKEY_LOCAL_MACHINE
    value = dict(_values(root, rf"{_ALLOWED}\{place}")).get(name)
    return not (isinstance(value, bytes) and value and value[0] & 1)


def set_startup(entry: StartupEntry, on: bool) -> None:
    """The same switch as the Task Manager: the program stays installed and can be turned on again."""
    _only_windows()
    if not entry.mine:
        raise ValidationError("Este vale para todos os usuários. Mude nas configurações do Windows.")
    import winreg

    # A Windows time, counted in tenths of a microsecond since 1601.
    moment = 0 if on else int((time.time() + 11_644_473_600) * 10_000_000)
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, rf"{_ALLOWED}\{entry.place}", 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, entry.name, 0, winreg.REG_BINARY, struct.pack("<IQ", 2 if on else 3, moment))
    except OSError as exc:
        raise TaskfyError("O Windows não deixou mudar este programa.") from exc
