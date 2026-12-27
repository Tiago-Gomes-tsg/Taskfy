from __future__ import annotations

import logging
import posixpath
import re
import shutil
import time
import zipfile
import zlib
from collections.abc import Iterable, Iterator
from contextlib import suppress
from html.parser import HTMLParser
from pathlib import Path, PurePosixPath
from uuid import uuid4
from xml.etree import ElementTree

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.file_validation import (
    ALLOWED_BOOK_EXTENSIONS,
    COMIC_PAGE_EXTENSIONS,
    validate_existing_file,
)
from taskfy.core.models.entities import Book
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.book_repository import BookRepository

# Kinds read as page images. "online" has no file: its path is the address of the pages.
logger = logging.getLogger(__name__)
PAGE_KINDS = ("cbz", "online")
MAX_PAGE_BYTES = 60 * 1024 * 1024
MAX_PART_BYTES = 50 * 1024 * 1024
MAX_BOOK_BYTES = 400 * 1024 * 1024
MAX_PDF_PAGES = 5000
MAX_PDF_SECONDS = 60
# Everything that a broken or malicious file makes the readers of the library raise.
BROKEN = (
    OSError, zipfile.BadZipFile, zlib.error, ElementTree.ParseError, RuntimeError, NotImplementedError, EOFError, KeyError,
    ValueError, LookupError, TypeError,
)  # fmt: skip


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
        for path in (self.books_dir, self.epub_dir, self.pdf_dir, self.comics_dir, self.extracted_dir):
            path.mkdir(parents=True, exist_ok=True)
        self.sync_library()

    def import_book(self, source: Path, *, copy_file: bool = True) -> Book:
        source = validate_existing_file(source, ALLOWED_BOOK_EXTENSIONS, "Livro")
        kind = self._kind(source)
        if kind == "cbz":
            self.comic_pages(source)
        target = self._copy_book(source, kind) if copy_file else source
        existing = self.books.get_by_file_path(str(target))
        if existing:
            return existing
        try:
            metadata = self._metadata(target, kind)
        except Exception:
            if copy_file and target != source:
                target.unlink(missing_ok=True)
            raise
        book = self.books.create(
            {
                "title": metadata.get("title") or source.stem,
                "author": metadata.get("author") or "",
                "kind": kind,
                "file_path": str(target),
                "internal_copy": copy_file,
            }
        )
        self.activity.record("book_imported", "book", book.id, book.title)
        return book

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
        """Names of the page images inside a CBZ, in reading order."""
        try:
            with zipfile.ZipFile(path) as archive:
                names = [
                    name
                    for name in archive.namelist()
                    if PurePosixPath(name).suffix.lower() in COMIC_PAGE_EXTENSIONS
                    and not name.startswith("__MACOSX/")
                ]
        except (OSError, zipfile.BadZipFile) as exc:
            raise ValidationError("Não foi possível ler este arquivo de quadrinhos.") from exc
        if not names:
            raise ValidationError("Este arquivo não tem páginas de imagem.")
        return sorted(names, key=_natural_order)

    def comic_page(self, path: Path, index: int) -> bytes:
        name = self.comic_pages(path)[index]
        try:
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

    def titles_by_path(self) -> dict[str, str]:
        return {book.file_path: book.title for book in self.books.list_books()}

    def sync_library(self) -> int:
        created = 0
        known = self.books.known_paths()
        for path in self._library_files():
            if str(path) in known:
                continue
            kind = path.suffix.lower().removeprefix(".")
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
        path = Path(book.file_path)
        if not path.exists():
            raise ValidationError("Arquivo do livro não encontrado.")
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

    def _copy_book(self, source: Path, kind: str) -> Path:
        folder = self._folder(kind)
        if self._is_relative_to(source.resolve(), folder.resolve()):
            return source.resolve()
        target = folder / f"{source.stem}-{uuid4().hex}.{kind}"
        with source.open("rb") as source_file, target.open("xb") as target_file:
            shutil.copyfileobj(source_file, target_file)
        return target

    def _folder(self, kind: str) -> Path:
        return {"epub": self.epub_dir, "pdf": self.pdf_dir, "cbz": self.comics_dir}[kind]

    def _kind(self, path: Path) -> str:
        kind = path.suffix.lower().removeprefix(".")
        return "cbz" if kind == "zip" else kind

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
        for folder, extension in (
            (self.epub_dir, ".epub"),
            (self.pdf_dir, ".pdf"),
            (self.comics_dir, ".cbz"),
        ):
            yield from sorted(path.resolve() for path in folder.glob(f"*{extension}") if path.is_file())

    def _metadata(self, path: Path, kind: str) -> dict[str, str]:
        if kind == "epub":
            return self._epub_metadata(path)
        if kind == "pdf":
            return self._pdf_metadata(path)
        return {}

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
