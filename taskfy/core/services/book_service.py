from __future__ import annotations

import logging
import os
import posixpath
import re
import shutil
import time
import zipfile
import zlib
from collections.abc import Callable, Iterable, Iterator
from contextlib import suppress
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.file_validation import (
    ALLOWED_BOOK_EXTENSIONS,
    COMIC_ARCHIVES,
    is_far,
    validate_existing_file,
)
from taskfy.core.models.entities import Book
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.book_repository import BookRepository
from taskfy.core.services import comic_archive
from taskfy.core.shelf import CATEGORIES, MANGA, MAX_COLLECTION_LENGTH, category_of
from taskfy.core.text import fold

# Kinds read as page images. "online" has no file: its path is the address of the pages.
logger = logging.getLogger(__name__)
PAGE_KINDS = ("cbz", "online")
MAX_PAGE_BYTES = comic_archive.MAX_PAGE_BYTES
MAX_PART_BYTES = 50 * 1024 * 1024
MAX_BOOK_BYTES = 400 * 1024 * 1024
MAX_PDF_PAGES = 5000
MAX_PDF_SECONDS = 60
COPY_MARK = re.compile(r"-[0-9a-f]{32}$")
# Everything that a broken or malicious file makes the readers of the library raise.
BROKEN = (
    OSError, zipfile.BadZipFile, zlib.error, ElementTree.ParseError, RuntimeError, NotImplementedError, EOFError, KeyError,
    ValueError, LookupError, TypeError,
)  # fmt: skip


@dataclass
class Imported:
    """What became of the files of an import."""

    added: list[Book] = field(default_factory=list)
    already: int = 0
    failed: list[tuple[str, str]] = field(default_factory=list)  # The name of the file, and why.
    stopped: bool = False


def _read_part(archive: zipfile.ZipFile, name: str) -> bytes:
    if archive.getinfo(name).file_size > MAX_PART_BYTES:
        raise ValidationError("Este livro tem uma parte grande demais.")
    return archive.read(name)


class _TextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if text:
            self.parts.append(text)


