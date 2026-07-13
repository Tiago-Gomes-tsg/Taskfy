from __future__ import annotations

from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class TaskBookLinkRepository(BaseRepository):
    def replace(self, task_id: int, book_id: int | None, location: str = "") -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute("DELETE FROM task_book_links WHERE task_id = ?", (task_id,))
            if book_id:
                connection.execute(
                    """
                    INSERT INTO task_book_links (task_id, book_id, location, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (task_id, book_id, location, now, now),
                )

    def get_book_id(self, task_id: int) -> int | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT book_id FROM task_book_links WHERE task_id = ?",
                (task_id,),
            ).fetchone()
        return int(row["book_id"]) if row else None
