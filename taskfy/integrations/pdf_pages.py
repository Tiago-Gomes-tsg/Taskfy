"""Pages of a PDF as images. Comics in PDF have no text to extract."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from taskfy.core.errors import ValidationError

PAGE_WIDTH = 1600
MAX_PAGE_HEIGHT = 12_000
SAMPLES = 12
MOST_PAGES = 20_000
MOST_TEXT = 30_000_000
# A page of a comic may still carry a number or a signature as text.
TEXT_PER_PAGE = 40


@contextmanager
def _document(path: Path) -> Iterator[QPdfDocument]:
    document = QPdfDocument()
    try:
        if document.load(str(path)) != QPdfDocument.Error.None_ or not document.pageCount():
            raise ValidationError("Não foi possível abrir as páginas deste PDF.")
        yield document
    finally:
        document.close()


def count(path: Path) -> int:
    with _document(path) as document:
        return document.pageCount()


def has_text(path: Path) -> bool:
    """Whether the PDF can be read as text, judging by some pages spread along the book."""
    with _document(path) as document:
        pages = range(0, document.pageCount(), max(1, document.pageCount() // SAMPLES))
        size = sum(len(document.getAllText(page).text().strip()) for page in pages)
        return size >= TEXT_PER_PAGE * len(pages)


def texts(path: Path) -> list[str]:
    found, size = [], 0
    with _document(path) as document:
        if document.pageCount() > MOST_PAGES:
            raise ValidationError("Este PDF tem páginas demais para ser lido como texto.")
        for page in range(document.pageCount()):
            found.append(document.getAllText(page).text())
            size += len(found[-1])
            if size > MOST_TEXT:
                raise ValidationError("Este PDF tem texto demais para ser lido.")
    return found


def render(path: Path, index: int) -> bytes:
    with _document(path) as document:
        points = document.pagePointSize(index)
        if points.isEmpty():
            raise ValidationError("Não foi possível abrir esta página.")
        size = QSize(PAGE_WIDTH, round(PAGE_WIDTH * points.height() / points.width()))
        if size.height() > MAX_PAGE_HEIGHT:
            size.scale(PAGE_WIDTH, MAX_PAGE_HEIGHT, Qt.AspectRatioMode.KeepAspectRatio)
        drawn = document.render(index, size)
    if drawn.isNull():
        raise ValidationError("Não foi possível abrir esta página.")
    # The page comes with a transparent background.
    page = QImage(drawn.size(), QImage.Format.Format_RGB32)
    page.fill(Qt.GlobalColor.white)
    painter = QPainter(page)
    painter.drawImage(0, 0, drawn)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    page.save(buffer, "BMP")
    return bytes(buffer.data())
