from __future__ import annotations

from taskfy.core.models.entities import Homework, Material
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

HOMEWORK = """
    SELECT h.*, t.title, t.status, t.start_datetime, t.due_datetime, t.completed_at, n.name AS notebook
    FROM study_homework h JOIN tasks t ON t.id = h.task_id LEFT JOIN notebooks n ON n.id = h.notebook_id
    WHERE t.deleted_at IS NULL AND t.status <> 'archived'
"""


class MaterialRepository(BaseRepository):
    """The files of the folder of study materials, and the homework."""

    def list_all(self) -> list[Material]:
        with self.scope() as connection:
            return [Material.from_row(row) for row in connection.execute("SELECT * FROM study_materials")]

    def get(self, material_id: int) -> Material | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM study_materials WHERE id = ?", (material_id,)).fetchone()
        return Material.from_row(row) if row else None

    def by_key(self, key: str) -> Material | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM study_materials WHERE key = ?", (key,)).fetchone()
        return Material.from_row(row) if row else None

    def add(self, items: list[tuple[str, str, int, str]]) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.executemany(
                "INSERT OR IGNORE INTO study_materials (key, kind, size, sha256, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                [(*item, now, now) for item in items],
            )

    def update(self, material_id: int, **values: object) -> None:
        values["updated_at"] = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                f"UPDATE study_materials SET {', '.join(f'{name} = ?' for name in values)} WHERE id = ?",
                (*values.values(), material_id),
            )

    def rename(self, old: str, new: str) -> None:
        """The file moved inside the folder: what points to it goes along."""
        with self.scope() as connection:
            connection.execute("DELETE FROM study_materials WHERE key = ?", (new,))
            connection.execute("UPDATE study_materials SET key = ?, updated_at = ? WHERE key = ?", (new, utc_now_iso(), old))
            connection.execute("UPDATE notebook_sources SET material = ? WHERE material = ?", (new, old))
            connection.execute("UPDATE study_homework SET material = ? WHERE material = ?", (new, old))

    def delete(self, material_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM study_materials WHERE id = ?", (material_id,))

    # Homework

    def add_homework(self, task_id: int, notebook_id: int | None, kind: str, material: str) -> int:
        with self.scope() as connection:
            return int(
                connection.execute(
                    "INSERT INTO study_homework (task_id, notebook_id, kind, material, created_at) VALUES (?, ?, ?, ?, ?)",
                    (task_id, notebook_id, kind, material, utc_now_iso()),
                ).lastrowid
            )

    def homework(self, notebook_id: int | None = None) -> list[Homework]:
        """From the closest date to the farthest."""
        with self.scope() as connection:
            rows = connection.execute(
                f"{HOMEWORK} AND (? IS NULL OR h.notebook_id = ?) ORDER BY t.due_datetime IS NULL, t.due_datetime, h.id",
                (notebook_id, notebook_id),
            ).fetchall()
        return [Homework.from_row(row) for row in rows]
