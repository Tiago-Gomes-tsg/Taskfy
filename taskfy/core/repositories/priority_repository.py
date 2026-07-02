from __future__ import annotations

from taskfy.core.models.entities import Priority
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class PriorityRepository(BaseRepository):
    def list_all(self) -> list[Priority]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT p.*, COUNT(t.id) AS task_count
                FROM priorities p
                LEFT JOIN tasks t ON t.priority_id = p.id AND t.deleted_at IS NULL
                GROUP BY p.id
                ORDER BY p.position ASC, p.weight DESC, p.name ASC
                """
            ).fetchall()
        return [Priority.from_row(row) for row in rows]

    def get(self, priority_id: int) -> Priority | None:
        with self.scope() as connection:
            row = connection.execute(
                """
                SELECT p.*, COUNT(t.id) AS task_count
                FROM priorities p
                LEFT JOIN tasks t ON t.priority_id = p.id AND t.deleted_at IS NULL
                WHERE p.id = ?
                GROUP BY p.id
                """,
                (priority_id,),
            ).fetchone()
        return Priority.from_row(row) if row else None

    def create(
        self,
        name: str,
        color: str,
        weight: int,
        description: str | None = None,
        icon_name: str | None = None,
    ) -> Priority:
        now = utc_now_iso()
        with self.scope() as connection:
            position = connection.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM priorities").fetchone()[0]
            cursor = connection.execute(
                """
                INSERT INTO priorities
                    (name, color, weight, description, icon_name, position, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, color, weight, description, icon_name, position, now, now),
            )
            priority_id = int(cursor.lastrowid)
        priority = self.get(priority_id)
        assert priority is not None
        return priority

    def update(
        self,
        priority_id: int,
        name: str,
        color: str,
        weight: int,
        description: str | None,
        icon_name: str | None,
    ) -> Priority | None:
        with self.scope() as connection:
            connection.execute(
                """
                UPDATE priorities
                SET name = ?, color = ?, weight = ?, description = ?, icon_name = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, color, weight, description, icon_name, utc_now_iso(), priority_id),
            )
        return self.get(priority_id)

    def delete(self, priority_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM priorities WHERE id = ?", (priority_id,))

    def reorder(self, ordered_ids: list[int]) -> None:
        now = utc_now_iso()
        count = len(ordered_ids)
        with self.scope() as connection:
            for position, priority_id in enumerate(ordered_ids):
                weight = max(0, (count - position - 1) * 20)
                connection.execute(
                    """
                    UPDATE priorities
                    SET position = ?, weight = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (position, weight, now, priority_id),
                )
