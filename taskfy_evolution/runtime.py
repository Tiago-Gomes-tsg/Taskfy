"""Where things are, and how the programs of the self-improvement run."""

from __future__ import annotations

import contextlib
import hashlib
import os
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = bool(getattr(sys, "frozen", False))
WINDOWS = sys.platform.startswith("win")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)

# The executable carries its own source, so what is improved is always what is running.
SOURCE_ZIP = Path(__file__).with_name("fonte.zip")
SOURCE_ID = Path(__file__).with_name("fonte.id")
SOURCE_FOLDERS = ("taskfy", "taskfy_evolution", "tests", "docs", "packaging")
SOURCE_FILES = ("README.md", "LICENSE", "pyproject.toml", "requirements.txt", ".gitignore")
_SKIP = {"__pycache__", "fonte.zip", "fonte.id"}


def data_dir() -> Path:
    """The same folder as taskfy.app.config, which is not read here because it belongs to the version."""
    if override := os.getenv("TASKFY_DATA_DIR"):
        return Path(override).expanduser().resolve()
    if WINDOWS:
        return Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming")) / "Taskfy"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Taskfy"
    return Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "taskfy"


def evolution_dir(data: Path | None = None) -> Path:
    return (data or data_dir()) / "evolucao"


# The source


def _source_files(root: Path) -> Iterator[Path]:
    for folder in SOURCE_FOLDERS:
        for path in sorted((root / folder).rglob("*")):
            if path.is_file() and not _SKIP.intersection(path.relative_to(root).parts):
                yield path
    yield from (root / name for name in SOURCE_FILES if (root / name).is_file())


def pack_source(root: Path, target: Path) -> str:
    """Write the source to a zip and return its identity, which only depends on the contents."""
    digest = hashlib.sha256()
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in _source_files(root):
            name, content = path.relative_to(root).as_posix(), path.read_bytes()
            digest.update(f"{name}\0{len(content)}\0".encode() + content)
            archive.writestr(name, content)
    return digest.hexdigest()[:16]


@cache
def runtime_id() -> str:
    """Identity of the installed program. Improvements made for one do not open in another."""
    if FROZEN:
        try:
            return SOURCE_ID.read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    with tempfile.TemporaryDirectory(prefix="taskfy-fonte-") as temp:
        return pack_source(ROOT, Path(temp) / "fonte.zip")


def source_zip(folder: Path) -> Path:
    if FROZEN:
        return SOURCE_ZIP
    target = folder / "fonte.zip"
    pack_source(ROOT, target)
    return target


# Programs


def own_command() -> list[str]:
    return [sys.executable] if FROZEN else [sys.executable, "-m", "taskfy_evolution"]


def user_env() -> dict[str, str]:
    """This process's environment, for programs that need the user's account."""
    env = {
        key: value
        for key, value in os.environ.items()
        if key.upper() != "CLAUDECODE" and not key.upper().startswith("CLAUDE_CODE_")
    }
    if FROZEN:
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


_KEPT = ["SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "PATHEXT", "OS", "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMW6432", "PROGRAMDATA", "COMMONPROGRAMFILES", "LANG", "LC_ALL"]


def isolated_env(home: Path) -> dict[str, str]:
    """An environment without keys or accounts, whose personal folders are inside `home`.

    It keeps a mistake in new code away from the data of the user. It is not a sandbox: the program still has the
    rights of the user, which is why code that deletes, sends or runs things is only tested after approval.
    """
    env = {key: value for key, value in os.environ.items() if key.upper() in _KEPT}
    folders = {
        "USERPROFILE": home,
        "HOME": home,
        "APPDATA": home / "AppData" / "Roaming",
        "LOCALAPPDATA": home / "AppData" / "Local",
        "TEMP": home / "temp",
        "TMP": home / "temp",
        "TASKFY_DATA_DIR": home / "dados",
    }
    for folder in folders.values():
        folder.mkdir(parents=True, exist_ok=True)
    env |= {key: str(value) for key, value in folders.items()}
    env |= {"QT_QPA_PLATFORM": "offscreen", "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    if FROZEN:
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def kill_tree(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            creationflags=NO_WINDOW,
            check=False,
        )
    with contextlib.suppress(OSError):
        process.kill()


@dataclass(frozen=True)
class Result:
    code: int
    output: str


class Stopped(Exception):
    """The user asked to stop."""


def run(command: list[str], *, cwd: Path, env: dict[str, str], timeout: float, stop: threading.Event) -> Result:
    """Run a program to its end, or until the time is over or the user stops it."""
    with tempfile.TemporaryFile() as output:
        # A file and not a pipe: a program left behind by the first one would keep a pipe open.
        process = subprocess.Popen(
            command,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            creationflags=NO_WINDOW | LOW_PRIORITY,
        )
        end = time.monotonic() + timeout
        while process.poll() is None:
            if stop.is_set():
                kill_tree(process)
                raise Stopped
            if time.monotonic() > end:
                kill_tree(process)
                return Result(-1, f"Passou do tempo máximo de {round(timeout / 60)} min.")
            time.sleep(0.1)
        output.seek(0)
        return Result(process.returncode, output.read().decode("utf-8", "replace"))
