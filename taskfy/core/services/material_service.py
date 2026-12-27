from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from taskfy.core.errors import (
    IntegrationUnavailableError,
    NotFoundError,
    TaskfyError,
    ValidationError,
)
from taskfy.core.models.entities import Material
from taskfy.core.notebook_text import PASSAGE, Passage, split
from taskfy.core.repositories.material_repository import MaterialRepository
from taskfy.core.services.notebook_service import NotebookService
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.text import fold
from taskfy.core.time_utils import utc_now_iso
from taskfy.integrations import ocr
from taskfy.integrations.speech import lecture, whisper
from taskfy.link.errors import LinkError
from taskfy.link.library import LibraryItem, kind_of, safe_name, walk
from taskfy.link.service import LinkService, free_path

logger = logging.getLogger(__name__)
FOLDER = "study.materials"
SEEN_HERE = "study.materials.here"  # What this device had in the folder the last time, to notice what left.
MOST = 5_000
READABLE = {".pdf", ".epub", ".txt", ".md", ".docx"}
LEFT_OUT = lecture.SUBTITLES  # They are read together with their video.
NOT_READ = "O Taskfy ainda não lê este tipo de arquivo. Funcionam vídeo, áudio, foto, PDF, EPUB, Word e texto."


@dataclass(slots=True)
class Job:
    """A file being read for a notebook."""

    material: Material
    notebook_id: int
    for_ai: bool
    percent: int | None = None  # None while it waits.
    error: str = ""