class BookService:
    def __init__(self, books: BookRepository, activity: ActivityRepository, books_dir: Path):
        self.books = books
        self.activity = activity
        self.books_dir = books_dir
        self.epub_dir = books_dir / "epubs"
        self.pdf_dir = books_dir / "pdfs"
        self.comics_dir = books_dir / "comics"
        self.extracted_dir = books_dir / "extracted"
        self.arriving_dir = books_dir / "arriving"
        for path in (self.books_dir, self.epub_dir, self.pdf_dir, self.comics_dir, self.extracted_dir, self.arriving_dir):
            path.mkdir(parents=True, exist_ok=True)
        for path in self.arriving_dir.iterdir():  # Taskfy was closed in the middle of an import.
            with suppress(OSError):
                path.unlink()
        self.sync_library()

    def import_book(self, source: Path, *, copy_file: bool = False, collection: str = "") -> Book:
        """Put a file on the shelf. It is read from where it is, unless a copy is asked for."""
        # A stored path to another computer is never followed (see is_far), so what comes from one is copied.
        source = validate_existing_file(source, ALLOWED_BOOK_EXTENSIONS, "Livro")
        kind = self._kind(source)
        if kind == "cbz":
            pages = self.comic_pages(source)
            if comic_archive.is_packed(source):
                comic_archive.check(source, pages)
        inside = self._is_relative_to(source, self._folder(kind).resolve())
        copied = (copy_file or is_far(source)) and not inside
        if not copied and (existing := self.books.get_by_file_path(str(source))):
            return existing
        if not copied and (moved := self._moved(source, self._collection(collection))):
            return moved
        name = self._plain_name(source)
        target = (self._folder(kind) / f"{name}-{uuid4().hex}{source.suffix.lower()}").resolve() if copied else source
        # It is made apart: a scan of the library must not find a file that is still arriving.
        arriving = self.arriving_dir / f"{uuid4().hex}.{kind}"
        try:
            if copied:
                with source.open("rb") as source_file, arriving.open("xb") as target_file:
                    shutil.copyfileobj(source_file, target_file, 1 << 20)
            metadata = self._metadata(source, kind)
            book = self.books.create(
                {
                    "title": metadata.get("title") or name,
                    "author": metadata.get("author") or "",
                    "kind": kind,
                    "file_path": str(target),
                    "internal_copy": copied or inside,
                    "category": metadata.get("category", ""),
                    "collection": self._collection(collection),
                }
            )
            if copied:
                try:
                    arriving.replace(target)
                except OSError:
                    self.books.delete(book.id)
                    raise
        finally:
            arriving.unlink(missing_ok=True)
        self.activity.record("book_imported", "book", book.id, book.title)
        return book

    def _moved(self, source: Path, collection: str) -> Book | None:
        """The book whose file went from its place to this one. It goes on with its page and its folder."""
        for book in self.books.list_books():
            same = fold(Path(book.file_path).name) == fold(source.name) and fold(book.collection) == fold(collection)
            if same and self.is_missing(book):
                return self.books.move(book.id, str(source))
        return None

    @staticmethod
    def is_missing(book: Book) -> bool:
        """Whether the file is not where it was: erased, moved, or in a disk that is off."""
        if book.kind == "online":
            return False
        path = Path(book.file_path)  # Only a name when it came in a backup of another computer.
        return is_far(path) or not path.is_absolute() or not path.is_file()

    def file_of(self, book: Book) -> Path:
        """The file to read. Everything that opens a book asks for it here."""
        if self.is_missing(book):
            path = Path(book.file_path)
            raise ValidationError(
                f"Não encontrei {path.name}{f' no disco {path.drive}' if re.fullmatch('[A-Za-z]:', path.drive) else ''}. Se ele fica em outro disco, ligue o disco e abra de novo. "
                "Se ele mudou de lugar, importe de novo, e a leitura continua de onde parou."
            )
        return Path(book.file_path)

    def importable(self, folder: Path) -> list[tuple[Path, str]]:
        """The books inside a folder, each with the name of the folder where it is."""
        found = []
        for place, folders, names in os.walk(folder):  # It does not follow links.
            folders[:] = sorted((name for name in folders if not name.startswith(".")), key=_natural_order)
            for name in sorted(names, key=_natural_order):
                if Path(name).suffix.lower() in ALLOWED_BOOK_EXTENSIONS and not name.startswith((".", "~$")):
                    found.append((Path(place, name), Path(place).name))
        return found

    def import_many(
        self,
        files: list[tuple[Path, str]],
        tell: Callable[[int, int], object] = lambda _done, _all: None,
        stopped: Callable[[], bool] = lambda: False,
    ) -> Imported:
        """Import files with the collection of each. One that fails does not stop the others, and none comes twice."""
        here = {
            (fold(COPY_MARK.sub("", Path(book.file_path).stem)), fold(book.collection))
            for book in self.books.list_books() if book.kind != "online" and not self.is_missing(book)
        }  # fmt: skip
        result, waiting = Imported(), []
        for path, collection in files:
            key = (fold(self._plain_name(path)), fold(self._collection(collection)))
            if key in here:
                result.already += 1
            else:
                here.add(key)
                waiting.append((path, collection))
        for number, (path, collection) in enumerate(waiting):
            tell(number, len(waiting))
            try:
                if stopped():
                    result.stopped = True
                    break
                result.added.append(self.import_book(path, collection=collection))
            except (*BROKEN, ValidationError) as exc:
                logger.warning("O arquivo %s não entrou na Estante.", path.name, exc_info=True)
                result.failed.append((path.name, str(exc) if isinstance(exc, ValidationError) else "não foi possível ler"))
        return result

    def add_file(self, temporary: Path, kind: str, title: str, author: str) -> Book:
        """Move a downloaded file into the library. The file must already be complete."""
        self._check_content(temporary, kind)
        metadata = self._metadata(temporary, kind)
        target = (self._folder(kind) / f"{uuid4().hex}.{kind}").resolve()
        # The row comes first, so that a library scan never indexes the same file twice.
        book = self.books.create(
            {
                "title": (title or metadata.get("title") or "Sem título")[:200],
                "author": (author or metadata.get("author") or "")[:200],
                "kind": kind,
                "file_path": str(target),
                "internal_copy": True,
                "category": metadata.get("category", ""),
            }
        )
        try:
            shutil.move(temporary, target)
        except OSError:
            self.books.delete(book.id)
            raise
        self.activity.record("book_imported", "book", book.id, book.title)
        return book

    def add_online(self, title: str, author: str, page_address: str) -> Book:
        book = self.books.create(
            {
                "title": (title or "Sem título")[:200],
                "author": author[:200],
                "kind": "online",
                "file_path": page_address,
                "internal_copy": False,
            }
        )
        self.activity.record("book_imported", "book", book.id, book.title)
        return book

    def comic_pages(self, path: Path) -> list[str]:
        """Names of the page images inside a comic, in reading order."""
        try:
            if comic_archive.is_packed(path):
                names = comic_archive.names(path)
            else:
                with zipfile.ZipFile(path) as archive:
                    names = archive.namelist()
        except (OSError, zipfile.BadZipFile) as exc:
            raise ValidationError("Não foi possível ler este arquivo de quadrinhos.") from exc
        pages = [name for name in names if comic_archive.is_page(name)]
        if not pages:
            raise ValidationError("Este arquivo não tem páginas de imagem.")
        return sorted(pages, key=_natural_order)

    def comic_page(self, path: Path, index: int) -> bytes:
        name = self.comic_pages(path)[index]
        try:
            if comic_archive.is_packed(path):
                return comic_archive.read(path, name)
            with zipfile.ZipFile(path) as archive:
                if archive.getinfo(name).file_size > MAX_PAGE_BYTES:
                    raise ValidationError("Esta página é grande demais.")
                return archive.read(name)
        except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
            raise ValidationError("Não foi possível ler esta página.") from exc

    def list_books(self, *, search: str | None = None, kinds: tuple[str, ...] = ()) -> list[Book]:
        self.sync_library()
        return self.books.list_books(search=search, kinds=kinds)

    def last_read(self) -> Book | None:
        """The book left in the middle most recently."""
        reading = [book for book in self.books.list_books() if 0 < book.progress_percent < 100]
        return max(reading, key=lambda book: book.updated_at, default=None)

    def files_elsewhere(self) -> list[Path]:
        """The files of the shelf that are read from where the person keeps them."""
        paths = [Path(book.file_path) for book in self.books.list_books() if not book.internal_copy and book.kind != "online"]
        return [path for path in paths if path.is_absolute() and not is_far(path)]

    def titles_by_path(self) -> dict[str, str]:
        return {book.file_path: book.title for book in self.books.list_books()}

    def sync_library(self) -> int:
        created = 0
        known = self.books.known_paths()
        for path in self._library_files():
            if str(path) in known:
                continue
            kind = self._kind(path)
            try:
                metadata = self._metadata(path, kind)
            except Exception:  # One bad file must not keep Taskfy from opening.
                logger.warning("O livro %s não tem título legível.", path.name, exc_info=True)
                metadata = {}
            book = self.books.create(
                {
                    "title": metadata.get("title") or path.stem,
                    "author": metadata.get("author") or "",
                    "kind": kind,
                    "file_path": str(path),
                    "internal_copy": True,
                    "category": metadata.get("category", ""),
                }
            )
            self.activity.record("book_indexed", "book", book.id, book.title)
            created += 1
        return created

    def get(self, book_id: int) -> Book:
        book = self.books.get(book_id)
        if not book:
            raise NotFoundError("Livro não encontrado.")
        return book

    def update_progress(self, book_id: int, progress_percent: int) -> Book:
        book = self.books.update_progress(book_id, progress_percent)
        if not book:
            raise NotFoundError("Livro não encontrado.")
        return book

    def update_metadata(self, book_id: int, title: str, author: str = "") -> Book:
        title = title.strip()
        author = author.strip()
        if not title:
            raise ValidationError("Informe o título do livro.")
        book = self.books.update_metadata(book_id, title[:200], author[:200])
        if not book:
            raise NotFoundError("Livro não encontrado.")
        self.activity.record("book_updated", "book", book.id, book.title)
        return book

    def place(self, book_ids: list[int], *, category: str | None = None, collection: str | None = None) -> None:
        """Move books to a category, to a collection inside it, or both. An empty category goes back to the automatic one."""
        if category and category not in CATEGORIES:
            raise ValidationError(f"Categorias da Estante: {', '.join(CATEGORIES.values())}.")
        changes = {}
        if category is not None:
            changes["category"] = category
        if collection is not None:
            changes["collection"] = self._collection(collection)
        if changes:
            self.books.place([self.get(book_id).id for book_id in book_ids], changes)

    def folders(self) -> dict[str, list[Book]]:
        """Every book of the shelf by category. The categories without books come too."""
        found = {category: [] for category in CATEGORIES}
        for book in self.list_books():
            found[category_of(book)].append(book)
        return found

    @staticmethod
    def in_order(books: Iterable[Book]) -> list[Book]:
        """By name, with number 2 before number 10."""
        return sorted(books, key=lambda book: _natural_order(book.title))

    @staticmethod
    def collections(books: Iterable[Book]) -> dict[str, list[Book]]:
        """The books by collection, in order of name. Those without one stay under an empty name, in the end."""
        found: dict[str, list[Book]] = {}
        for book in books:
            found.setdefault(book.collection, []).append(book)
        return {name: found[name] for name in sorted(found, key=lambda name: (not name, _natural_order(name)))}

    def toggle_favorite(self, book_id: int) -> Book:
        book = self.books.toggle_favorite(book_id)
        if not book:
            raise NotFoundError("Livro não encontrado.")
        return book

    def archive(self, book_id: int) -> Book:
        book = self.books.archive(book_id)
        if not book:
            raise NotFoundError("Livro não encontrado.")
        return book

    def delete(self, book_id: int) -> None:
        book = self.get(book_id)
        self.books.delete(book_id)
        self._delete_cache(book.id)
        if book.internal_copy:
            self._delete_internal_file(Path(book.file_path))
        self.activity.record("book_deleted", "book", book.id, book.title)

    def extract_preview(self, book_id: int, limit: int = 12_000) -> str:
        return self.read_text(book_id, limit=limit)

    def read_text(self, book_id: int, limit: int | None = 250_000, *, force_refresh: bool = False) -> str:
        book = self.get(book_id)
        path = self.file_of(book)
        cache_path = self._cache_path(book_id, limit)
        cached = self._read_cache(cache_path, path, limit) if not force_refresh else ""
        if cached:
            return cached
        extract_limit = limit or 10_000_000
        if book.kind == "epub":
            text = self._extract_epub_text(path, extract_limit)
        elif book.kind == "pdf":
            text = self._extract_pdf_text(path, extract_limit)
        else:
            raise ValidationError("Formato de livro não suportado.")
        self._write_cache(cache_path, text)
        return text[:limit] if limit else text

    def _folder(self, kind: str) -> Path:
        return {"epub": self.epub_dir, "pdf": self.pdf_dir, "cbz": self.comics_dir}[kind]

    def _kind(self, path: Path) -> str:
        extension = path.suffix.lower()
        return "cbz" if extension in COMIC_ARCHIVES else extension.removeprefix(".")

    @staticmethod
    def _collection(name: str) -> str:
        return " ".join(name.split())[:MAX_COLLECTION_LENGTH]

    @staticmethod
    def _plain_name(path: Path) -> str:
        """The name of the file without its ending, which may be double, as in "Edição 1.cbr.zip"."""
        inner = Path(path.stem)
        return inner.stem if inner.suffix.lower() in COMIC_ARCHIVES and inner.stem else path.stem

    def _check_content(self, path: Path, kind: str) -> None:
        """A server may answer with a web page instead of the book, so look at the file itself."""
        if kind == "cbz":
            self.comic_pages(path)
            return
        with path.open("rb") as file:
            start = file.read(1024)
        if kind == "epub" and not zipfile.is_zipfile(path) or kind == "pdf" and b"%PDF" not in start:
            raise ValidationError(f"O repositório não entregou um {kind.upper()} válido.")

    def _library_files(self) -> Iterable[Path]:
        for folder, extensions in ((self.epub_dir, {".epub"}), (self.pdf_dir, {".pdf"}), (self.comics_dir, COMIC_ARCHIVES)):
            yield from sorted(path.resolve() for path in folder.iterdir() if path.suffix.lower() in extensions and path.is_file())

    def _metadata(self, path: Path, kind: str) -> dict[str, str]:
        if kind == "epub":
            return self._epub_metadata(path)
        if kind == "pdf":
            return self._pdf_metadata(path)
        return self._comic_metadata(path)

    def _comic_metadata(self, path: Path) -> dict[str, str]:
        """Only whether it is a manga, as the ComicInfo.xml of many comics says."""
        def told(names: Iterable[str]) -> str:
            return next((name for name in names if name.lower().endswith(comic_archive.INFO)), "")

        try:
            if comic_archive.is_packed(path):
                if not (name := told(comic_archive.names(path))):
                    return {}
                content = comic_archive.read(path, name, comic_archive.MAX_INFO_BYTES)
            else:
                with zipfile.ZipFile(path) as archive:
                    name = told(archive.namelist())
                    if not name or archive.getinfo(name).file_size > comic_archive.MAX_INFO_BYTES:
                        return {}
                    content = archive.read(name)
            root = ElementTree.fromstring(content)
        except (*BROKEN, ValidationError):
            return {}
        return {"category": MANGA} if (root.findtext("Manga") or "").strip().lower().startswith("yes") else {}

    def epub_parts(self, path: Path) -> list[str]:
        """The text of each file of the book, in reading order."""
        try:
            return list(self._read_epub(path))
        except BROKEN as exc:
            raise ValidationError("Não foi possível ler este EPUB.") from exc

    def _read_epub(self, path: Path) -> Iterator[str]:
        with zipfile.ZipFile(path) as archive:
            size = 0
            for name in self._epub_reading_order(archive):
                part = _read_part(archive, name)
                size += len(part)
                if size > MAX_BOOK_BYTES:
                    raise ValidationError("Este livro é grande demais.")
                parser = _TextExtractor()
                parser.feed(self._decode_text(part))
                yield "\n".join(parser.parts)

    def _extract_epub_text(self, path: Path, limit: int) -> str:
        try:
            parts: list[str] = []
            for part in self._read_epub(path):
                parts.append(part)
                if sum(len(part) for part in parts) >= limit:
                    break
        except BROKEN as exc:
            raise ValidationError("Não foi possível ler este EPUB.") from exc
        text = "\n\n".join(part for part in parts if part).strip()
        return text[:limit] or "EPUB importado, mas nenhum texto legivel foi extraido."

    def _extract_pdf_text(self, path: Path, limit: int) -> str:
        text = self._extract_pdf_with_pypdf(path, limit)
        if text:
            return text
        text = self._extract_pdf_with_pymupdf(path, limit)
        if text:
            return text
        text = self._extract_pdf_with_pdfplumber(path, limit)
        if text:
            return text
        return (
            "PDF importado, mas nenhum extrator de PDF está instalado ou nenhum texto pesquisável "
            "foi encontrado. Instale as dependencias do projeto novamente para habilitar pypdf."
        )

    def _extract_pdf_with_pypdf(self, path: Path, limit: int) -> str:
        try:
            from pypdf import PdfReader
        except ImportError:
            return ""
        try:
            reader = PdfReader(str(path))
            parts = []
            size = 0
            until = time.monotonic() + MAX_PDF_SECONDS
            for number, page in enumerate(reader.pages):
                if number >= MAX_PDF_PAGES or time.monotonic() > until:
                    break
                parts.append(page.extract_text() or "")
                size += len(parts[-1])
                if size >= limit:
                    break
        except Exception:
            return ""
        text = "\n\n".join(part for part in parts if part).strip()
        return text[:limit]

    def _extract_pdf_with_pymupdf(self, path: Path, limit: int) -> str:
        try:
            import fitz
        except ImportError:
            return ""
        try:
            with fitz.open(path) as document:
                parts = []
                for page in document[:30]:
                    parts.append(page.get_text("text") or "")
                    if sum(len(part) for part in parts) >= limit:
                        break
        except Exception:
            return ""
        return "\n\n".join(part for part in parts if part).strip()[:limit]

    def _extract_pdf_with_pdfplumber(self, path: Path, limit: int) -> str:
        try:
            import pdfplumber
        except ImportError:
            return ""
        try:
            with pdfplumber.open(path) as document:
                parts = []
                for page in document.pages[:30]:
                    parts.append(page.extract_text() or "")
                    if sum(len(part) for part in parts) >= limit:
                        break
        except Exception:
            return ""
        return "\n\n".join(part for part in parts if part).strip()[:limit]

    def _epub_metadata(self, path: Path) -> dict[str, str]:
        try:
            with zipfile.ZipFile(path) as archive:
                opf_name = self._epub_opf_name(archive)
                if not opf_name:
                    return {}
                root = ElementTree.fromstring(_read_part(archive, opf_name))
        except (*BROKEN, ValidationError):
            return {}
        metadata = {}
        for element in root.iter():
            tag = element.tag.rsplit("}", 1)[-1].lower()
            text = (element.text or "").strip()
            if tag == "title" and text and "title" not in metadata:
                metadata["title"] = text
            elif tag in {"creator", "author"} and text and "author" not in metadata:
                metadata["author"] = text
        return metadata

    def _pdf_metadata(self, path: Path) -> dict[str, str]:
        try:
            from pypdf import PdfReader
        except ImportError:
            return {}
        try:
            metadata = PdfReader(str(path)).metadata or {}
            return {
                "title": str(metadata.get("/Title") or "").strip()[:200],
                "author": str(metadata.get("/Author") or "").strip()[:200],
            }
        except Exception:
            return {}

    def _epub_reading_order(self, archive: zipfile.ZipFile) -> list[str]:
        opf_name = self._epub_opf_name(archive)
        if opf_name:
            ordered = self._epub_spine_items(archive, opf_name)
            if ordered:
                return ordered
        return [
            name
            for name in archive.namelist()
            if name.lower().endswith((".html", ".xhtml", ".htm"))
        ]

    def _epub_opf_name(self, archive: zipfile.ZipFile) -> str | None:
        try:
            root = ElementTree.fromstring(_read_part(archive, "META-INF/container.xml"))
        except (KeyError, ElementTree.ParseError):
            return None
        for element in root.iter():
            if element.tag.rsplit("}", 1)[-1] == "rootfile":
                path = element.attrib.get("full-path")
                if path:
                    return path
        return None

    def _epub_spine_items(self, archive: zipfile.ZipFile, opf_name: str) -> list[str]:
        try:
            root = ElementTree.fromstring(_read_part(archive, opf_name))
        except (KeyError, ElementTree.ParseError):
            return []
        manifest: dict[str, str] = {}
        spine: list[str] = []
        base = posixpath.dirname(opf_name)
        for element in root.iter():
            tag = element.tag.rsplit("}", 1)[-1]
            if tag == "item":
                item_id = element.attrib.get("id")
                href = element.attrib.get("href")
                if item_id and href:
                    manifest[item_id] = posixpath.normpath(posixpath.join(base, href))
            elif tag == "itemref":
                ref = element.attrib.get("idref")
                if ref:
                    spine.append(ref)
        names = [
            manifest[ref]
            for ref in spine
            if ref in manifest and manifest[ref].lower().endswith((".html", ".xhtml", ".htm"))
        ]
        available = set(archive.namelist())
        return [name for name in names if name in available]

    def _is_relative_to(self, path: Path, parent: Path) -> bool:
        try:
            path.relative_to(parent)
        except ValueError:
            return False
        return True

    def _cache_path(self, book_id: int, limit: int | None) -> Path:
        if limit is None or limit >= 100_000:
            return self.extracted_dir / f"book-{book_id}-reader.txt"
        return self.extracted_dir / f"book-{book_id}-preview-{limit}.txt"

    def _delete_cache(self, book_id: int) -> None:
        for path in self.extracted_dir.glob(f"book-{book_id}-*.txt"):
            with suppress(OSError):
                path.unlink()

    def _delete_internal_file(self, path: Path) -> None:
        with suppress(OSError):
            resolved = path.resolve()
            books_root = self.books_dir.resolve()
            if self._is_relative_to(resolved, books_root):
                resolved.unlink(missing_ok=True)

    def _read_cache(self, cache_path: Path, source_path: Path, limit: int | None) -> str:
        if not cache_path.exists():
            return ""
        if cache_path.stat().st_mtime < source_path.stat().st_mtime:
            return ""
        text = cache_path.read_text(encoding="utf-8", errors="ignore")
        return text[:limit] if limit else text

    def _write_cache(self, cache_path: Path, text: str) -> None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(text, encoding="utf-8")

    def _decode_text(self, data: bytes) -> str:
        for encoding in ("utf-8", "cp1252", "latin-1"):
            try:
                return data.decode(encoding)
            except UnicodeDecodeError:
                continue
        return data.decode("utf-8", errors="ignore")


def _natural_order(name: str) -> list[tuple[int, int, str]]:
    """Sort "2.jpg" before "10.jpg"."""
    parts = re.split(r"(\d+)", name.lower())
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in parts if part]
