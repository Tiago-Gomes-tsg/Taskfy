from __future__ import annotations

from taskfy.core.models.entities import Subtask
from taskfy.core.repositories.base import BaseRepository


class SubtaskRepository(BaseRepository):
    def list_for_task(self, task_id: int) -> list[Subtask]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT * FROM subtasks
                WHERE task_id = ?
                ORDER BY position ASC, id ASC
                """,
                (task_id,),
            ).fetchall()
        return [Subtask.from_row(row) for row in rows]

    def replace_for_task(self, task_id: int, titles: list[str]) -> None:
        with self.scope() as connection:
            existing = connection.execute(
                "SELECT id, title, completed FROM subtasks WHERE task_id = ?",
                (task_id,),
            ).fetchall()
            completed_by_title = {row["title"]: row["completed"] for row in existing}
            connection.execute("DELETE FROM subtasks WHERE task_id = ?", (task_id,))
            for position, title in enumerate(titles):
                connection.execute(
                    """
                    INSERT INTO subtasks (task_id, title, completed, position)
                    VALUES (?, ?, ?, ?)
                    """,
                    (task_id, title, int(completed_by_title.get(title, 0)), position),
                )

    def get(self, subtask_id: int) -> Subtask | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM subtasks WHERE id = ?", (subtask_id,)).fetchone()
        return Subtask.from_row(row) if row else None

    def rename(self, subtask_id: int, title: str) -> None:
        with self.scope() as connection:
            connection.execute("UPDATE subtasks SET title = ? WHERE id = ?", (title, subtask_id))

    def set_completed(self, subtask_id: int, completed: bool) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE subtasks SET completed = ? WHERE id = ?",
                (int(completed), subtask_id),
            )
