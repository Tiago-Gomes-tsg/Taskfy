from __future__ import annotations

from taskfy.core.models.entities import TaskTemplate
from taskfy.core.repositories.base import BaseRepository


class TaskTemplateRepository(BaseRepository):
    def list_all(self) -> list[TaskTemplate]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM task_templates ORDER BY name ASC"
            ).fetchall()
        return [TaskTemplate.from_row(row) for row in rows]

    def get(self, template_id: int) -> TaskTemplate | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT * FROM task_templates WHERE id = ?",
                (template_id,),
            ).fetchone()
        return TaskTemplate.from_row(row) if row else None
