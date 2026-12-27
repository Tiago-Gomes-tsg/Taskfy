"""Puts in one text the licences of everything that goes inside the program."""

from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXTS = Path(__file__).resolve().parent / "licencas"
# PySide6 only brings the text of the commercial licence, which is not the one Taskfy uses.
QT = {"pyside6", "pyside6-essentials", "pyside6-addons", "shiboken6"}
LINE = "=" * 78


def _name(text: str) -> str:
    return re.sub(r"[-_.]+", "-", re.match(r"[\w.-]+", text)[0]).lower()


def packages() -> dict[str, metadata.Distribution]:
    """The ones in requirements.txt and what they need, plus what PyInstaller adds."""
    lines = (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines()
    waiting = [_name(line) for line in lines if line and line[0] not in "#-"] + ["pyinstaller", "setuptools", "packaging"]
    found: dict[str, metadata.Distribution] = {}
    while waiting:
        if (name := waiting.pop()) in found:
            continue
        try:
            found[name] = metadata.distribution(name)
        except metadata.PackageNotFoundError:  # Only for another system.
            continue
        if name != "pyinstaller":
            waiting += [_name(item) for item in found[name].requires or [] if "extra ==" not in item]
    return dict(sorted(found.items()))


def write(target: Path) -> Path:
    parts = [(ROOT / "docs" / "licencas.md").read_text(encoding="utf-8")]
    for name, package in packages().items():
        if name in QT:
            continue
        texts = [item for item in package.files or [] if re.search(r"licen[cs]e|copying|notice", item.name, re.I) and item.suffix != ".py"]
        texts = [item for item in texts if ".dist-info" in str(item)]
        if not texts:
            raise RuntimeError(f"{name} has no licence text.")
        for item in texts:
            parts.append(f"{LINE}\n{name} {package.version}: {item.name}\n{LINE}\n\n{item.locate().read_text(encoding='utf-8', errors='replace')}")
    python = Path(sys.base_prefix) / "LICENSE.txt"
    parts.append(f"{LINE}\nPython {sys.version.split()[0]}\n{LINE}\n\n{python.read_text(encoding='utf-8', errors='replace')}")
    for path in sorted(TEXTS.glob("*.txt")):
        parts.append(f"{LINE}\n{path.stem.upper()}\n{LINE}\n\n{path.read_text(encoding='utf-8')}")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n\n".join(parts), encoding="utf-8")
    return target


if __name__ == "__main__":
    print(write(Path(sys.argv[1] if len(sys.argv) > 1 else "build/licencas/LICENCAS.txt")))
