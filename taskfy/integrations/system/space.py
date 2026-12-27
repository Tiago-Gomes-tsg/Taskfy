"""What takes the room of a disk: folders, large files and repeated files. It only reads."""

from __future__ import annotations

import hashlib
import heapq
import os
import stat
from collections import defaultdict
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from taskfy.core.errors import ValidationError
from taskfy.integrations.system.cleaner import walk
from taskfy.integrations.system.places import Places, is_link

LARGEST = 200
KEPT = 10 * 1024**2  # Smaller folders are counted in the one that holds them, but have no line of their own.
REPEATED_FROM = 1024**2
SAMPLE = 64 * 1024
TELL_EVERY = 2000
PROGRAMS = frozenset(("node_modules", "venv", "env", "site-packages", "steamapps", "$recycle.bin", "system volume information"))


@dataclass(frozen=True)
class BigFile:
    path: Path
    size: int
    modified: float


@dataclass(frozen=True)
class SpaceMap:
    root: Path
    size: int
    files: int
    refused: int  # Folders Windows did not let us see.
    folders: dict[Path, list[tuple[Path, int]]]  # The folders inside each folder, the largest first.
    sizes: dict[Path, int]
    largest: list[BigFile]


def _check(stop: Event) -> None:
    if stop.is_set():
        raise ValidationError("Você parou antes do fim.")


def scan(root: Path, stop: Event, tell: Callable[[int, int], object] = lambda _files, _size: None) -> SpaceMap:
    if not root.is_dir():
        raise ValidationError("Esta pasta não existe mais.")
    seen: list[tuple[str, int]] = [(str(root), -1)]  # Each folder and the place of the one that holds it.
    own: list[int] = []
    largest: list[tuple[int, str, float]] = []
    files = total = refused = 0
    for folder, _parent in seen:  # It grows while we go.
        place = len(own)
        own.append(0)
        if place % 200 == 0:
            _check(stop)
        if place % TELL_EVERY == 0:
            tell(files, total)
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    with suppress(OSError):
                        details = entry.stat(follow_symlinks=False)
                        if is_link(details):
                            continue
                        if stat.S_ISDIR(details.st_mode):
                            seen.append((entry.path, place))
                            continue
                        files += 1
                        total += details.st_size
                        own[place] += details.st_size
                        item = (details.st_size, entry.path, details.st_mtime)
                        if len(largest) < LARGEST:
                            heapq.heappush(largest, item)
                        elif item > largest[0]:
                            heapq.heapreplace(largest, item)
        except OSError:
            refused += 1
    inside: dict[Path, list[tuple[Path, int]]] = defaultdict(list)
    sizes = {root: 0}
    for place in range(len(own) - 1, 0, -1):  # The ones inside always come after the one that holds them.
        path, parent = seen[place]
        own[parent] += own[place]
        if own[place] >= KEPT or parent == 0:
            sizes[Path(path)] = own[place]
            inside[Path(seen[parent][0])].append((Path(path), own[place]))
    sizes[root] = own[0]
    for children in inside.values():
        children.sort(key=lambda item: -item[1])
    biggest = [BigFile(Path(path), size, moment) for size, path, moment in sorted(largest, reverse=True)]
    return SpaceMap(root, own[0], files, refused, dict(inside), sizes, biggest)


def _digest(path: Path, stop: Event, limit: int = 0) -> str:
    code = hashlib.blake2b(digest_size=20)
    with path.open("rb") as file:
        if limit:
            code.update(file.read(limit))
        else:
            while piece := file.read(1024**2):
                _check(stop)
                code.update(piece)
    return code.hexdigest()


def repeated(root: Path, places: Places, stop: Event, tell: Callable[[str], object] = lambda _text: None) -> list[list[BigFile]]:
    """Groups of files with the same content, byte by byte. The first of each group is the oldest."""
    if places.of_system(root) or root == Path(root.anchor):
        raise ValidationError("Escolha uma pasta sua. No Windows e nos programas os arquivos repetidos são de propósito.")
    by_size: dict[int, list[BigFile]] = defaultdict(list)

    def enter(folder: Path) -> bool:
        """Programs and projects keep copies on purpose, and stop working without them."""
        return not (
            folder.name.startswith(".") or folder.name.lower() in PROGRAMS or folder in (places.local, places.roaming, places.local.parent)
            or places.of_system(folder) or (folder / ".git").exists()
        )  # fmt: skip

    for entry, details in walk(root, stop, enter):
        if stat.S_ISDIR(details.st_mode) or details.st_size < REPEATED_FROM:
            continue
        path = Path(entry.path)
        if not places.of_system(path) and not places.protected(path):
            by_size[details.st_size].append(BigFile(path, details.st_size, details.st_mtime))
    alike = [group for group in by_size.values() if len(group) > 1]
    for number, limit in enumerate((SAMPLE, 0), start=1):
        following = []
        for place, group in enumerate(alike):
            _check(stop)
            tell(f"Comparando, etapa {number} de 2: {place + 1} de {len(alike)}")
            by_content: dict[str, list[BigFile]] = defaultdict(list)
            for item in group:
                with suppress(OSError):
                    by_content[_digest(item.path, stop, limit)].append(item)
            following += [same for same in by_content.values() if len(same) > 1]
        alike = following
    groups = [_different(group) for group in alike]
    return sorted(
        (sorted(group, key=lambda item: item.modified) for group in groups if len(group) > 1),
        key=lambda group: -group[0].size * (len(group) - 1),
    )


def _different(group: list[BigFile]) -> list[BigFile]:
    """Two names of one same file take the room of one, so deleting one of them gives nothing back."""
    known: dict[tuple[int, int], BigFile] = {}
    for item in group:
        with suppress(OSError):
            details = item.path.stat()
            known.setdefault((details.st_dev, details.st_ino), item)
    return list(known.values())


def _move_to_trash(path: Path) -> bool:
    from PySide6.QtCore import QFile

    return QFile(str(path)).moveToTrash()


def to_bin(path: Path, places: Places) -> None:
    """Send one file of the person to the recycle bin of Windows, from where it can come back."""
    try:
        details = path.lstat()
    except OSError as exc:
        raise ValidationError(f"{path.name} não está mais lá.") from exc
    if places.of_system(path) or places.protected(path) or getattr(details, "st_file_attributes", 0) & 4:
        raise ValidationError(f"{path.name} é do Windows, de um programa, do Claude ou do Taskfy. Não vai para a Lixeira.")
    if is_link(details) or not stat.S_ISREG(details.st_mode):
        raise ValidationError(f"{path.name} não é um arquivo comum.")
    if not _move_to_trash(path):
        raise ValidationError(f"{path.name}: o Windows não mandou para a Lixeira. Pode estar em uso ou ser grande demais para ela.")
