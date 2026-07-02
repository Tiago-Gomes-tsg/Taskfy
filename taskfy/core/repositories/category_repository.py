from __future__ import annotations

from taskfy.core.models.entities import Category
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class CategoryRepository(BaseRepository):
    def list_all(self) -> list[Category]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT c.*, COUNT(t.id) AS task_count
                FROM categories c
                LEFT JOIN tasks t ON t.category_id = c.id AND t.deleted_at IS NULL
                GROUP BY c.id
                ORDER BY c.position ASC, c.name ASC
                """
            ).fetchall()
        return [Category.from_row(row) for row in rows]

    def get(self, category_id: int) -> Category | None:
        with self.scope() as connection:
            row = connection.execute(
                """
                SELECT c.*, COUNT(t.id) AS task_count
                FROM categories c
                LEFT JOIN tasks t ON t.category_id = c.id AND t.deleted_at IS NULL
                WHERE c.id = ?
                GROUP BY c.id
                """,
                (category_id,),
            ).fetchone()
        return Category.from_row(row) if row else None

    def create(self, name: str, color: str, icon_name: str | None = None) -> Category:
        now = utc_now_iso()
        with self.scope() as connection:
            position = connection.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM categories").fetchone()[0]
            cursor = connection.execute(
                """
                INSERT INTO categories (name, color, icon_name, position, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, color, icon_name, position, now, now),
            )
            category_id = int(cursor.lastrowid)
        category = self.get(category_id)
        assert category is not None
        return category

    def update(self, category_id: int, name: str, color: str, icon_name: str | None) -> Category | None:
        with self.scope() as connection:
            connection.execute(
                """
                UPDATE categories
                SET name = ?, color = ?, icon_name = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, color, icon_name, utc_now_iso(), category_id),
            )
        return self.get(category_id)

    def delete(self, category_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM categories WHERE id = ?", (category_id,))

    def reorder(self, ordered_ids: list[int]) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            for position, category_id in enumerate(ordered_ids):
                connection.execute(
                    "UPDATE categories SET position = ?, updated_at = ? WHERE id = ?",
                    (position, now, category_id),
                )
