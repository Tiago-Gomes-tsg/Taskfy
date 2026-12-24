from __future__ import annotations

from taskfy.core.models.entities import BookSource, ReadingRepository
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class ReadingRepositoryStore(BaseRepository):
    """The repositories the user added, and where each book came from."""

    def create(self, name: str, url: str, username: str) -> ReadingRepository:
        with self.scope() as connection:
            cursor = connection.execute(
                "INSERT INTO reading_repositories (name, url, username, created_at) VALUES (?, ?, ?, ?)",
                (name, url, username, utc_now_iso()),
            )
            repository_id = int(cursor.lastrowid)
        repository = self.get(repository_id)
        assert repository is not None
        return repository

    def get(self, repository_id: int) -> ReadingRepository | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT * FROM reading_repositories WHERE id = ?", (repository_id,)
            ).fetchone()
        return ReadingRepository.from_row(row) if row else None

    def list_all(self) -> list[ReadingRepository]:
        with self.scope() as connection:
            rows = connection.execute("SELECT * FROM reading_repositories ORDER BY fold(name)").fetchall()
        return [ReadingRepository.from_row(row) for row in rows]

    def delete(self, repository_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM reading_repositories WHERE id = ?", (repository_id,))

    def source(self, book_id: int) -> BookSource | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM book_sources WHERE book_id = ?", (book_id,)).fetchone()
        return BookSource.from_row(row) if row else None

    def save_source(self, source: BookSource) -> None:
        with self.scope() as connection:
            connection.execute(
                """
                INSERT OR REPLACE INTO book_sources
                    (book_id, repository_id, entry_id, page_index, page_count)
                VALUES (?, ?, ?, ?, ?)
                """,
                (source.book_id, source.repository_id, source.entry_id, source.page_index, source.page_count),
            )

    def saved_books(self, repository_id: int) -> dict[tuple[str, str], int]:
        """Book ids by (entry, kind), for what is still on the shelf."""
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT s.entry_id, b.kind, b.id
                FROM book_sources s JOIN books b ON b.id = s.book_id
                WHERE s.repository_id = ? AND b.archived_at IS NULL
                """,
                (repository_id,),
            ).fetchall()
        return {(row["entry_id"], row["kind"]): row["id"] for row in rows}
