"""A folder of Markdown notes, the same that Obsidian calls a vault. Obsidian does not need to be open or installed."""

from __future__ import annotations

import json
import os
import posixpath
import re
import secrets
import shutil
import threading
from collections import Counter
from collections.abc import Collection, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import NamedTuple

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.text import fold
from taskfy.core.vault_text import Parsed, parse, relink, section

NOTE_LIMIT = 200_000
EDIT_LIMIT = 2_000_000
TRASH = ".trash"
IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
EXCERPT = 200
_BAD_NAME = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]+')
BASE = ".base"  # A table of the notes, of `bases.py`. It is a file of its own, and never a note.
RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?")


class Hit(NamedTuple):
    path: str
    line: str
    heading: str = ""


class Stamp(NamedTuple):
    """How a file was when it was read, to know whether someone else wrote in it."""

    changed: int
    size: int


@dataclass(frozen=True)
class Note:
    path: str
    stamp: Stamp
    text: str
    folded: str
    parsed: Parsed

    @property
    def name(self) -> str:
        return posixpath.basename(self.path)[:-3]

    @property
    def folder(self) -> str:
        return posixpath.dirname(self.path)

    @property
    def tags(self) -> tuple[str, ...]:
        return self.parsed.tags


# What was already read of each vault. The notes that did not change are not read again.
_known: dict[Path, dict[str, Note]] = {}
_lock = threading.Lock()


def known_vaults() -> list[Path]:
    """The vaults this computer's Obsidian already opened."""
    settings = Path(os.getenv("APPDATA", "")) / "obsidian" / "obsidian.json"
    try:
        vaults = json.loads(settings.read_text(encoding="utf-8")).get("vaults", {}).values()
        return [path for vault in vaults if (path := Path(str(vault.get("path", "")))).is_dir()]
    except (OSError, ValueError, AttributeError):
        return []


def clean_title(text: str) -> str:
    """A title as the name of a file that Windows, Obsidian and its links accept."""
    name = " ".join(_BAD_NAME.sub(" ", text).split()).strip(". ")[:100].rstrip(". ")
    if not name or RESERVED.fullmatch(name):
        raise ValidationError("Escreva um nome com letras ou números.")
    return name


