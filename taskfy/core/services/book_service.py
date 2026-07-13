from __future__ import annotations

import posixpath
import shutil
import zipfile
from collections.abc import Iterable
from contextlib import suppress
from html.parser import HTMLParser
from pathlib import Path
from uuid import uuid4
from xml.etree import ElementTree

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.file_validation import ALLOWED_BOOK_EXTENSIONS, validate_existing_file
from taskfy.core.models.entities import Book
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.book_repository import BookRepository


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
        self.extracted_dir = books_dir / "extracted"
        for path in (self.books_dir, self.epub_dir, self.pdf_dir, self.extracted_dir):
            path.mkdir(parents=True, exist_ok=True)
        self.sync_library()

    def import_book(self, source: Path, *, copy_file: bool = True) -> Book:
        source = validate_existing_file(source, ALLOWED_BOOK_EXTENSIONS, "Livro")
        kind = source.suffix.lower().removeprefix(".")
        target = self._copy_book(source, kind) if copy_file else source
        existing = self.books.get_by_file_path(str(target))
        if existing:
            return existing
        metadata = self._metadata(target, kind)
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

    def list_books(self, *, search: str | None = None, kind: str | None = None) -> list[Book]:
        self.sync_library()
        return self.books.list_books(search=search, kind=kind)

    def sync_library(self) -> int:
        created = 0
        for path in self._library_files():
            if self.books.get_by_file_path(str(path)):
                continue
            kind = path.suffix.lower().removeprefix(".")
            metadata = self._metadata(path, kind)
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
            raise NotFoundError("Livro nao encontrado.")
        return book

    def update_progress(self, book_id: int, progress_percent: int) -> Book:
        book = self.books.update_progress(book_id, progress_percent)
        if not book:
            raise NotFoundError("Livro nao encontrado.")
        return book

    def update_metadata(self, book_id: int, title: str, author: str = "") -> Book:
        title = title.strip()
        author = author.strip()
        if not title:
            raise ValidationError("Informe o titulo do livro.")
        book = self.books.update_metadata(book_id, title[:200], author[:200])
        if not book:
            raise NotFoundError("Livro nao encontrado.")
        self.activity.record("book_updated", "book", book.id, book.title)
        return book

    def toggle_favorite(self, book_id: int) -> Book:
        book = self.books.toggle_favorite(book_id)
        if not book:
            raise NotFoundError("Livro nao encontrado.")
        return book

    def archive(self, book_id: int) -> Book:
        book = self.books.archive(book_id)
        if not book:
            raise NotFoundError("Livro nao encontrado.")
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
            raise ValidationError("Arquivo do livro nao encontrado.")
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
            raise ValidationError("Formato de livro nao suportado.")
        self._write_cache(cache_path, text)
        return text[:limit] if limit else text

    def _copy_book(self, source: Path, kind: str) -> Path:
        folder = self.epub_dir if kind == "epub" else self.pdf_dir
        if self._is_relative_to(source.resolve(), folder.resolve()):
            return source.resolve()
        target = folder / f"{source.stem}-{uuid4().hex}{source.suffix.lower()}"
        with source.open("rb") as source_file, target.open("xb") as target_file:
            shutil.copyfileobj(source_file, target_file)
        return target

    def _library_files(self) -> Iterable[Path]:
        for folder, extension in ((self.epub_dir, ".epub"), (self.pdf_dir, ".pdf")):
            yield from sorted(path.resolve() for path in folder.glob(f"*{extension}") if path.is_file())

    def _metadata(self, path: Path, kind: str) -> dict[str, str]:
        if kind == "epub":
            return self._epub_metadata(path)
        if kind == "pdf":
            return self._pdf_metadata(path)
        return {}

    def _extract_epub_text(self, path: Path, limit: int) -> str:
        try:
            with zipfile.ZipFile(path) as archive:
                html_names = self._epub_reading_order(archive)
                parts: list[str] = []
                for name in html_names:
                    parser = _TextExtractor()
                    parser.feed(self._decode_text(archive.read(name)))
                    parts.append("\n".join(parser.parts))
                    if sum(len(part) for part in parts) >= limit:
                        break
        except (OSError, zipfile.BadZipFile) as exc:
            raise ValidationError("Nao foi possivel ler este EPUB.") from exc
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
            "PDF importado, mas nenhum extrator de PDF esta instalado ou nenhum texto pesquisavel "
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
            for page in reader.pages[:30]:
                parts.append(page.extract_text() or "")
                if sum(len(part) for part in parts) >= limit:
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
                root = ElementTree.fromstring(archive.read(opf_name))
        except (OSError, zipfile.BadZipFile, ElementTree.ParseError):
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
        except Exception:
            return {}
        return {
            "title": str(metadata.get("/Title") or "").strip(),
            "author": str(metadata.get("/Author") or "").strip(),
        }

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
            root = ElementTree.fromstring(archive.read("META-INF/container.xml"))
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
            root = ElementTree.fromstring(archive.read(opf_name))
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
