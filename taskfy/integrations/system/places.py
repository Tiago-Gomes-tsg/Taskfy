"""Where the maintenance tools may look, and what they never touch."""

from __future__ import annotations

import os
import stat
import sys
from dataclasses import dataclass, field
from pathlib import Path

from taskfy.core.file_validation import is_far

# The conversations with Claude and the files of a conversation that is going on. They are not rubbish.
CLAUDE = ("claude", ".claude", "anthropic")


def _folder(name: str, fallback: Path) -> Path:
    return Path(os.environ.get(name) or fallback)


@dataclass(frozen=True)
class Places:
    """The folders of this person in Windows. The tests give pretend ones."""

    home: Path
    temp: Path
    local: Path
    roaming: Path
    windows: Path
    programs: tuple[Path, ...] = ()
    ours: tuple[Path, ...] = field(default=())  # The data of Taskfy and what it is running from.

    @classmethod
    def real(cls, *ours: Path) -> Places:
        home = Path.home()
        local = _folder("LOCALAPPDATA", home / "AppData/Local")
        inside = getattr(sys, "_MEIPASS", None)
        return cls(
            home=home,
            # Windows may give the short name of the folder, which does not compare with the long one.
            temp=_folder("TEMP", local / "Temp").resolve(),
            local=local,
            roaming=_folder("APPDATA", home / "AppData/Roaming"),
            windows=_folder("SYSTEMROOT", Path(r"C:\Windows")),
            programs=tuple(
                Path(os.environ[name]) for name in ("ProgramFiles", "ProgramFiles(x86)", "ProgramData") if os.environ.get(name)
            ),
            ours=tuple(path.resolve() for path in (*ours, *([Path(inside)] if inside else []))),
        )

    def protected(self, path: Path) -> bool:
        """Whether this path is, is inside of, or holds something that has to stay."""
        if is_far(path):
            return True
        path = Path(os.path.abspath(path))
        if any(within(path, one) or within(one, path) for one in self.ours):
            return True
        for root in (self.temp, self.local, self.roaming, self.home, self.home / ".cache"):
            if within(path, root) and path != root:
                first = path.relative_to(root).parts[0].casefold()
                if any(first == name or first.startswith(name + "-") for name in CLAUDE):
                    return True
        packages = self.local / "Packages"
        return within(path, packages) and path != packages and "claude" in path.relative_to(packages).parts[0].casefold()

    def of_system(self, path: Path) -> bool:
        """Windows and the installed programs. Removing a file by hand there breaks things."""
        path = Path(os.path.abspath(path))
        return any(within(path, one) for one in (self.windows, *self.programs))


def within(path: Path, root: Path) -> bool:
    return path.is_relative_to(root)


def is_link(found: os.DirEntry | os.stat_result) -> bool:
    """A shortcut to another place, or a file that is only in the cloud. Following it would leave the folder."""
    details = found if isinstance(found, os.stat_result) else found.stat(follow_symlinks=False)
    reparse = getattr(details, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
    return bool(reparse) or stat.S_ISLNK(details.st_mode)


def size_text(size: float) -> str:
    """As Windows shows it: 1 GB is 1024 MB."""
    for unit in ("bytes", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            break
        size /= 1024
    if unit in ("bytes", "KB") or size >= 100:
        return f"{size:.0f} {unit}"
    return f"{size:.1f} {unit}".replace(".", ",")
