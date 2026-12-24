from __future__ import annotations

from taskfy.core.enums import FocusState
from taskfy.core.models.entities import FocusSession
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class FocusRepository(BaseRepository):
    def create(self, task_id: int | None, estimated_minutes: int | None) -> FocusSession:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                """
                INSERT INTO focus_sessions
                    (task_id, started_at, estimated_minutes, state)
                VALUES (?, ?, ?, ?)
                """,
                (task_id, now, estimated_minutes, FocusState.RUNNING.value),
            )
            session_id = int(cursor.lastrowid)
        session = self.get(session_id)
        assert session is not None
        return session

    def get(self, session_id: int) -> FocusSession | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT * FROM focus_sessions WHERE id = ?", (session_id,)
            ).fetchone()
        return FocusSession.from_row(row) if row else None

    def active(self) -> FocusSession | None:
        with self.scope() as connection:
            row = connection.execute(
                """
                SELECT * FROM focus_sessions
                WHERE state IN ('running', 'paused')
                ORDER BY started_at DESC
                LIMIT 1
                """
            ).fetchone()
        return FocusSession.from_row(row) if row else None

    def update(self, session_id: int, data: dict) -> FocusSession | None:
        if not data:
            return self.get(session_id)
        assignments = ", ".join(f"{key} = ?" for key in data)
        params = list(data.values()) + [session_id]
        with self.scope() as connection:
            connection.execute(f"UPDATE focus_sessions SET {assignments} WHERE id = ?", params)
        return self.get(session_id)

    def list_recent(self, limit: int = 100) -> list[FocusSession]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM focus_sessions ORDER BY started_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [FocusSession.from_row(row) for row in rows]

    def seconds_by_day(self, limit: int = 14) -> list[dict]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT date(started_at, 'localtime') AS day, SUM(elapsed_seconds) AS seconds
                FROM focus_sessions
                WHERE state IN ('stopped', 'completed')
                GROUP BY day
                ORDER BY day DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
