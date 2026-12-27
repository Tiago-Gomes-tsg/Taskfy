"""Finds, installs and runs the protection tools. They only read, and each run is a click of the person."""

from __future__ import annotations

import os
import secrets
import shutil
import string
import subprocess
import tempfile
from pathlib import Path
from threading import Event

from taskfy.core.cyber.defenses import FAKE_KEY, Defense
from taskfy.core.errors import ValidationError
from taskfy.integrations.cyber.windows import NO_WINDOW

# Taskfy may be older than the installation and not see the new PATH, so the folder of winget comes first.
WINGET_FOLDER = r"%LOCALAPPDATA%\Microsoft\WinGet\Packages\{}_Microsoft.Winget.Source_8wekyb3d8bbwe"
# The folder being examined could bring settings that hide its own problems, so the tools get these instead.
SETTINGS = {"gitleaks-taskfy.toml": "[extend]\nuseDefault = true\n", "osv-taskfy.toml": ""}
DEFENDER = r"%ProgramFiles%\Windows Defender\MpCmdRun.exe"


def find(defense: Defense) -> str:
    if defense.key == "defender":
        path = os.path.expandvars(DEFENDER)
        return path if os.path.isfile(path) else ""
    if defense.key == "updates":
        return shutil.which("winget") or ""
    path = os.path.join(os.path.expandvars(WINGET_FOLDER.format(defense.package)), defense.program)
    return path if os.path.isfile(path) else shutil.which(defense.program) or ""


def command(defense: Defense, path: str, folder: Path | None, rule: Path | None) -> list[str]:
    target = str(folder)
    return {
        "defender": [path, "-Scan", "-ScanType", "3", "-File", target, "-DisableRemediation"],
        "updates": [path, "upgrade", "--source", "winget", "--disable-interactivity"],
        "yara": [path, "scan", "--output-format", "json", "--disable-warnings", str(rule), target],
        "secrets": [path, "dir", "--report-format", "json", "--report-path", "-", "--redact", "--no-banner",
                    "--exit-code", "0", "--config", "gitleaks-taskfy.toml", "--ignore-gitleaks-allow", target],
        # Call analysis would build the project, which runs what it brings.
        "packages": [path, "scan", "source", "--recursive", "--format", "json", "--config", "osv-taskfy.toml",
                     "--data-source", "deps.dev", "--no-call-analysis", "go", "--no-call-analysis", "rust", target],
    }[defense.key]


def run(arguments: list[str], stop: Event) -> tuple[int, str]:
    # The tools read settings from the folder they start in, so they start in one that is empty.
    with tempfile.TemporaryDirectory(prefix="taskfy-") as empty:
        for name, content in SETTINGS.items():
            Path(empty, name).write_text(content, "utf-8")
        process = subprocess.Popen(
            arguments, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, cwd=empty,
            creationflags=NO_WINDOW,
        )
        while True:
            try:
                output, _errors = process.communicate(timeout=0.5)
                return process.returncode, output.decode("utf-8", errors="replace")
            except subprocess.TimeoutExpired:
                if stop.is_set():
                    process.kill()
                    process.communicate()
                    raise ValidationError("Você parou antes do fim.") from None


def _winget(action: str, defense: Defense) -> int:
    path = shutil.which("winget")
    if not path:
        raise ValidationError("O winget não está neste Windows. Use o site oficial.")
    extra = ["--scope", "user"] if action == "install" else []
    result = subprocess.run(
        [path, action, "--id", defense.package, "--exact", "--source", "winget", "--silent", "--disable-interactivity", *extra],
        capture_output=True, stdin=subprocess.DEVNULL, timeout=900, creationflags=NO_WINDOW,
    )
    return result.returncode


def install(defense: Defense) -> None:
    """Winget downloads from the official page and compares the file with the known fingerprint."""
    code = _winget("install", defense)
    if not find(defense):
        raise ValidationError(f"A instalação não terminou (código {code & 0xFFFFFFFF:#x}). Veja se há internet.")


def remove(defense: Defense) -> None:
    _winget("uninstall", defense)
    if find(defense):
        raise ValidationError("A ferramenta não foi removida. Feche o que estiver usando ela e tente de novo.")


def prepare(defense: Defense, folder: Path) -> Path:
    """The files of the exercise. What the person changed is kept."""
    for name, text in defense.files.items():
        path = folder / name
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            if FAKE_KEY in text:
                letters = string.ascii_letters + string.digits
                text = text.replace(FAKE_KEY, "gh" + "p_" + "".join(secrets.choice(letters) for _ in range(36)))
            path.write_text(text, "utf-8")
    return folder
