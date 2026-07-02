from __future__ import annotations

from pathlib import Path

from taskfy.app.config import project_root

SVG_DIR = project_root() / "taskfy" / "resources" / "svg"


def svg_path(name: str) -> Path:
    path = SVG_DIR / f"{name}.svg"
    if path.exists():
        return path
    return SVG_DIR / "tasks.svg"


def icon(name: str):
    from PySide6.QtGui import QIcon

    return QIcon(str(svg_path(name)))