class MaterialService:
    """The folder where the person keeps classes in video, photos, prints and documents, on any disk.

    The folder is also shared with the person's other devices. What a file says is read once, on this computer, and
    becomes a source of a notebook: the speech of a video, the text of an image, the pages of a document.
    """

    def __init__(
        self,
        materials: MaterialRepository,
        settings: SettingsService,
        notebooks: NotebookService,
        link: LinkService,
        voice: Path,
        cache: Path,
    ):
        self.materials = materials
        self.settings = settings
        self.notebooks = notebooks
        self.link = link
        self.voice = voice
        self.cache = cache
        self.changed: Callable[[], object] = lambda: None  # Called from other threads.
        self._jobs: list[Job] = []
        self._lock = threading.Lock()
        self._scanning = threading.Lock()
        self._stop = threading.Event()
        self._working = False

    # Folder

    def folder(self) -> Path | None:
        found = self.settings.get(FOLDER)
        return Path(found) if found else None

    def choose(self, folder: Path) -> None:
        folder = folder.expanduser().resolve()
        if folder == Path(folder.anchor):
            raise ValidationError("Escolha ou crie uma pasta dentro do disco, e não o disco inteiro.")
        before = self.folder()
        self.link.share_folder(folder)  # Refuses the folder with the data of Taskfy.
        if before and before != folder:
            self.link.unshare_folder(before)
        self.settings.set(FOLDER, str(folder))
        self.settings.set(SEEN_HERE, "[]")

    def new_course(self, name: str) -> None:
        name = safe_name(" ".join(name.split()))
        try:
            (self._root() / name).mkdir()
        except FileExistsError:
            raise ValidationError("Já existe um curso com esse nome.") from None
        except OSError as exc:
            raise ValidationError("Não foi possível criar a pasta do curso.") from exc

    def add_files(self, course: str, paths: list[Path], progress: Callable[[int], object] = lambda _n: None) -> int:
        """Copy files into a course. The originals stay where they are. Slow: call it from a background thread."""
        target = self._inside(course) if course else self._root()
        done = 0
        for path in paths:
            if path.parent.resolve() == target.resolve():
                continue
            fresh = free_path(target / path.name)
            partial = fresh.with_name(fresh.name + ".part")
            try:
                shutil.copy2(path, partial)
                partial.rename(fresh)
            except OSError as exc:
                partial.unlink(missing_ok=True)
                raise ValidationError(f"Não foi possível copiar {path.name}. Confira o espaço em disco.") from exc
            done += 1
            progress(done)
        return done

    def _root(self) -> Path:
        folder = self.folder()
        if not folder:
            raise ValidationError("Escolha antes a pasta de materiais.")
        if not folder.is_dir():
            raise NotFoundError(f"A pasta {folder} não está disponível. O disco está conectado?")
        return folder

    def _inside(self, key: str) -> Path:
        """The path of a key, which may have come from another device and must not leave the folder."""
        root = self._root().resolve()
        path = (root / PurePosixPath(key)).resolve()
        if not path.is_relative_to(root):
            raise ValidationError("Este material não está na pasta de materiais.")
        return path

    def scan(self) -> bool:
        """Bring the list up to date with the folder. True when something changed."""
        folder = self.folder()
        if not folder or not folder.is_dir():
            return False
        with self._scanning:
            return self._scan(folder)

    def _scan(self, folder: Path) -> bool:
        hashes = self.link.library.hashes_in(folder)
        here: dict[str, tuple[str, str, int, str]] = {}
        for path in walk(folder):
            if len(here) >= MOST:
                break
            if path.suffix.lower() in LEFT_OUT:
                continue
            key = path.relative_to(folder).as_posix()
            try:
                here[key] = (key, kind_of(path), path.stat().st_size, hashes.get(str(path), ""))
            except OSError:
                continue
        known = {item.key: item for item in self.materials.list_all()}
        changed = self._follow_moves(here, known)
        if changed:
            known = {item.key: item for item in self.materials.list_all()}
        if fresh := [item for key, item in here.items() if key not in known]:
            self.materials.add(fresh)
            changed = True
        for key, (_key, kind, size, sha256) in here.items():
            item = known.get(key)
            if item and (item.size != size or (sha256 and item.sha256 != sha256)):
                self.materials.update(item.id, kind=kind, size=size, sha256=sha256)
                changed = True
        for key in self._seen_here() - here.keys():
            # Gone from here. What another device still has, or the person already used, stays in the list.
            item = known.get(key)
            if item and not (item.notebook_id or item.seen_at or self._elsewhere(item)):
                self.materials.delete(item.id)
                changed = True
        self.settings.set(SEEN_HERE, json.dumps(sorted(here)))
        return changed

    def _follow_moves(self, here: dict, known: dict[str, Material]) -> bool:
        """A file renamed or moved to another course keeps its notebook, its marks and its place in the sources."""
        gone = {known[key].sha256: key for key in self._seen_here() - here.keys() if key in known and known[key].sha256}
        moved = False
        for key, (_key, _kind, _size, sha256) in here.items():
            if key not in known and (old := gone.pop(sha256, None) if sha256 else None):
                self.materials.rename(old, key)
                moved = True
        return moved

    def _seen_here(self) -> set[str]:
        try:
            return {str(key) for key in json.loads(self.settings.get(SEEN_HERE) or "[]")}
        except (ValueError, TypeError):
            return set()

    def _elsewhere(self, item: Material) -> bool:
        try:
            return bool(item.sha256 and self.link.find_item(item.sha256))
        except (LinkError, TaskfyError):
            return False

    # Reading

    def courses(self) -> list[tuple[str, list[Material]]]:
        """Each folder with its files, in the order of the classes: 1, 2, 10."""
        groups: dict[str, list[Material]] = {}
        for item in self.materials.list_all():
            groups.setdefault(item.course, []).append(item)
        folder = self.folder()
        if folder and folder.is_dir():
            for path in folder.iterdir():
                if path.is_dir() and not path.name.startswith("."):
                    groups.setdefault(path.name, [])
        for items in groups.values():
            items.sort(key=lambda item: (item.position is None, item.position or 0, natural_order(item.title)))
        # A course whose files are all in modules inside it does not need an empty entry.
        names = [name for name, items in groups.items() if items or not any(other.startswith(f"{name}/") for other in groups)]
        return [(name, groups[name]) for name in sorted(names, key=natural_order)]

    def get(self, material_id: int) -> Material:
        item = self.materials.get(material_id)
        if not item:
            raise NotFoundError("Este material não está mais na lista.")
        return item

    def by_key(self, key: str) -> Material | None:
        return self.materials.by_key(key) if key else None

    def path(self, item: Material) -> Path | None:
        """The file, when it is on this computer."""
        try:
            path = self._inside(item.key)
        except TaskfyError:
            return None
        return path if path.is_file() else None

    def address(self, item: Material) -> str:
        """What the player opens: the file, or the same one on another device that is on now."""
        if path := self.path(item):
            return str(path)
        if item.sha256:
            try:
                return self.link.stream_url(item.sha256)
            except (LinkError, TaskfyError):
                pass
        raise NotFoundError(f"“{item.title}” não está neste computador, nem em um aparelho ligado agora.")

    def next_of(self, item: Material) -> Material | None:
        items = [other for name, items in self.courses() if name == item.course for other in items if other.kind == "video"]
        after = items[[other.id for other in items].index(item.id) + 1 :] if any(o.id == item.id for o in items) else []
        return after[0] if after else None

    # Marks

    def move(self, item: Material, step: int) -> None:
        items = next((items for name, items in self.courses() if name == item.course), [])
        at = next((n for n, other in enumerate(items) if other.id == item.id), None)
        if at is None or not 0 <= at + step < len(items):
            return
        items.insert(at + step, items.pop(at))
        for number, other in enumerate(items):
            if other.position != number:
                self.materials.update(other.id, position=number)

    def mark_seen(self, item: Material, seen: bool) -> None:
        self.materials.update(item.id, seen_at=utc_now_iso() if seen else None, **({"stopped_at": 0} if seen else {}))

    def keep_place(self, item: Material, seconds: int) -> None:
        self.materials.update(item.id, stopped_at=max(0, seconds))

    def tie(self, item: Material, notebook_id: int | None) -> None:
        self.materials.update(item.id, notebook_id=notebook_id)

    def set_for_ai(self, item: Material, allowed: bool) -> None:
        """Holds for the file and for every source read from it."""
        self.materials.update(item.id, for_ai=int(allowed))
        self.notebooks.notebooks.set_material_for_ai(item.key, allowed)

    def kept_from_ai(self) -> list[Path]:
        """Files that no AI may read: those marked, their subtitles, and what was heard in every video."""
        self.cache.mkdir(parents=True, exist_ok=True)  # The rule covers what is inside only when it is a folder.
        found = [self.cache]
        for item in self.materials.list_all():
            if not item.for_ai and (path := self.path(item)):
                found += [path, *lecture.subtitle_files(path)]
        return found

    def open_to_ai(self, items: list[LibraryItem]) -> list[LibraryItem]:
        """The shared files without those that the person kept for themselves."""
        kept = [item for item in self.materials.list_all() if not item.for_ai]
        if not kept:
            return items
        paths = {str(path) for item in kept if (path := self.path(item))}
        hashes = {item.sha256 for item in kept if item.sha256}
        return [item for item in items if item.sha256 not in hashes and not any(copy.path in paths for copy in item.copies)]

    # Reading what a file says

    def can_read(self, item: Material) -> bool:
        suffix = PurePosixPath(item.key).suffix.lower()
        return item.kind in ("video", "music") or suffix in READABLE or suffix in ocr.EXTENSIONS

    def needs_voice(self, item: Material) -> bool:
        """Whether the speech recognition still has to be installed for this file."""
        path = self.path(item)
        return item.kind in ("video", "music") and not whisper.ready(self.voice) and not (path and lecture.subtitles(path))

    def use(self, item: Material, notebook_id: int, *, for_ai: bool = True) -> None:
        """Read the file in the background and add it to the notebook as a source."""
        self.notebooks.get(notebook_id)
        if not self.can_read(item):
            raise ValidationError(NOT_READ)
        if any(source.material == item.key for source in self.notebooks.sources(notebook_id)):
            raise ValidationError(f"“{item.title}” já é uma fonte deste caderno.")
        if not self.path(item):
            raise NotFoundError(f"“{item.title}” não está neste computador. Baixe antes, em Arquivos.")
        if self.needs_voice(item):
            raise IntegrationUnavailableError("Para entender vídeos, instale o reconhecimento de voz em Agente, Conexões.")
        self.tie(item, notebook_id)
        self.set_for_ai(item, for_ai)
        with self._lock:
            if any(job.material.id == item.id and not job.error for job in self._jobs):
                raise ValidationError(f"“{item.title}” já está sendo lido.")
            self._jobs = [job for job in self._jobs if job.material.id != item.id]
            self._jobs.append(Job(item, notebook_id, for_ai))
            if not self._working:
                self._working = True
                self._stop = threading.Event()
                threading.Thread(target=self._work, name="study-materials", daemon=True).start()
        self.changed()

    def jobs(self) -> list[Job]:
        with self._lock:
            return list(self._jobs)

    def cancel(self, material_id: int) -> None:
        """What was already heard is kept, and the next try goes on from there."""
        with self._lock:
            job = next((job for job in self._jobs if job.material.id == material_id), None)
            if not job:
                return
            self._jobs.remove(job)
            if job.percent is not None:
                self._stop.set()
        self.changed()

    def close(self) -> None:
        with self._lock:
            self._jobs.clear()
            self._stop.set()

    def _work(self) -> None:
        while True:
            with self._lock:
                job = next((job for job in self._jobs if not job.error), None)
                if not job:
                    self._working = False
                    return
                job.percent = 0
                self._stop = stop = threading.Event()
            try:
                passages = self._passages(job, stop)
                if not stop.is_set():
                    # The person may have changed their mind about the AI while it was read.
                    allowed = self.get(job.material.id).for_ai
                    kind = PurePosixPath(job.material.key).suffix.lower().removeprefix(".")
                    self.notebooks.add_passages(
                        job.notebook_id, job.material.title, kind, passages, for_ai=allowed, material=job.material.key
                    )
                error = ""
            except TaskfyError as exc:
                error = str(exc)
            except Exception:
                logger.exception("Falha ao ler um material de estudo")
                error = f"Não foi possível ler “{job.material.title}”."
            with self._lock:
                if error and job in self._jobs:
                    job.error, job.percent = error, None
                elif job in self._jobs:
                    self._jobs.remove(job)
            self.changed()

    def _passages(self, job: Job, stop: threading.Event) -> list[Passage]:
        path = self.path(job.material)
        if not path:
            raise NotFoundError(f"“{job.material.title}” não está mais neste computador.")
        if job.material.kind in ("video", "music"):
            return spoken_passages(self._speech(path, job, stop))
        if path.suffix.lower() in ocr.EXTENSIONS:
            return split(ocr.read(path))
        return self.notebooks.read(path)

    def _speech(self, path: Path, job: Job, stop: threading.Event) -> lecture.Said:
        if found := lecture.subtitles(path):
            return found
        about = path.stat()
        mark = hashlib.sha256(f"{job.material.key}|{about.st_size}|{about.st_mtime_ns}".encode()).hexdigest()[:32]
        kept = self.cache / f"{mark}.json"
        said, start, done = _read_kept(kept)
        if done:
            return said

        def keep(heard: lecture.Said, until: int, length: float) -> None:
            job.percent = min(99, int(until * 100 / max(1, length)))
            self.cache.mkdir(parents=True, exist_ok=True)
            partial = kept.with_suffix(".part")
            partial.write_text(json.dumps([heard, until, until >= length], ensure_ascii=False), encoding="utf-8")
            partial.replace(kept)
            self.changed()

        return lecture.transcribe(self.voice, path, stop, said, start, keep)


