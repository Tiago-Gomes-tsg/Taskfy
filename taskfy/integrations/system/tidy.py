"""Puts the loose files of a folder into folders by kind or by month, and can put everything back."""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import utc_now_iso
from taskfy.integrations.system.places import Places, is_link

KINDS = {
    "Imagens": ".jpg .jpeg .png .gif .webp .bmp .heic .svg .tif .tiff .ico .raw .avif",
    "Vídeos": ".mp4 .mkv .mov .avi .webm .wmv .m4v .mpg .mpeg",
    "Músicas": ".mp3 .wav .flac .ogg .opus .m4a .aac .wma .mid",
    "PDF": ".pdf",
    "Documentos": ".doc .docx .odt .rtf .txt .md .ppt .pptx .odp",
    "Planilhas": ".xls .xlsx .ods .csv .tsv",
    "Livros": ".epub .mobi .azw3 .cbz .cbr",
    "Instaladores": ".exe .msi .msix .appx .appxbundle .apk .iso .img",
    "Compactados": ".zip .rar .7z .tar .gz .bz2 .xz .zst",
    "Código": ".py .js .ts .html .css .json .xml .yml .yaml .java .c .cpp .cs .sql .sh .ps1 .bat .ipynb",
    "Projetos de arte": ".psd .ai .fig .blend .kra .xcf .afdesign .prproj .aep",
    "Fontes": ".ttf .otf .woff .woff2",
}
OTHERS = "Outros"
_BY_ENDING = {ending: kind for kind, endings in KINDS.items() for ending in endings.split()}
WAYS = {"kind": "Por tipo", "month": "Por mês"}
# A download that has not ended, and shortcuts, which are there to be clicked.
LEFT = (".crdownload", ".part", ".partial", ".download", ".tmp", ".lnk", ".url", ".ini")
# A folder with one of these is a project, and moving its files would break it.
PROJECT = (".git", "package.json", "pyproject.toml", "requirements.txt", "Cargo.toml", "go.mod", "pom.xml", "build.gradle", "CMakeLists.txt", "Makefile")
KEPT = 10  # How many times can be undone.


@dataclass(frozen=True)
class Move:
    source: Path
    target: Path
    size: int


def _check_folder(folder: Path, places: Places) -> None:
    # First, because only looking at a folder of the network already tells it who the person is.
    if folder == Path(folder.anchor) or places.of_system(folder) or places.protected(folder):
        raise ValidationError("Esta pasta é do Windows, de um programa, do Claude ou do Taskfy. Escolha uma pasta sua.")
    if not folder.is_dir():
        raise ValidationError("Esta pasta não existe.")
    for one in (folder, *folder.parents):
        if marks := [name for name in PROJECT if (one / name).exists()]:
            raise ValidationError(f"Esta pasta é de um projeto (tem {marks[0]}). Mudar os arquivos de lugar iria quebrá-lo.")


def plan(folder: Path, places: Places, way: str = "kind", older_than: int = 0) -> list[Move]:
    """What would go where. The folders inside are left alone."""
    _check_folder(folder, places)
    limit = datetime.now().timestamp() - older_than * 86400
    moves = []
    with os.scandir(folder) as entries:
        for entry in entries:
            details = entry.stat(follow_symlinks=False)
            ending = os.path.splitext(entry.name)[1].lower()
            hidden = getattr(details, "st_file_attributes", 0) & 6 or entry.name.startswith(".")
            if is_link(details) or not entry.is_file() or hidden or ending in LEFT or details.st_mtime > limit:
                continue
            kind = _BY_ENDING.get(ending, OTHERS)
            name = kind if way == "kind" else f"{datetime.fromtimestamp(details.st_mtime):%Y-%m}"
            moves.append(Move(Path(entry.path), folder / name / entry.name, details.st_size))
    return sorted(moves, key=lambda move: (move.target.parent.name, move.source.name.casefold()))


def _free(target: Path) -> Path:
    """The same name with a number when something is already there. Nothing is ever written over."""
    number, path = 2, target
    while path.exists():
        path = target.with_name(f"{target.stem} ({number}){target.suffix}")
        number += 1
    return path


def _move(source: Path, target: Path) -> Path:
    target.parent.mkdir(exist_ok=True)
    path = _free(target)
    # On Windows this refuses to write over another file, so a race cannot lose anything.
    source.rename(path)
    return path


class Tidier:
    """`history` is a file of its own, out of the settings, because it says which files to move."""

    def __init__(self, places: Places, history: Path):
        self.places = places
        self.history = history

    def plan(self, folder: Path, way: str = "kind", older_than: int = 0) -> list[Move]:
        return plan(folder, self.places, way, older_than)

    def apply(self, folder: Path, moves: Iterable[Move]) -> tuple[int, list[str]]:
        """Move the chosen files. Answers how many went and what could not go."""
        _check_folder(folder, self.places)
        done, failed = [], []
        try:
            for move in moves:
                if move.source.parent != folder or move.target.parent.parent != folder:
                    raise ValidationError("Este arquivo não é da pasta escolhida.")
                try:
                    done.append([move.source.name, str(_move(move.source, move.target).relative_to(folder))])
                except OSError:
                    failed.append(move.source.name)
        finally:
            if done:
                self._write([*self._read(), {"folder": str(folder), "at": utc_now_iso(), "moves": done}][-KEPT:])
        return len(done), failed

    def last(self) -> dict | None:
        """The last time files were moved: folder, moment and moves."""
        times = self._read()
        return times[-1] if times else None

    def undo(self) -> tuple[int, list[str]]:
        times = self._read()
        if not times:
            raise ValidationError("Não há nada para desfazer.")
        last = times.pop()
        folder = Path(last["folder"])
        _check_folder(folder, self.places)
        back, failed, kept = 0, [], []
        for name, place in last["moves"]:
            source, target = folder / place, folder / name
            try:
                if source.resolve().parent.parent != folder.resolve() or target.parent != folder:
                    raise OSError
                _move(source, target)
                back += 1
            except OSError:
                failed.append(name)
                if source.exists():
                    kept.append([name, place])
        for place in {Path(place).parent for _name, place in last["moves"]}:
            if (folder / place).is_dir() and not any((folder / place).iterdir()):
                (folder / place).rmdir()
        # What is still there and did not come back, such as an open file, can be tried again.
        self._write([*times, *([last | {"moves": kept}] if kept else [])])
        return back, failed

    def _read(self) -> list[dict]:
        try:
            found = json.loads(self.history.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        return [one for one in found if isinstance(one, dict) and {"folder", "at", "moves"} <= one.keys()] if isinstance(found, list) else []

    def _write(self, times: list[dict]) -> None:
        aside = self.history.with_suffix(".novo")
        aside.write_text(json.dumps(times, ensure_ascii=False), "utf-8")
        aside.replace(self.history)
