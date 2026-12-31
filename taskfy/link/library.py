"""One list of files for all devices: which file is on which device."""

from __future__ import annotations

import hashlib
import logging
import mimetypes
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from taskfy.core.file_validation import ALLOWED_AUDIO_EXTENSIONS
from taskfy.link.errors import LinkError
from taskfy.link.store import LinkStore

logger = logging.getLogger(__name__)

VIDEO = {".mkv", ".webm", ".avi", ".mov", ".m4v"}
IMAGES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}
DOCUMENTS = {".doc", ".docx", ".odt", ".txt", ".md", ".xls", ".xlsx", ".ppt", ".pptx", ".csv"}
COMICS = {".zip": ".cbz", ".rar": ".cbr", ".7z": ".cb7"}  # On the shelf, these are comics, and the phone goes by the name.
BOOKS = {".epub", ".pdf", ".cbz", ".cbr", ".cb7"}  # The phone opens all but the last one, which it only lists.
KINDS = ("book", "music", "video", "image", "document", "other")
UNFINISHED = {".part", ".crdownload", ".tmp", ".partial"}
FILE_ID = re.compile(r"[0-9a-f]{32}")
SHA256 = re.compile(r"[0-9a-f]{64}")
COPY_SUFFIX = re.compile(r"-?[0-9a-f]{32}$")
MAX_FILES = 50_000


@dataclass(frozen=True)
class SharedFolder:
    path: Path  # It may also be a single file, such as a book that is read from where it is.
    label: str


@dataclass(frozen=True)
class Copy:
    device_id: str
    file_id: str
    folder: str
    path: str  # Known only for files of this device.


@dataclass(frozen=True)
class LibraryItem:
    sha256: str
    name: str
    title: str
    kind: str
    size: int
    copies: tuple[Copy, ...]

    def copy_on(self, device_id: str) -> Copy | None:
        return next((copy for copy in self.copies if copy.device_id == device_id), None)


def kind_of(path: Path) -> str:
    extension = path.suffix.lower()
    if extension in BOOKS:
        return "book"
    if extension in ALLOWED_AUDIO_EXTENSIONS - {".mp4"}:
        return "music"
    if extension in VIDEO or extension == ".mp4":
        return "video"
    if extension in IMAGES:
        return "image"
    return "document" if extension in DOCUMENTS else "other"


def content_type(name: str) -> str:
    extra = {
        ".epub": "application/epub+zip",
        ".cbz": "application/vnd.comicbook+zip",
        ".cbr": "application/vnd.comicbook-rar",
        ".opus": "audio/ogg",
    }
    guessed = extra.get(Path(name).suffix.lower()) or mimetypes.guess_type(name)[0]
    return guessed or "application/octet-stream"


