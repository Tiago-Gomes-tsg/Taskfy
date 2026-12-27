"""Keys that are written inside the address of a catalog, as Kavita does. They stay out of the backup file.

The file gets a mark in their place. When it is restored in the same computer, the key is found again in the data of
now or in the automatic copies, which never leave the data folder. In another computer the person adds the catalog again.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

MARK = "chave-fora-da-copia-"
_MARKED = re.compile(re.escape(MARK) + r"[0-9]{1,9}")
# The address of a catalog, the one of each page of a title read there, and the name that the catalog gives to it.
COLUMNS = (("reading_repositories", "url"), ("books", "file_path"), ("book_sources", "entry_id"))
_NAMES = re.compile(r"key|token|secret|senha|pass|pwd|auth|sig|credential|chave", re.IGNORECASE)
_GUID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE)


def _looks_like_key(part: str) -> bool:
    if _GUID.fullmatch(part):
        return True
    # Words joined by a hyphen are a name. A key has a long run without any, with letters and numbers mixed.
    return any(
        len(re.findall(r"\d", run)) >= 3 and re.search(r"[A-Za-z]", run) for run in re.findall(r"[A-Za-z0-9]{16,}", part)
    )


def keys_in(url: str) -> list[str]:
    if not url.startswith(("http://", "https://")):
        return []
    try:
        parts = urlsplit(url)
    except ValueError:
        return []
    found = [part for part in parts.path.split("/") if _looks_like_key(part)]
    for text in (parts.query, parts.fragment):
        for item in re.split(r"[&;]", text):
            name, _mark, value = item.partition("=")
            if len(value) >= 4 and (_NAMES.search(name) or _looks_like_key(value)):
                found.append(value)
    if parts.password:
        found.append(parts.password)
    return [part for part in found if not _MARKED.search(part)]


def _origin(url: str) -> tuple[str, str]:
    try:
        parts = urlsplit(url)
        return parts.scheme, parts.netloc.rpartition("@")[2].lower()
    except ValueError:
        return "", ""


def _addresses(db: sqlite3.Connection) -> list[str]:
    rows = db.execute("SELECT url FROM reading_repositories UNION SELECT file_path FROM books WHERE kind = 'online'")
    return sorted(str(url) for (url,) in rows)


def _rewrite(db: sqlite3.Connection, change) -> None:
    db.create_function("change", 1, change, deterministic=True)
    for table, column in COLUMNS:
        db.execute(f"UPDATE OR IGNORE {table} SET {column} = change({column}) WHERE change({column}) IS NOT {column}")


def take_out(database: Path) -> None:
    with closing(sqlite3.connect(database)) as db:
        # A key inside another one is replaced after it.
        keys = sorted({key for url in _addresses(db) for key in keys_in(url)}, key=lambda key: (-len(key), key))
        # A mark of an older restore may still be there, and two addresses cannot become the same.
        used = [int(mark.removeprefix(MARK)) for url in _addresses(db) for mark in _MARKED.findall(url)]
        first = max(used, default=-1) + 1
        marks = [
            (re.compile(rf"(?<![A-Za-z0-9]){re.escape(key)}(?![A-Za-z0-9])"), f"{MARK}{n}")
            for n, key in enumerate(keys, first)
        ]

        def change(text: object) -> object:
            for pattern, mark in marks if isinstance(text, str) else ():
                text = pattern.sub(mark, text)
            return text

        with db:
            _rewrite(db, change)
        db.execute("VACUUM")  # What was replaced or deleted would still be in the free parts of the file.


def put_back(database: Path, sources: Iterable[Path]) -> None:
    with closing(sqlite3.connect(database)) as db:
        missing = [url for url in _addresses(db) if _MARKED.search(url)]
        if not missing:
            return
        found: dict[str, tuple[str, tuple[str, str]]] = {}
        for known in _known(sources):
            for url in missing:
                marks = _MARKED.findall(url)
                pattern = r"([^/?&;#]+)".join(re.escape(piece) for piece in _MARKED.split(url))
                match = re.fullmatch(pattern, known)
                if match and _origin(url) == _origin(known) and set(match.groups()) <= set(keys_in(known)):
                    for mark, key in zip(marks, match.groups(), strict=True):
                        if mark not in found and key not in {used for used, _place in found.values()}:
                            found[mark] = key, _origin(known)

        def change(text: object) -> object:
            if not isinstance(text, str):
                return text

            def key(match: re.Match) -> str:
                value, place = found.get(match[0], ("", ("", "")))
                # A file made by someone else could ask for the key in an address of its own.
                plain = "/" not in text and "\\" not in text
                return value if value and (plain or _origin(text) == place) else match[0]

            return _MARKED.sub(key, text)

        with db:
            _rewrite(db, change)


def _known(sources: Iterable[Path]) -> Iterable[str]:
    seen: set[str] = set()
    for source in sources:
        try:
            with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True)) as db:
                fresh = [url for url in _addresses(db) if url not in seen]
        except sqlite3.Error:
            continue
        seen.update(fresh)
        yield from fresh
