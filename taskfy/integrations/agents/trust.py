"""Whether the user already accepted, in Claude Code, what a project folder brings with it.

Without a window, `claude` skips that question and runs the hooks and the servers that the folder asks for. A folder
that was downloaded could then run any program as soon as a conversation opened in it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

OWN = (".claude", ".mcp.json", "CLAUDE.md", "CLAUDE.local.md")
# What the other agents read. They have no list of accepted folders that Taskfy can look at.
OF_OTHERS = (
    ".codex", ".grok", ".hermes", ".hermes.md", ".agents", ".cursor", ".cursorrules", "AGENTS.md", "AGENTS.override.md",
    "SOUL.md",
)  # fmt: skip


def _places(folder: Path) -> list[Path]:
    folder = folder.resolve()
    return [folder, *folder.parents]


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.normpath(path))


def is_trusted(folder: str, claude_home: Path) -> bool:
    """`claude_home` is the .claude folder of the user. The list of accepted folders is in the file beside it."""
    places = _places(Path(folder))
    if not _brings(places, claude_home, OWN):
        return True  # It brings nothing to run.
    try:
        projects = json.loads(claude_home.with_name(".claude.json").read_text("utf-8"))["projects"]
        accepted = {_key(path) for path, about in projects.items() if about.get("hasTrustDialogAccepted") is True}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return any(_key(place) in accepted for place in places)


def _brings(places: list[Path], claude_home: Path, names: tuple[str, ...]) -> bool:
    # What is in the home of the user is his own, not something that came with a project.
    homes = {claude_home.resolve().parent, Path.home().resolve()}
    return any((place / name).exists() for place in places if place not in homes for name in names)


def is_trusted_by_others(folder: str, claude_home: Path, accepted: list[str]) -> bool:
    """For Codex, Grok and Hermes. `accepted` are the folders that the person said yes to in Taskfy."""
    places = _places(Path(folder))
    if not _brings(places, claude_home, (*OWN, *OF_OTHERS)):
        return True
    known = {_key(path) for path in accepted}
    return any(_key(place) in known for place in places)
