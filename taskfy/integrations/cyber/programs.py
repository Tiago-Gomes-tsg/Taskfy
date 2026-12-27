"""Programs of others that the page can use. Nothing is installed here, and each start is a click of the person."""

from __future__ import annotations

import http.client
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from threading import Event

import psutil

from taskfy.core.cyber.lessons import LABS, Lab, Program
from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import is_far
from taskfy.integrations.cyber.windows import NO_WINDOW

OPENHACK_PORT = 6969
OPENHACK_SIGN = b"OpenHack"


def find(program: Program) -> str:
    for candidate in program.paths:
        path = os.path.expandvars(candidate)
        if os.path.isabs(path):
            if os.path.isfile(path):
                return path
        elif found := shutil.which(path):
            return found
    return ""


def start(path: str) -> None:
    subprocess.Popen([path], cwd=str(Path(path).parent))


def nmap(path: str, options: tuple[str, ...], address: str, stop: Event) -> str:
    command = [path, *options, *(["-6"] if ":" in address else []), address]
    process = subprocess.Popen(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW
    )
    while True:
        try:
            output, _ = process.communicate(timeout=0.5)
            return output.decode("utf-8", errors="replace").strip()
        except subprocess.TimeoutExpired:
            if stop.is_set():
                process.kill()
                process.communicate()
                raise ValidationError("Você parou a varredura.") from None


# Laboratories in Docker


def _docker(*arguments: str, timeout: int = 20) -> subprocess.CompletedProcess:
    path = shutil.which("docker")
    if not path:
        raise ValidationError("O Docker não está instalado.")
    return subprocess.run([path, *arguments], capture_output=True, timeout=timeout, creationflags=NO_WINDOW)


def docker_state() -> str:
    """missing, stopped or ready."""
    try:
        return "ready" if _docker("version", "--format", "{{.Server.Version}}").returncode == 0 else "stopped"
    except ValidationError:
        return "missing"
    except (OSError, subprocess.TimeoutExpired):
        return "stopped"


def docker_desktop() -> str:
    path = os.path.expandvars(r"%ProgramFiles%\Docker\Docker\Docker Desktop.exe")
    return path if os.path.isfile(path) else ""


def _container(lab: Lab) -> str:
    return f"taskfy-lab-{lab.key}"


def labs_running() -> set[str]:
    try:
        result = _docker("ps", "--filter", "name=taskfy-lab-", "--format", "{{.Names}}")
    except (ValidationError, OSError, subprocess.TimeoutExpired):
        return set()
    names = set(result.stdout.decode("utf-8", errors="replace").split())
    return {lab.key for lab in LABS if _container(lab) in names}


def start_lab(lab: Lab) -> None:
    """The lab is vulnerable on purpose, so it only listens on this computer."""
    ports = [part for port in lab.ports for part in ("-p", f"127.0.0.1:{port}:{port}")]
    result = _docker(
        "run", "--detach", "--rm", "--name", _container(lab), "--memory", "1500m",
        "--security-opt", "no-new-privileges", *ports, lab.image, timeout=1800,
    )
    if result.returncode:
        error = result.stderr.decode("utf-8", errors="replace")
        if "port is already allocated" in error or "bind" in error:
            raise ValidationError(f"A porta {lab.ports[0]} já está em uso por outro programa.")
        raise ValidationError("O laboratório não iniciou. Veja se o Docker está aberto e se há internet.")


def _answers(lab: Lab) -> bool:
    client = http.client.HTTPConnection("127.0.0.1", lab.ports[0], timeout=3)
    try:
        client.request("GET", lab.path)
        return client.getresponse().status < 500
    except (OSError, http.client.HTTPException):
        return False
    finally:
        client.close()


def wait_for_lab(lab: Lab, seconds: int = 180, pause: float = 1.5) -> None:
    """Docker says a lab is on long before its page opens, and it may still give up while starting."""
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if _answers(lab):
            return
        if lab.key not in labs_running():
            raise ValidationError("O laboratório fechou sozinho ao iniciar. Costuma ser falta de memória: feche programas e tente de novo.")
        time.sleep(pause)
    raise ValidationError("O laboratório está ligado, mas a página ainda não abriu. Espere mais um pouco e tente Abrir.")


def wait_for_docker(seconds: int = 180, pause: float = 3) -> bool:
    """False when it takes too long or writes down that it failed to start."""
    began, limit = time.time(), time.monotonic() + seconds
    failure = Path(os.path.expandvars(r"%LOCALAPPDATA%\Docker\backend.error.json"))
    while docker_state() != "ready":
        if time.monotonic() > limit or (failure.is_file() and failure.stat().st_mtime > began):
            return False
        time.sleep(pause)
    return True


def free_memory() -> int:
    """In megabytes."""
    return psutil.virtual_memory().available // 1024**2


def stop_lab(lab: Lab) -> None:
    if _docker("stop", _container(lab), timeout=60).returncode:
        raise ValidationError("O laboratório não parou. Tente pelo Docker Desktop.")


# OpenHack runs as its own program. Its AGPL code is not part of Taskfy.


def openhack_command(chosen: str) -> list[str]:
    """How to start it: an executable, or a folder with its source already built, which needs Bun."""
    path = Path(chosen) if chosen and not is_far(chosen) else None
    if path and path.is_file():
        return [str(path)]
    if path and (path / "bin" / "openhack").is_file() and (path / "dist" / "cli.js").is_file():
        bun = shutil.which("bun")
        return [bun, str(path / "bin" / "openhack")] if bun else []
    found = shutil.which("openhack")
    return [found] if found and not chosen else []


def openhack_running() -> bool:
    client = http.client.HTTPConnection("127.0.0.1", OPENHACK_PORT, timeout=2)
    try:
        client.request("GET", "/")
        return OPENHACK_SIGN in client.getresponse().read(200_000)
    except (OSError, http.client.HTTPException):
        return False
    finally:
        client.close()


def _openhack(command: list[str], *arguments: str) -> bool:
    environment = {**os.environ, "OPENHACK_TELEMETRY": "0", "DO_NOT_TRACK": "1"}
    result = subprocess.run(
        [*command, *arguments], capture_output=True, stdin=subprocess.DEVNULL, timeout=60,
        env=environment, creationflags=NO_WINDOW,
    )
    return result.returncode == 0


def start_openhack(command: list[str]) -> None:
    if not _openhack(command, "--no-open"):
        raise ValidationError("O OpenHack não iniciou. Abra pelo terminal para ver o motivo.")


def stop_openhack(command: list[str]) -> None:
    """It keeps running after Taskfy closes, so it is asked to finish by its own command."""
    if not _openhack(command, "dashboard", "stop"):
        raise ValidationError("O OpenHack não fechou. Se uma análise estiver terminando, tente de novo em instantes.")


# Scripts


def edit(path: Path) -> None:
    """Opening a .py file would run it, so the text goes to Notepad."""
    subprocess.Popen(["notepad.exe", str(path)])


def run_script(path: Path) -> None:
    """Open the script in a terminal of its own, where the person sees and answers everything."""
    if path.suffix == ".ps1":
        command = ["powershell.exe", "-NoLogo", "-NoExit", "-ExecutionPolicy", "RemoteSigned", "-File", str(path)]
    else:
        python = shutil.which("py") or shutil.which("python")
        if not python:
            raise ValidationError("Este script precisa do Python instalado.")
        command = [python, "-i", str(path)]
    if sys.platform != "win32":
        raise ValidationError("Abrir scripts só funciona no Windows por enquanto.")
    subprocess.Popen(command, cwd=str(path.parent), creationflags=subprocess.CREATE_NEW_CONSOLE)
