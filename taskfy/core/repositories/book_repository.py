from __future__ import annotations

from taskfy.core.models.entities import Book
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.text import fold
from taskfy.core.time_utils import utc_now_iso


class BookRepository(BaseRepository):
    def create(self, data: dict) -> Book:
        now = utc_now_iso()
        fields = {
            "title": data["title"],
            "author": data.get("author", ""),
            "kind": data["kind"],
            "file_path": data["file_path"],
            "internal_copy": int(bool(data.get("internal_copy", True))),
            "favorite": int(bool(data.get("favorite", False))),
            "progress_percent": int(data.get("progress_percent", 0)),
            "category": data.get("category", ""),
            "collection": data.get("collection", ""),
            "created_at": now,
            "updated_at": now,
        }
        columns = ", ".join(fields)
        placeholders = ", ".join("?" for _ in fields)
        with self.scope() as connection:
            cursor = connection.execute(
                f"INSERT INTO books ({columns}) VALUES ({placeholders})", tuple(fields.values())
            )
            book_id = int(cursor.lastrowid)
        book = self.get(book_id)
        assert book is not None
        return book

    def get(self, book_id: int) -> Book | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM books WHERE id = ?", (book_id,)).fetchone()
        return Book.from_row(row) if row else None

    def get_by_file_path(self, file_path: str) -> Book | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM books WHERE file_path = ?", (file_path,)).fetchone()
        return Book.from_row(row) if row else None

    def known_paths(self) -> set[str]:
        with self.scope() as connection:
            return {row["file_path"] for row in connection.execute("SELECT file_path FROM books")}

    def list_books(self, *, search: str | None = None, kinds: tuple[str, ...] = ()) -> list[Book]:
        clauses = ["archived_at IS NULL"]
        params: list[object] = []
        if search:
            clauses.append("(fold(title) LIKE ? OR fold(author) LIKE ? OR fold(collection) LIKE ?)")
            term = f"%{fold(search)}%"
            params.extend([term, term, term])
        if kinds:
            clauses.append(f"kind IN ({', '.join('?' for _ in kinds)})")
            params.extend(kinds)
        sql = "SELECT * FROM books WHERE " + " AND ".join(clauses)
        sql += " ORDER BY favorite DESC, updated_at DESC"
        with self.scope() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [Book.from_row(row) for row in rows]

    def update_progress(self, book_id: int, progress_percent: int) -> Book | None:
        progress = max(0, min(100, int(progress_percent)))
        with self.scope() as connection:
            connection.execute(
                "UPDATE books SET progress_percent = ?, updated_at = ? WHERE id = ?",
                (progress, utc_now_iso(), book_id),
            )
        return self.get(book_id)

    def update_metadata(self, book_id: int, title: str, author: str) -> Book | None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE books SET title = ?, author = ?, updated_at = ? WHERE id = ?",
                (title, author, utc_now_iso(), book_id),
            )
        return self.get(book_id)

    def move(self, book_id: int, file_path: str) -> Book | None:
        """The same book, with its file in another place."""
        with self.scope() as connection:
            connection.execute("UPDATE books SET file_path = ?, internal_copy = 0 WHERE id = ?", (file_path, book_id))
        return self.get(book_id)

    def place(self, book_ids: list[int], changes: dict[str, str]) -> None:
        """Put books in a folder: `changes` has the category, the collection or both."""
        sets = ", ".join(f"{column} = ?" for column in changes)
        with self.scope() as connection:
            connection.executemany(
                f"UPDATE books SET {sets}, updated_at = ? WHERE id = ?",
                [(*changes.values(), utc_now_iso(), book_id) for book_id in book_ids],
            )

    def toggle_favorite(self, book_id: int) -> Book | None:
        book = self.get(book_id)
        if not book:
            return None
        with self.scope() as connection:
            connection.execute(
                "UPDATE books SET favorite = ?, updated_at = ? WHERE id = ?",
                (0 if book.favorite else 1, utc_now_iso(), book_id),
            )
        return self.get(book_id)

    def archive(self, book_id: int) -> Book | None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE books SET archived_at = ?, updated_at = ? WHERE id = ?",
                (utc_now_iso(), utc_now_iso(), book_id),
            )
        return self.get(book_id)

    def delete(self, book_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM books WHERE id = ?", (book_id,))
