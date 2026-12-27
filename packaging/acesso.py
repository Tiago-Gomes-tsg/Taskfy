"""Builds the helper of the full access with the C# compiler that is part of Windows. Nothing is downloaded."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent / "acesso"
PARTS = ("System", "System.Core", "System.Drawing", "System.ServiceProcess", "System.Web.Extensions", "System.Windows.Forms")


def compiler() -> Path:
    return Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"


def helper(folder: Path, *, trial: bool = False) -> Path:
    """The path of the program. A `trial` only says what it would do with the mouse, and needs no administrator."""
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ("TaskfyAcessoProva.exe" if trial else "TaskfyAcesso.exe")
    command = [
        str(compiler()), "/nologo", "/utf8output", "/codepage:65001", "/optimize+", "/platform:x64", "/warnaserror+",
        f"/target:{'exe' if trial else 'winexe'}", f"/out:{target}", f"/win32manifest:{HERE / 'TaskfyAcesso.manifest'}",
        *(f"/reference:{part}.dll" for part in PARTS), *(["/define:PROVA"] if trial else []),
        str(HERE / "TaskfyAcesso.cs"),
    ]  # fmt: skip
    done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if done.returncode:
        raise RuntimeError(f"The helper was not built:\n{done.stdout}{done.stderr}")
    return target


if __name__ == "__main__":
    print(helper(Path(sys.argv[1] if len(sys.argv) > 1 else "build/acesso"), trial="--prova" in sys.argv))