class Vault:
    def __init__(self, folder: Path):
        self.folder = folder.resolve()
        if not self.folder.is_dir():
            raise ValidationError("A pasta de notas não foi encontrada.")

    @classmethod
    def create(cls, folder: Path) -> Vault:
        """Obsidian recognises a vault by its '.obsidian' folder."""
        (folder / ".obsidian").mkdir(parents=True, exist_ok=True)
        return cls(folder)

    # Reading

    def files(self, kinds: Collection[str] = (".md",), *, inside: str = "", strict: bool = False) -> dict[str, Stamp]:
        """Hidden folders hold settings and trash. A link to another place of the computer is not followed.

        What cannot be read is left out or, with `strict`, raises OSError.
        """
        found = {}
        pending = [self.folder / inside]
        while pending:
            try:
                entries = list(os.scandir(pending.pop()))
            except OSError:
                if strict:
                    raise
                continue
            for entry in entries:
                try:
                    if entry.name.startswith(".") or entry.is_symlink() or entry.is_junction():
                        continue
                    if entry.is_dir():
                        pending.append(Path(entry.path))
                    elif posixpath.splitext(entry.name)[1].lower() in kinds:
                        info = entry.stat()
                        path = Path(entry.path).relative_to(self.folder).as_posix()
                        found[path] = Stamp(info.st_mtime_ns, info.st_size)
                except OSError:
                    if strict:
                        raise
        return found

    def created(self, paths: Iterable[str]) -> dict[str, float]:
        """When each file was made, in seconds. Only Windows and macOS know it."""
        found = {}
        for path in paths:
            try:
                info = (self.folder / path).stat()
            except OSError:
                continue
            found[path] = getattr(info, "st_birthtime", info.st_mtime)
        return found

    def index(self, inside: str = "") -> dict[str, Note]:
        """Every note by its path, newest first, or only the ones of a folder. Slow only the first time."""
        files = self.files(inside=inside)
        with _lock:
            before = _known.get(self.folder, {})
        order = sorted(files, key=lambda path: (-files[path].changed, path))
        fresh = [path for path in order if path not in before or before[path].stamp != files[path]]
        texts = {}
        if fresh:
            # Most of the time goes in waiting for the disk and for the antivirus, so several are read at once.
            with ThreadPoolExecutor(8 if len(fresh) > 8 else 1) as readers:
                texts = dict(zip(fresh, readers.map(lambda path: self._load(self.folder / path)[:NOTE_LIMIT], fresh), strict=True))
        notes = {}
        for path in order:
            text = texts.get(path)
            notes[path] = before[path] if text is None else Note(path, files[path], text, fold(text), parse(text))
        with _lock:
            _known[self.folder] = (_known.get(self.folder, {}) | notes) if inside else notes
        return notes

    def notes(self) -> list[Path]:
        """Paths relative to the vault, newest first."""
        return [Path(path) for path in self.index()]

    def search(self, text: str, limit: int = 20) -> list[Hit]:
        """Notes with every word, the best first, with the line and the heading where they are. '#x' looks for a tag."""
        words = fold(text).split()
        tags = [word.lstrip("#") for word in words if word.startswith("#") and len(word) > 1]
        words = [word for word in words if not word.startswith("#")]
        found = []
        for order, note in enumerate(self.index().values()):
            own = [fold(tag) for tag in note.tags]
            if not all(any(tag == item or item.startswith(f"{tag}/") for item in own) for tag in tags):
                continue
            path = fold(note.path[:-3])
            if not all(word in path or word in note.folded for word in words):
                continue
            found.append((-self._score(note, words), order, note))
        found.sort(key=lambda item: item[:2])
        return [self._hit(note, words) for _score, _order, note in found[:limit]]

    @staticmethod
    def _score(note: Note, words: list[str]) -> float:
        name = fold(note.name)
        headings = [fold(item.text) for item in note.parsed.headings]
        score = 12.0 if words and " ".join(words) == name else 0.0
        for word in words:
            score += 6 * (word in name) + 3 * any(word in item for item in headings) + min(3, note.folded.count(word)) * 0.5
        if len(words) > 1 and " ".join(words) in note.folded:
            score += 3
        return score

    @staticmethod
    def _hit(note: Note, words: list[str]) -> Hit:
        best, line, number = 0, "", 0
        skip = 0
        rows = note.text.split("\n")
        if rows[0].strip() == "---" and note.parsed.properties:
            skip = next((index + 1 for index, item in enumerate(rows[1:], 1) if item.strip() in {"---", "..."}), 0)
        for index, item in enumerate(rows[skip:], skip):
            if not item.strip():
                continue
            folded = fold(item) if words else ""
            count = sum(word in folded for word in words)
            if not line or count > best:
                best, line, number = count, item.strip(), index
            if count == len(words):
                break
        if len(line) > EXCERPT:
            folded = fold(line)
            at = min((place for word in words if (place := folded.find(word)) >= 0), default=0)
            start = max(0, min(at - 60, len(line) - EXCERPT))
            line = ("…" if start else "") + line[start : start + EXCERPT] + ("…" if start + EXCERPT < len(line) else "")
        heading = next((item.text for item in reversed(note.parsed.headings) if item.line < number), "")
        return Hit(note.path, line, heading)

    def read(self, name: str, heading: str = "") -> str:
        path = self.find(name)
        text = self._load(self.folder / path)[:NOTE_LIMIT]
        if heading.strip():
            part = section(text, heading)
            if part is None:
                raise NotFoundError(f"A nota {path} não tem a seção “{heading}”.")
            return part
        return text

    def find(self, name: str) -> str:
        """The note of a path, or of a name as it is written in a link."""
        path = self._path(name)
        if path.is_file():
            return path.relative_to(self.folder).as_posix()
        if found := self.resolve(name):
            return found
        raise NotFoundError(f"Nota não encontrada: {name}")

    # Links

    def resolve(self, target: str, source: str = "", notes: Iterable[str] | None = None) -> str | None:
        """The note a link goes to, by the rules of Obsidian: the whole path, or only the name, whatever the capitals."""
        return Links(self.index() if notes is None else notes).resolve(target, source)

    def backlinks(self, path: str) -> list[Hit]:
        """The notes that link to this one, with the line of the link."""
        notes = self.index()
        links = Links(notes)
        found = []
        for note in notes.values():
            if note.path == path:
                continue
            target = next((item for item in note.parsed.links if links.resolve(item, note.path) == path), None)
            if target:
                line = next((row.strip() for row in note.text.split("\n") if target in row), "")
                found.append(Hit(note.path, line[:EXCERPT]))
        return found

    def outgoing(self, path: str) -> list[str]:
        notes = self.index()
        if not (note := notes.get(path)):
            return []
        links = Links(notes)
        found = (links.resolve(item, path) for item in note.parsed.links)
        return list(dict.fromkeys(item for item in found if item and item != path))

    def edges(self) -> tuple[list[Note], list[tuple[int, int]]]:
        """Every note and the pairs that are linked, for the map."""
        notes = self.index()
        links, order = Links(notes), {path: index for index, path in enumerate(notes)}
        pairs = set()
        for note in notes.values():
            for item in note.parsed.links:
                if (other := links.resolve(item, note.path)) and other != note.path:
                    pairs.add(tuple(sorted((order[note.path], order[other]))))
        return list(notes.values()), sorted(pairs)

    def tags(self) -> list[tuple[str, int]]:
        count: Counter[str] = Counter()
        shown: dict[str, str] = {}
        for note in self.index().values():
            for tag in note.tags:
                shown.setdefault(fold(tag), tag)
                count[fold(tag)] += 1
        return [(shown[key], number) for key, number in sorted(count.items(), key=lambda item: (-item[1], item[0]))]

    def image(self, target: str, source: str = "") -> Path | None:
        """A picture of the vault that a note shows, or None. Nothing outside the vault is ever touched."""
        target = target.strip().replace("\\", "/")
        if not target or target.startswith("/") or ":" in target or Path(target).suffix.lower() not in IMAGES:
            return None
        for start in dict.fromkeys((posixpath.dirname(source), "")):
            path = posixpath.normpath(posixpath.join(start, target))
            if path.startswith("..") or any(part.startswith(".") for part in path.split("/")):
                continue
            if (found := self._inside(self.folder / path)) and found.is_file():
                return found
        name = posixpath.basename(target).lower()
        for root, folders, files in os.walk(self.folder):
            folders[:] = [item for item in folders if not item.startswith(".")]
            for item in files:
                if item.lower() == name:
                    return self._inside(Path(root, item))
        return None

    def _inside(self, path: Path) -> Path | None:
        path = path.resolve()
        return path if path.is_relative_to(self.folder) else None

    # Writing

    def write(self, name: str, text: str, mode: str = "criar") -> str:
        """`mode` is criar, acrescentar or substituir. Replacing keeps the old note in the vault's trash."""
        path = self._path(name)
        exists = path.exists()
        if mode == "criar" and exists:
            raise ValidationError(f"A nota {name} já existe. Use acrescentar ou substituir.")
        if mode not in {"criar", "acrescentar", "substituir"}:
            raise ValidationError(f"Modo inválido: {mode}")
        path.parent.mkdir(parents=True, exist_ok=True)
        if mode == "acrescentar" and exists:
            before = self._exact(path)
            text = f"{before}{'' if before.endswith(chr(10)) or not before else chr(10)}{text}"
        elif mode == "substituir" and exists:
            self._keep(path)
        self._store(path, text)
        return path.relative_to(self.folder).as_posix()

    def put(self, name: str, text: str) -> None:
        """Write a note whatever is there now."""
        path = self._path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._store(path, text)

    def exact(self, name: str) -> str:
        """The whole note. An error when some letter cannot be read."""
        return self._exact(self._path(name))

    def attachment(self, name: str) -> Path | None:
        """Where a file that is not a note goes, or None when it would be hidden or outside the vault."""
        if name.startswith("/") or ":" in name or any(part.startswith(".") for part in name.split("/")):
            return None
        return self._inside(self.folder / name)

    def open(self, name: str) -> tuple[str, Stamp]:
        """The whole note, to be edited, and how its file was."""
        path = self._path(name)
        if not path.is_file():
            raise NotFoundError(f"Nota não encontrada: {name}")
        stamp = self.stamp(name)
        if stamp and stamp.size > EDIT_LIMIT:
            raise ValidationError("Esta nota é grande demais para abrir aqui.")
        return self._exact(path), stamp or Stamp(0, 0)

    def stamp(self, name: str) -> Stamp | None:
        try:
            info = self._path(name).stat()
        except OSError:
            return None
        return Stamp(info.st_mtime_ns, info.st_size)

    def save(self, name: str, text: str, seen: Stamp) -> tuple[Stamp, bool]:
        """Save what was edited. True when someone else changed the note in the meantime: that version goes to the trash."""
        path = self._path(name)
        now = self.stamp(name)
        clash = now is not None and now != seen and self._load(path) != text
        if clash:
            self._keep(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._store(path, text)
        return self.stamp(name) or seen, clash

    def rename(self, name: str, new_name: str) -> str:
        """Change the name or the folder of a note. The links to it follow."""
        path, target = self._path(name), self._path(new_name)
        if not path.is_file():
            raise NotFoundError(f"Nota não encontrada: {name}")
        if path.suffix.lower() != target.suffix.lower():
            raise ValidationError("Uma nota não vira base, nem uma base vira nota, só mudando o nome.")
        if target.exists() and target.samefile(path):  # Only the capitals change, and the disk answers the old ones.
            last = posixpath.basename(new_name.strip().replace("\\", "/"))
            target = target.with_name(last if last.lower().endswith((".md", BASE)) else f"{last}.md")
        old, new = (item.relative_to(self.folder).as_posix() for item in (path, target))
        if old == new:
            return new
        if target.exists() and not target.samefile(path):
            raise ValidationError(f"Já existe uma nota em {new}.")
        notes = self.index()
        before, after = Links(notes), Links([new if item == old else item for item in notes])
        changes = {}
        for note in notes.values():
            moving = note.path == old
            if moving or any(before.resolve(item, note.path) == old for item in note.parsed.links):
                try:
                    text = self._exact(self.folder / note.path)
                except ValidationError:
                    continue  # Not a text we can write back without harm.
                place = new if moving else note.path
                fresh = relink(text, note.path, place, lambda item, at=note.path: before.resolve(item, at), after.shortest, {old: new})
                if fresh != text:
                    changes[place] = fresh
        target.parent.mkdir(parents=True, exist_ok=True)
        os.replace(path, target)
        for place, text in changes.items():
            self._store(self.folder / place, text)
        return new

    def remove(self, name: str) -> str:
        """Move a note to the trash of the vault. Answers its place there, for `restore`."""
        path = self._path(name)
        if not path.is_file():
            raise NotFoundError(f"Nota não encontrada: {name}")
        return self._keep(path, move=True)

    def restore(self, kept: str, name: str) -> str:
        path, source = self._path(name), self.folder / TRASH / Path(kept).name
        if path.exists():
            raise ValidationError(f"Já existe uma nota em {name}.")
        if not source.is_file():
            raise NotFoundError("A nota não está mais na lixeira.")
        path.parent.mkdir(parents=True, exist_ok=True)
        os.replace(source, path)
        return path.relative_to(self.folder).as_posix()

    def daily(self, day: date) -> str:
        """The note of a day, created when it is missing, where the Daily notes of Obsidian keep it."""
        try:
            chosen = json.loads((self.folder / ".obsidian" / "daily-notes.json").read_text(encoding="utf-8"))
            chosen = chosen if isinstance(chosen, dict) else {}
        except (OSError, ValueError):
            chosen = {}
        shape = str(chosen.get("format") or "YYYY-MM-DD")
        if not re.fullmatch(r"(?:YYYY|MM|DD|[-_. /])+", shape):
            shape = "YYYY-MM-DD"
        title = shape.replace("YYYY", f"{day:%Y}").replace("MM", f"{day:%m}").replace("DD", f"{day:%d}")
        name = posixpath.join(str(chosen.get("folder") or "").strip("/ "), title)
        if not self._path(name).exists():
            text = ""
            if template := str(chosen.get("template") or ""):
                try:
                    text = self.read(template)
                except (NotFoundError, ValidationError):
                    text = ""
            now = datetime.now()
            for word, value in (("title", posixpath.basename(title)), ("date", f"{day:%Y-%m-%d}"), ("time", f"{now:%H:%M}")):
                text = text.replace(f"{{{{{word}}}}}", value)
            return self.write(name, text)
        return self._path(name).relative_to(self.folder).as_posix()

    def _keep(self, path: Path, *, move: bool = False) -> str:
        trash = self.folder / TRASH
        trash.mkdir(exist_ok=True)
        kept = trash / f"{path.stem} {datetime.now():%Y-%m-%d %H%M%S%f}{path.suffix}"
        if move:
            os.replace(path, kept)
        else:
            shutil.copy2(path, kept)
        return kept.name

    @staticmethod
    def _store(path: Path, text: str) -> None:
        """Write everything or nothing, with the line endings the note already had."""
        try:
            with path.open("rb") as file:
                windows = b"\r\n" in file.read(65_536)
        except OSError:
            windows = False
        text = text.replace("\r\n", "\n")
        fresh = path.with_name(f".{secrets.token_hex(6)}.taskfy")
        try:
            fresh.write_bytes((text.replace("\n", "\r\n") if windows else text).encode("utf-8"))
            os.replace(fresh, path)
        finally:
            fresh.unlink(missing_ok=True)

    def _path(self, name: str) -> Path:
        name = name.strip().replace("\\", "/")
        if not name:
            raise ValidationError("Informe o nome da nota.")
        # Before the disk is touched: only following a name that begins with // would make Windows call another computer.
        if name.startswith("/") or ":" in name or any(part.startswith(".") for part in name.split("/")):
            raise ValidationError("Nome de nota inválido.")
        path = (self.folder / (name if name.lower().endswith((".md", BASE)) else f"{name}.md")).resolve()
        if not path.is_relative_to(self.folder):
            raise ValidationError("A nota precisa ficar dentro da pasta de notas.")
        relative = path.relative_to(self.folder)
        if any(part.startswith(".") for part in relative.parts) or ":" in relative.as_posix():
            raise ValidationError("Nome de nota inválido.")
        return path

    @staticmethod
    def _load(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return ""

    @staticmethod
    def _exact(path: Path) -> str:
        """For what will be written back: a letter that cannot be read would be lost."""
        try:
            return path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError(f"A nota {path.stem} não está em UTF-8. Mudar por aqui estragaria os acentos.") from None
        except OSError as exc:
            raise ValidationError(f"Não foi possível ler a nota {path.stem}.") from exc


class Links:
    """Finds the note of each link. Made once for many links."""

    def __init__(self, notes: Iterable[str]):
        self._paths: dict[str, str] = {}
        self._names: dict[str, list[str]] = {}
        for path in notes:
            self._paths[path.lower()] = path
            self._names.setdefault(posixpath.basename(path).lower(), []).append(path)

    def resolve(self, target: str, source: str = "") -> str | None:
        target = target.strip().replace("\\", "/")
        target = target if target.lower().endswith(".md") else f"{target}.md"
        near = posixpath.normpath(posixpath.join(posixpath.dirname(source), target)).lower()
        whole = target.lstrip("/").lower()
        if target.startswith(("./", "../")) and near in self._paths:
            return self._paths[near]
        for path in (whole, near):
            if path in self._paths:
                return self._paths[path]
        found = [path for path in self._names.get(posixpath.basename(whole), []) if f"/{path.lower()}".endswith(f"/{whole}")]
        same = [path for path in found if posixpath.dirname(path) == posixpath.dirname(source)]
        return min(same or found, key=lambda path: (path.count("/"), path), default=None)

    def shortest(self, path: str) -> str:
        """How to write a link to this note: only the name, unless another note has it too."""
        alone = len(self._names.get(posixpath.basename(path).lower(), [])) < 2
        return (posixpath.basename(path) if alone else path)[:-3]
