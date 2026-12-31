"""Pages of comics in RAR (.cbr) and 7z (.cb7), read from the file where it is, one at a time and without a copy.

The one who opens them is the tar.exe that comes with Windows (libarchive). It hands the files over as a stream, and
nothing is written on the disk.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tarfile
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path, PurePosixPath

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import COMIC_PAGE_EXTENSIONS

RAR, SEVEN_ZIP = b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c"
INFO = "comicinfo.xml"
PICTURES = (b"\xff\xd8", b"\x89PNG", b"GIF8", b"RIFF", b"BM")
LOCKED = "Este quadrinho tem senha. Tire a senha dele antes de importar."
DAMAGED = "Este quadrinho está danificado, incompleto ou com senha. Baixe o arquivo de novo ou tire a senha dele."
ALPHABET = "As páginas deste quadrinho têm nomes em outro alfabeto, que o Windows não lê. Converta ele para CBZ antes."
MAX_PAGE_BYTES = 60 * 1024 * 1024
MAX_INFO_BYTES = 1024 * 1024
MAX_FILES = 10_000
MAX_LIST_BYTES = 8 * 1024 * 1024
MAX_SECONDS = 2 * 60


def is_packed(path: Path) -> bool:
    """RAR or 7z, by the content: many a .cbr is a ZIP with another name, and the other way round."""
    with path.open("rb") as file:
        return file.read(8).startswith((RAR, SEVEN_ZIP))


def is_page(name: str) -> bool:
    return PurePosixPath(name).suffix.lower() in COMIC_PAGE_EXTENSIONS and not name.startswith("__MACOSX/")


def names(path: Path) -> tuple[str, ...]:
    """The names of the files inside, in the order of the archive."""
    stat = path.stat()
    return _names(path, stat.st_size, stat.st_mtime_ns)


def check(path: Path, pages: list[str]) -> None:
    """Open the first and the last page. A locked file may be handed over scrambled, without a warning."""
    for name in dict.fromkeys((pages[0], pages[-1])):
        if not read(path, name).startswith(PICTURES):
            raise ValidationError(LOCKED)


def read(path: Path, name: str, limit: int = MAX_PAGE_BYTES) -> bytes:
    # With the name, the others are skipped, which takes a tenth of a second. tar reads the name as a pattern.
    pattern = "".join(char if char.isascii() and char not in "*?[]\\" else "?" for char in name)
    with _open(path, "--include", pattern) as files:
        for member in files:
            if member.name == name and member.isfile():
                if member.size > limit:
                    raise ValidationError("Esta página é grande demais.")
                content = files.extractfile(member).read()
                if len(content) == member.size:
                    return content
    raise ValidationError(DAMAGED)


@lru_cache(maxsize=4)  # The pages of the comic that is open. The size and the date tell when the file changed.
def _names(path: Path, _size: int, _modified: int) -> tuple[str, ...]:
    with _run(path, "-tf", "-") as (process, said):
        listed = process.stdout.read(MAX_LIST_BYTES)
        whole = not process.stdout.read(1) and process.wait(MAX_SECONDS) == 0
        told = said()
    if "unreadable filename" in told:
        raise ValidationError(ALPHABET)
    if not whole:
        raise ValidationError(LOCKED if "encrypt" in told or "passphrase" in told else DAMAGED)
    # tar writes in the alphabet of this Windows.
    found = listed.decode("mbcs" if os.name == "nt" else "utf-8", "replace").splitlines()
    if len(found) > MAX_FILES:
        raise ValidationError("Este quadrinho tem arquivos demais.")
    return tuple(name for name in found if not name.endswith("/"))


@contextmanager
def _open(path: Path, *asked: str) -> Iterator[tarfile.TarFile]:
    with _run(path, "-cf", "-", "--format=pax", *asked, "@-") as (process, said):
        try:
            with tarfile.open(fileobj=process.stdout, mode="r|") as files:
                yield files
        except (tarfile.TarError, OSError, EOFError) as exc:
            told = said()
            raise ValidationError(LOCKED if "encrypt" in told or "passphrase" in told else DAMAGED) from exc


@contextmanager
def _run(path: Path, *arguments: str):
    """The program at work, and a function with what it complained about."""
    with path.open("rb") as source, tempfile.TemporaryFile() as errors:
        # It gets the file already open: it cannot open a path with letters of another alphabet.
        process = subprocess.Popen(
            [_program(), *arguments], stdin=source, stdout=subprocess.PIPE, stderr=errors,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
        limit = threading.Timer(MAX_SECONDS, process.kill)
        limit.daemon = True
        limit.start()

        def said() -> str:
            errors.seek(0)
            return errors.read(4000).decode("utf-8", "replace").lower()

        try:
            yield process, said
        finally:
            limit.cancel()
            process.kill()
            process.wait()
            process.stdout.close()


def _program() -> str:
    # By its whole path, so that no other tar of the PATH is run.
    own = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "tar.exe"
    program = str(own) if own.is_file() else shutil.which("bsdtar")
    if not program:
        raise ValidationError("Este Windows não tem o programa que abre CBR. Ele vem com o Windows 10 e o 11 atualizados.")
    return program
