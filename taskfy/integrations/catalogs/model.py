"""What a catalog page is made of."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Download:
    kind: str
    url: str


@dataclass(frozen=True, slots=True)
class Entry:
    id: str
    title: str
    author: str = ""
    summary: str = ""
    cover_url: str = ""
    feed_url: str = ""
    downloads: tuple[Download, ...] = ()
    pages_url: str = ""
    page_count: int = 0
    series: str = ""  # the collection where a chapter goes on the shelf
    comic: bool = False  # its files open as pages, even when the balloons are text


@dataclass(frozen=True, slots=True)
class Feed:
    title: str
    entries: tuple[Entry, ...]
    next_url: str = ""
    search_url: str = ""  # a template with {searchTerms}, or the address of a search description
