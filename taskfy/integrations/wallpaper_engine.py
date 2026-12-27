"""Wallpaper Engine, through the commands it documents: help.wallpaperengine.io/en/functionality/cli.html."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import psutil

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.integrations.steam import library

PROGRAMS = ("wallpaper64.exe", "wallpaper32.exe")
SIMPLE = ("play", "pause", "stop", "mute", "unmute")


@dataclass(frozen=True, slots=True)
class Wallpaper:
    id: str
    title: str
    kind: str
    project: Path
    preview: Path | None


def find_folder(steam: Path | None) -> Path | None:
    for apps in library.libraries(steam) if steam else []:
        folder = apps / "common" / "wallpaper_engine"
        if any((folder / name).is_file() for name in PROGRAMS):
            return folder
    return None


def wallpapers(steam: Path, folder: Path) -> list[Wallpaper]:
    """Those from the Workshop, those of the person and those that came with the program."""
    places = [apps / "workshop" / "content" / str(library.WALLPAPER_ENGINE) for apps in library.libraries(steam)]
    places += [folder / "projects" / "myprojects", folder / "projects" / "defaultprojects"]
    found = []
    for place in places:
        for project in place.glob("*/project.json"):
            try:
                data = json.loads(project.read_text("utf-8-sig"))
                title, kind = str(data.get("title") or project.parent.name), str(data.get("type") or "").lower()
                # A wallpaper is made by anybody, and its preview is a file beside it.
                name = str(data.get("preview") or "")
                preview = project.parent / name if "/" not in name and "\\" not in name and ":" not in name else project.parent
            except (OSError, ValueError, AttributeError, RecursionError):
                continue
            # Without a type it is only a set of options for another wallpaper.
            if kind in ("scene", "video", "web"):
                identity = f"{place.name}/{project.parent.name}"
                found.append(Wallpaper(identity, title, kind, project, preview if preview.is_file() else None))
    return sorted(found, key=lambda item: item.title.casefold())


def running(folder: Path) -> Path | None:
    """The program that is open now. Its service, which has another name, does not take commands."""
    for process in psutil.process_iter(["name"]):
        if (name := (process.info["name"] or "").lower()) in PROGRAMS:
            return folder / name
    return None


def start(folder: Path) -> None:
    program = next(folder / name for name in PROGRAMS if (folder / name).is_file())
    try:
        subprocess.Popen([str(program)], cwd=folder)
    except OSError as exc:
        raise TaskfyError("Não foi possível abrir o Wallpaper Engine.") from exc


def command(folder: Path, *words: str) -> str:
    program = running(folder)
    if not program:
        raise ValidationError("O Wallpaper Engine está fechado. Abra o programa e tente de novo.")
    try:
        done = subprocess.run(
            [str(program), "-control", *words],
            cwd=folder,
            capture_output=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TaskfyError("O Wallpaper Engine não respondeu. Tente de novo.") from exc
    return done.stdout.decode("utf-8", errors="replace").strip()


def open_wallpaper(folder: Path, project: Path, monitor: int = 0) -> None:
    command(folder, "openWallpaper", "-file", str(project), "-monitor", str(int(monitor)))


def current(folder: Path, monitor: int = 0) -> Path | None:
    """The file of the wallpaper in use, asked to the program or read from its settings."""
    if running(folder):
        answer = command(folder, "getWallpaper", "-monitor", str(int(monitor)))
        if answer and Path(answer).is_absolute():
            return Path(answer)
    try:
        saved = json.loads((folder / "config.json").read_text("utf-8-sig"))
        mine = saved.get(os.environ.get("USERNAME", ""), {})
        chosen = mine["general"]["wallpaperconfig"]["selectedwallpapers"][f"Monitor{int(monitor)}"]["file"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return Path(chosen) if chosen else None
