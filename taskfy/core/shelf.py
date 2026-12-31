"""In which folder of the shelf a book is. The phone has the same rules in celular/src/estante.js: change both."""

from __future__ import annotations

import re

from taskfy.core.text import fold

BOOK, MANGA, COMIC = "book", "manga", "comic"
CATEGORIES = {BOOK: "Livros", MANGA: "Mangás", COMIC: "Quadrinhos"}
MAX_COLLECTION_LENGTH = 80
_MANGA = re.compile(r"\b(mangas?|manhwas?|manhuas?|webtoons?)\b")
_COMIC = re.compile(r"\b(hqs?|quadrinhos?|gibis?|comics?|graphic novels?)\b")
_PAGES = {"cbz", "cbr", "cb7", "online"}


def natural_order(name: str) -> list[tuple[int, int, str]]:
    """Sort "2.jpg" before "10.jpg"."""
    parts = re.split(r"([0-9]+)", name)
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in parts if part]


def shelf_order(name: str) -> list[tuple[int, int, str]]:
    """The order of the shelf, which takes no notice of capitals and accents."""
    return natural_order(fold(name))


def guess(kind: str, *names: str) -> str:
    """For a book whose folder nobody chose. An EPUB is text, so its name says nothing."""
    text = fold(" ".join(names))
    if kind == "epub":
        return BOOK
    if _MANGA.search(text):
        return MANGA
    return COMIC if kind in _PAGES or _COMIC.search(text) else BOOK


def category_of(book) -> str:
    """The folder that was chosen, or else what the format and the names tell."""
    return book.category if book.category in CATEGORIES else guess(book.kind, book.title, book.collection)
