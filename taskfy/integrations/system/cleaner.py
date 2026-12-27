"""Finds what programs left behind, and removes only what the person chose.

Looking never changes anything. Removing checks everything again: the place, the shortcuts, whether a program is using it
and whether it changed since the person saw it.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import stat
import sys
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from secrets import token_hex
from threading import Event

from taskfy.core.errors import ValidationError
from taskfy.integrations.system.places import Places, is_link

logger = logging.getLogger(__name__)
WINDOWS = sys.platform == "win32"
SAFE, LOOK, BUSY = "safe", "look", "busy"
GROUPS = {
    "leftovers": "Restos de programas que já fecharam",
    "temporary": "Arquivos temporários",
    "browsers": "Cache dos navegadores",
    "developer": "Cache de ferramentas de programação",
    "reports": "Relatórios de erro e cache de vídeo",
    "bin": "Lixeira do Windows",
}
HOUR = 3600
RECENT = 24 * HOUR
SMALL = 1024**2
READERS = 6
REMOVING = "taskfy-apagando-"
# What a person makes. In a temporary folder it may be the only copy, so it is shown with a warning.
PERSONAL = frozenset(
    [".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css", ".java", ".kt", ".cs", ".cpp", ".c", ".h", ".go", ".rs", ".php", ".rb", ".lua", ".sql", ".ipynb", ".psd", ".ai", ".fig", ".blend", ".kra", ".xcf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".odt", ".ods", ".pdf", ".md", ".txt", ".csv", ".jpg", ".jpeg", ".png", ".heic", ".raw", ".mp4", ".mov", ".mkv", ".mp3", ".wav", ".flac", ".sqlite", ".sqlite3", ".db", ".kdbx", ".epub", ".zip", ".7z", ".rar"]
)
LOADED = frozenset((".exe", ".dll", ".pyd", ".ocx", ".node", ".sys", ".drv"))
CODE_FOLDERS = frozenset((".git", ".hg", ".svn"))
# PyInstaller unpacks each program into one of these and deletes it on the way out, unless the program was ended.
UNPACKED = re.compile(r"_MEI[0-9A-Fa-f]+$")
CHROMIUM = {
    "Google Chrome": "Google/Chrome/User Data",
    "Microsoft Edge": "Microsoft/Edge/User Data",
    "Brave": "BraveSoftware/Brave-Browser/User Data",
    "Vivaldi": "Vivaldi/User Data",
}
# Only copies of pages. Passwords, cookies, history and favourites are in other folders.
BROWSER_CACHES = ("Cache", "Code Cache", "GPUCache")
AGAIN = "É baixado de novo quando precisar."
DEVELOPER = (
    ("pip (Python)", "local", "pip/cache", SAFE, AGAIN),
    ("npm (Node)", "local", "npm-cache/_cacache", SAFE, AGAIN),
    ("npx (Node)", "local", "npm-cache/_npx", LOOK, "Ferramentas abertas com npx. " + AGAIN),
    ("uv (Python)", "local", "uv/cache", SAFE, AGAIN),
    ("Yarn", "local", "Yarn/Cache", SAFE, AGAIN),
    ("NuGet", "local", "NuGet/v3-cache", SAFE, AGAIN),
    ("Gradle (Android)", "home", ".gradle/caches", LOOK, "A próxima montagem do app Android demora mais e usa internet."),
    ("Navegadores do Playwright", "local", "ms-playwright", LOOK, "Usados em testes de sites. Precisam ser instalados de novo."),
)
REPORTS = (
    ("Relatórios de programas que travaram", "CrashDumps", "Só servem para investigar uma falha."),
    ("Cache de vídeo do DirectX", "D3DSCache", "Os jogos refazem ao abrir."),
    ("Cache de vídeo da AMD", "AMD/DxCache", "Os jogos refazem ao abrir."),
    ("Cache de vídeo da NVIDIA", "NVIDIA/DXCache", "Os jogos refazem ao abrir."),
    ("Internet antiga do Windows", "Microsoft/Windows/INetCache", "Cópias de páginas usadas por programas."),
)


@dataclass(frozen=True)
class Junk:
    """One line the person can mark. No path means the recycle bin."""

    group: str
    title: str
    paths: tuple[Path, ...]
    size: int
    files: int
    newest: float
    state: str
    why: str


@dataclass
class Measure:
    size: int = 0
    files: int = 0
    newest: float = 0.0
    personal: str = ""


def walk(
    path: Path, stop: Event | None = None, enter: Callable[[Path], bool] = lambda _folder: True
) -> Iterator[tuple[os.DirEntry, os.stat_result]]:
    """Every file under a folder, without leaving it through a shortcut. What Windows refuses is skipped."""
    folders = [path]
    while folders:
        if stop and stop.is_set():
            raise ValidationError("Você parou antes do fim.")
        try:
            with os.scandir(folders.pop()) as entries:
                for entry in entries:
                    with suppress(OSError):
                        details = entry.stat(follow_symlinks=False)
                        if is_link(details):
                            continue
                        if entry.is_dir(follow_symlinks=False) and enter(folder := Path(entry.path)):
                            folders.append(folder)
                        yield entry, details
        except OSError:
            continue


def measure(path: Path, stop: Event | None = None) -> Measure:
    found = Measure()
    try:
        details = path.lstat()
    except OSError:
        return found
    if is_link(details):
        return found
    if not stat.S_ISDIR(details.st_mode):
        return Measure(details.st_size, 1, details.st_mtime, path.name if path.suffix.lower() in PERSONAL else "")
    found.newest = details.st_mtime
    for entry, one in walk(path, stop):
        folder = stat.S_ISDIR(one.st_mode)
        found.newest = max(found.newest, one.st_mtime)
        if not folder:
            found.size += one.st_size
            found.files += 1
        name = entry.name.lower()
        if not found.personal and (name in CODE_FOLDERS if folder else os.path.splitext(name)[1] in PERSONAL):
            found.personal = entry.name
    return found


def in_use(path: Path) -> bool:
    """Whether a program is running from here. Windows refuses to open for writing what is loaded.

    Only programs and libraries are asked, because the antivirus makes each question slow. A document that is open is
    noticed when the folder changes its name, which Windows refuses.
    """

    def held(file: str, details: os.stat_result) -> bool:
        if getattr(details, "st_file_attributes", 0) & 1:  # Read-only, which would also be refused.
            return False
        try:
            with open(file, "r+b"):
                return False
        except FileNotFoundError:
            return False
        except OSError:
            return True

    if not path.is_dir():
        return path.exists() and held(str(path), path.lstat())
    # A program of PyInstaller has the library of Python loaded from the start to the end.
    if UNPACKED.match(path.name) and (heart := list(path.glob("python3?*.dll"))):
        return any(held(str(one), one.lstat()) for one in heart)
    return any(
        held(entry.path, details)
        for entry, details in walk(path)
        if not stat.S_ISDIR(details.st_mode) and os.path.splitext(entry.name)[1].lower() in LOADED
    )


class Cleaner:
    def __init__(self, places: Places):
        self.places = places

    # Looking

    def scan(self, stop: Event | None = None, tell: Callable[[str], object] = lambda _text: None) -> list[Junk]:
        found: list[Junk] = []
        for group, look in (
            ("leftovers", self._temporary),
            ("browsers", self._browsers),
            ("developer", self._developer),
            ("reports", self._reports),
            ("bin", self._bin),
        ):
            tell(GROUPS[group])
            try:
                for junk in look(stop, tell):
                    found.append(junk)
            except ValidationError:  # The person stopped. What was already seen is still true.
                break
        order = list(GROUPS)
        return sorted((item for item in found if item.size), key=lambda item: (order.index(item.group), -item.size))

    def _children(self, folder: Path) -> list[Path]:
        try:
            with os.scandir(folder) as entries:
                return [Path(entry.path) for entry in entries if not is_link(entry)]
        except OSError:
            return []

    def _temporary(self, stop: Event | None, tell: Callable[[str], object]) -> Iterator[Junk]:
        loose: list[tuple[Path, Measure]] = []
        now = time.time()
        paths = [
            path
            for folder in (self.places.temp, self.places.windows / "Temp")
            for path in self._children(folder)
            if not self.places.protected(path)
        ]
        # Most of the time is waiting for the disk, so several folders are read at once.
        with ThreadPoolExecutor(READERS) as readers:
            for path, size in zip(paths, readers.map(lambda path: measure(path, stop), paths), strict=True):
                tell(path.name)
                if path.is_file() and size.size < SMALL and not size.personal and now - size.newest > RECENT:
                    loose.append((path, size))
                else:
                    yield self._temporary_junk(path, size, now)
        if loose:
            total = Measure(sum(one.size for _path, one in loose), len(loose), max(one.newest for _path, one in loose))
            title = f"{len(loose)} arquivos pequenos soltos" if len(loose) > 1 else loose[0][0].name
            chosen = tuple(path for path, _one in loose)
            yield self._junk("temporary", title, chosen, total, SAFE, "Parados há mais de um dia.")

    def _temporary_junk(self, path: Path, size: Measure, now: float) -> Junk:
        unpacked = path.is_dir() and UNPACKED.match(path.name)
        if now - size.newest < HOUR:
            state, why = BUSY, "Mexido há menos de uma hora. Pode estar em uso."
        elif unpacked and in_use(path):
            state, why = BUSY, "O programa está aberto."
        elif unpacked:
            state, why = SAFE, "Cópia que um programa abre para funcionar e deixou para trás ao ser encerrado."
        elif size.personal:
            state, why = LOOK, f"Tem arquivos que podem ser seus ou de um projeto, como {size.personal}. Olhe antes."
        elif now - size.newest < RECENT:
            state, why = LOOK, "Mexido nas últimas 24 horas."
        else:
            state, why = SAFE, "Parado há mais de um dia, sem documentos nem código dentro."
        return self._junk("leftovers" if unpacked else "temporary", path.name, (path,), size, state, why)

    def _junk(self, group: str, title: str, paths: tuple[Path, ...], size: Measure, state: str, why: str) -> Junk:
        return Junk(group, title, paths, size.size, size.files, size.newest, state, why)

    def _cache(self, group: str, title: str, path: Path, state: str, why: str, stop: Event | None) -> Iterator[Junk]:
        if self.places.protected(path) or not path.is_dir() or is_link(path.lstat()):
            return
        yield self._junk(group, title, (path,), measure(path, stop), state, why)

    def _browsers(self, stop: Event | None, _tell: Callable[[str], object]) -> Iterator[Junk]:
        why = "Cópias de páginas. Senhas, favoritos e sites conectados ficam. Feche o navegador antes."
        for name, place in CHROMIUM.items():
            for profile in self._children(self.places.local / place):
                for cache in BROWSER_CACHES:
                    yield from self._cache("browsers", f"{name}, {profile.name}: {cache}", profile / cache, SAFE, why, stop)
        for profile in self._children(self.places.local / "Mozilla/Firefox/Profiles"):
            yield from self._cache("browsers", f"Firefox, {profile.name}", profile / "cache2", SAFE, why, stop)

    def _developer(self, stop: Event | None, _tell: Callable[[str], object]) -> Iterator[Junk]:
        for title, base, place, state, why in DEVELOPER:
            yield from self._cache("developer", title, getattr(self.places, base) / place, state, why, stop)
        for path in self._children(self.places.home / ".cache"):
            yield from self._cache(
                "developer", f"Cache de {path.name}", path, LOOK, "Pode ser um modelo ou programa grande, que seria baixado de novo.", stop
            )

    def _reports(self, stop: Event | None, _tell: Callable[[str], object]) -> Iterator[Junk]:
        for title, place, why in REPORTS:
            yield from self._cache("reports", title, self.places.local / place, SAFE, why, stop)

    def _bin(self, _stop: Event | None, _tell: Callable[[str], object]) -> Iterator[Junk]:
        size, files = bin_size()
        yield Junk("bin", "Tudo o que está na Lixeira", (), size, files, 0, LOOK, "Olhe a Lixeira antes: depois não há volta.")

    # Removing

    def remove(self, junk: Junk) -> int:
        """Delete one line for good and answer how much room it gave back."""
        if junk.state == BUSY:
            raise ValidationError(f"{junk.title}: está em uso.")
        if not junk.paths:
            empty_bin()
            return junk.size
        freed, problem = 0, ""
        for path in junk.paths:
            try:
                freed += self._remove(path, junk)
            except ValidationError as exc:
                problem = problem or str(exc)
        if problem and not freed:
            raise ValidationError(problem)
        return freed

    def _allowed(self, path: Path, group: str) -> bool:
        """The list came from `scan`, but nothing outside of these folders goes, whatever the list says."""
        places = self.places
        if group in ("leftovers", "temporary"):
            return path.parent in (places.temp, places.windows / "Temp")
        roots = [places.local, places.home / ".cache", places.home / ".gradle"]
        return ".." not in path.parts and any(path.is_relative_to(root) and path != root for root in roots)

    def _remove(self, path: Path, junk: Junk) -> int:
        if not self._allowed(path, junk.group) or self.places.protected(path):
            raise ValidationError(f"{path.name}: este lugar não pode ser limpo.")
        try:
            if is_link(path.lstat()):
                raise ValidationError(f"{path.name}: é um atalho para outro lugar.")
        except FileNotFoundError:
            return 0
        now = measure(path)
        if now.newest > junk.newest or now.size > junk.size:
            raise ValidationError(f"{junk.title}: mudou depois da análise. Analise de novo.")
        if in_use(path):
            raise ValidationError(f"{junk.title}: está em uso. Feche o programa e tente de novo.")
        # Changing the name is all or nothing, so a folder in use is never left half deleted. What fails after this
        # shows up again as a temporary file.
        temp = self.places.temp
        same_disk = temp.is_dir() and temp.stat().st_dev == path.stat().st_dev
        aside = (temp if same_disk else path.parent) / f"{REMOVING}{token_hex(6)}"
        try:
            path.rename(aside)
        except OSError as exc:
            raise ValidationError(f"{junk.title}: está em uso ou o Windows não deixou apagar.") from exc
        _delete(aside)
        left = measure(aside).size
        if left:
            logger.warning("Sobrou parte de %s", junk.title)
        return now.size - left


def _delete(path: Path) -> None:
    """Delete a file, or a folder from the inside out. A shortcut goes, and what it points to stays."""
    try:
        details = path.lstat()
    except OSError:
        return
    link = is_link(details)
    if stat.S_ISDIR(details.st_mode) and not link:
        with suppress(OSError):
            for name in os.listdir(path):
                _delete(path / name)
    folder = stat.S_ISDIR(details.st_mode) or (link and path.is_dir() and WINDOWS)
    if not link:
        with suppress(OSError):
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD | (stat.S_IEXEC if folder else 0))
    with suppress(OSError):
        path.rmdir() if folder else path.unlink()


class _BinInfo(ctypes.Structure):
    _fields_ = [("length", ctypes.c_ulong), ("size", ctypes.c_longlong), ("files", ctypes.c_longlong)]


def bin_size() -> tuple[int, int]:
    if not WINDOWS:
        return 0, 0
    info = _BinInfo(ctypes.sizeof(_BinInfo))
    failed = ctypes.WinDLL("shell32").SHQueryRecycleBinW(None, ctypes.byref(info))
    return (0, 0) if failed else (info.size, info.files)


def empty_bin() -> None:
    # Without asking again, without a window and without a sound: the person already said yes in Taskfy.
    if WINDOWS and ctypes.WinDLL("shell32").SHEmptyRecycleBinW(None, None, 0b111) & 0xFFFFFFFF not in (0, 0x8000FFFF):
        raise ValidationError("O Windows não deixou esvaziar a Lixeira.")