class Library:
    def __init__(
        self,
        store: LinkStore,
        device_id: str,
        folders: Callable[[], list[SharedFolder]],
        titles: Callable[[], dict[str, str]] = dict,
    ):
        """`titles` gives nicer names to some files, such as books, by path."""
        self.store = store
        self.device_id = device_id
        self.folders = folders
        self.titles = titles
        self._scanning = threading.Lock()

    def scan(self, stopped: Callable[[], bool] = lambda: False) -> bool:
        """Bring the list of this device up to date. True when something changed."""
        with self._scanning:
            with self.store.scope() as db:
                known = {
                    row["path"]: row
                    for row in db.execute(
                        "SELECT * FROM files WHERE device_id = ?", (self.device_id,)
                    )
                }
            titles = self.titles()
            found, changed = set(), False
            for folder in self.folders():
                if (single := str(folder.path)) in known and not folder.path.exists():
                    found.add(single)  # Its disk may be off. It is still a book of the shelf, with its reading.
                for path in walk(folder.path):
                    if stopped() or len(found) >= MAX_FILES:
                        break
                    key = str(path)
                    if key in found:
                        continue
                    try:
                        stat = path.stat()
                        title = titles.get(key) or COPY_SUFFIX.sub("", path.stem) or path.stem
                        suffix = path.suffix.lower()
                        name = title + (COMICS.get(suffix, suffix) if key in titles else suffix)
                        row = known.get(key)
                        same = (
                            row and row["size"] == stat.st_size and row["modified"] == stat.st_mtime
                        )
                        # A newer version of the app may know the kind of a file that is already in the list.
                        kept = same and row["title"] == title and row["folder"] == folder.label
                        if kept and row["kind"] == kind_of(Path(name)):
                            found.add(key)
                            continue
                        sha256 = row["sha256"] if same else hash_file(path, stopped)
                    except OSError:
                        continue  # In use or without permission. It is tried again on the next scan.
                    if not sha256:
                        break
                    found.add(key)
                    changed = True
                    with self.store.scope() as db:
                        db.execute(
                            "DELETE FROM files WHERE device_id = ? AND path = ?",
                            (self.device_id, key),
                        )
                        db.execute(
                            "INSERT INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                            (
                                self.device_id,
                                row["file_id"] if same else uuid4().hex,
                                sha256,
                                name,
                                title,
                                kind_of(Path(name)),
                                folder.label,
                                stat.st_size,
                                stat.st_mtime,
                                key,
                            ),
                        )
            if stopped():
                return changed
            gone = [(self.device_id, path) for path in known if path not in found]
            if gone:
                with self.store.scope() as db:
                    db.executemany("DELETE FROM files WHERE device_id = ? AND path = ?", gone)
            return changed or bool(gone)

    def hashes(self) -> dict[str, str]:
        with self.store.scope() as db:
            return {
                row["path"]: row["sha256"]
                for row in db.execute(
                    "SELECT path, sha256 FROM files WHERE device_id = ? AND kind = 'book'",
                    (self.device_id,),
                )
            }

    def hashes_in(self, folder: Path) -> dict[str, str]:
        """Path to content of the files of this device inside a folder that is shared."""
        with self.store.scope() as db:
            rows = db.execute("SELECT path, sha256 FROM files WHERE device_id = ?", (self.device_id,)).fetchall()
        return {row["path"]: row["sha256"] for row in rows if Path(row["path"]).is_relative_to(folder)}

    def own_list(self) -> list[dict]:
        """What other devices get to know. Paths stay here."""
        with self.store.scope() as db:
            rows = db.execute(
                "SELECT file_id, sha256, name, title, kind, folder, size, modified "
                "FROM files WHERE device_id = ?",
                (self.device_id,),
            )
            return [dict(row) for row in rows]

    def replace_list(self, device_id: str, files: object) -> None:
        if not isinstance(files, list) or len(files) > MAX_FILES:
            raise LinkError("A lista de arquivos recebida não é válida.")
        rows = []
        try:
            for file in files:
                if not FILE_ID.fullmatch(file["file_id"]) or not SHA256.fullmatch(file["sha256"]):
                    raise ValueError
                kind = file["kind"] if file["kind"] in KINDS else "other"
                texts = (
                    safe_name(file["name"]),
                    str(file["title"])[:200],
                    kind,
                    str(file["folder"])[:80],
                )
                rows.append(
                    (
                        device_id,
                        file["file_id"],
                        file["sha256"],
                        *texts,
                        int(file["size"]),
                        float(file["modified"]),
                        "",
                    )
                )
        except (KeyError, TypeError, ValueError) as exc:
            raise LinkError("A lista de arquivos recebida não é válida.") from exc
        with self.store.scope() as db:
            db.execute("DELETE FROM files WHERE device_id = ?", (device_id,))
            db.executemany(
                "INSERT OR REPLACE INTO files VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
            )

    def items(self, *, search: str = "", kind: str = "") -> list[LibraryItem]:
        """Files of all devices. Equal files are one item with several copies."""
        with self.store.scope() as db:
            # The name used on this device comes first.
            rows = db.execute(
                "SELECT * FROM files ORDER BY device_id != ?, title COLLATE NOCASE",
                (self.device_id,),
            ).fetchall()
        groups: dict[str, list] = {}
        for row in rows:
            groups.setdefault(row["sha256"], []).append(row)
        words = search.casefold().split()
        items = []
        for sha256, group in groups.items():
            first = group[0]
            text = " ".join(f"{row['title']} {row['name']}" for row in group).casefold()
            if (kind and first["kind"] != kind) or not all(word in text for word in words):
                continue
            copies = tuple(
                Copy(r["device_id"], r["file_id"], r["folder"], r["path"]) for r in group
            )
            items.append(
                LibraryItem(
                    sha256, first["name"], first["title"], first["kind"], first["size"], copies
                )
            )
        return sorted(items, key=lambda item: item.title.casefold())

    def path_of(self, file_id: str) -> tuple[Path, str]:
        """Only files in the list can be asked for, and only by their id."""
        with self.store.scope() as db:
            row = db.execute(
                "SELECT path, name FROM files WHERE device_id = ? AND file_id = ?",
                (self.device_id, file_id),
            ).fetchone()
        if not row or not self._still_shared(Path(row["path"])):
            raise LinkError("Este arquivo não está mais compartilhado.", 404)
        return Path(row["path"]), row["name"]

    def _still_shared(self, path: Path) -> bool:
        if any(path == folder.path for folder in self.folders()):
            return True
        resolved = path.resolve()
        return any(resolved.is_relative_to(folder.path.resolve()) for folder in self.folders())


def safe_name(name: object) -> str:
    """A file name that came from another device, without anything that could leave the folder."""
    text = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name)).strip(" .")[:150]
    stem = text.rpartition(".")[0]
    if (stem or text).upper() in {"CON", "PRN", "AUX", "NUL"} or re.fullmatch(
        r"(COM|LPT)\d", (stem or text).upper()
    ):
        text = f"_{text}"
    return text or "arquivo"


def hash_file(path: Path, stopped: Callable[[], bool] = lambda: False) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(1024 * 1024):
            if stopped():
                return ""
            digest.update(chunk)
    return digest.hexdigest()


def walk(root: Path):
    if root.is_file():
        yield root
        return
    try:
        entries = sorted(root.iterdir())
    except OSError:
        return
    for entry in entries:
        if entry.name.startswith((".", "~$")) or entry.is_symlink() or entry.is_junction():
            continue
        if entry.is_dir():
            yield from walk(entry)
        elif (
            entry.is_file()
            and entry.suffix.lower() not in UNFINISHED
            and entry.name != "desktop.ini"
        ):
            yield entry