def _read_kept(file: Path) -> tuple[lecture.Said, int, bool]:
    try:
        said, start, done = json.loads(file.read_text(encoding="utf-8"))
        return [(int(second), str(text)) for second, text in said], int(start), bool(done)
    except (OSError, ValueError, TypeError):
        return [], 0, False


def spoken_passages(said: lecture.Said) -> list[Passage]:
    """Joins the sentences in passages. The place of each one is the moment in which it starts."""
    found: list[Passage] = []
    start, texts, size = 0, [], 0
    for second, text in said:
        if texts and size + len(text) >= PASSAGE:
            found.append(Passage(" ".join(texts), moment_text(start)))
            texts, size = [], 0
        if not texts:
            start = second
        texts.append(text)
        size += len(text) + 1
    if texts:
        found.append(Passage(" ".join(texts), moment_text(start)))
    return found


def moment_text(seconds: int) -> str:
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}:{rest // 60:02}:{rest % 60:02}" if hours else f"{rest // 60}:{rest % 60:02}"


def moment_of(place: str) -> int | None:
    """The second told by a place such as 1:02:03, or None when it is a page."""
    if not re.fullmatch(r"(\d+:)?\d{1,2}:\d\d", place):
        return None
    total = 0
    for part in place.split(":"):
        total = total * 60 + int(part)
    return total


def natural_order(name: str) -> list[tuple[int, int, str]]:
    return [(0, int(part), "") if part.isdigit() else (1, 0, part) for part in re.split(r"(\d+)", fold(name)) if part]
