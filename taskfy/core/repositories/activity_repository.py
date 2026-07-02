from __future__ import annotations

from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class ActivityRepository(BaseRepository):
    def record(self, action: str, entity_type: str, entity_id: int | None = None, details: str = "") -> None:
        with self.scope() as connection:
            connection.execute(
                """
                INSERT INTO activity_log (action, entity_type, entity_id, details, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (action, entity_type, entity_id, details, utc_now_iso()),
            )

    def list_recent(self, limit: int = 100) -> list[dict]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM activity_log ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(row) for row in rows]
