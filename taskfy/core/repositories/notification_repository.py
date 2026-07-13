from __future__ import annotations

from taskfy.core.models.entities import Notification
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class NotificationRepository(BaseRepository):
    def create(self, kind: str, title: str, body: str, task_id: int | None = None) -> Notification:
        with self.scope() as connection:
            cursor = connection.execute(
                """
                INSERT INTO notifications (kind, title, body, task_id, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (kind, title, body, task_id, utc_now_iso()),
            )
            notification_id = int(cursor.lastrowid)
        notification = self.get(notification_id)
        assert notification is not None
        return notification

    def get(self, notification_id: int) -> Notification | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT * FROM notifications WHERE id = ?", (notification_id,)
            ).fetchone()
        return Notification.from_row(row) if row else None

    def list_unread(self, limit: int = 100) -> list[Notification]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT * FROM notifications
                WHERE read_at IS NULL
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [Notification.from_row(row) for row in rows]

    def mark_read(self, notification_id: int) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE notifications SET read_at = ? WHERE id = ?",
                (utc_now_iso(), notification_id),
            )

    def has_unread_for_task(self, kind: str, task_id: int, body: str) -> bool:
        with self.scope() as connection:
            row = connection.execute(
                """
                SELECT 1
                FROM notifications
                WHERE kind = ?
                  AND task_id = ?
                  AND body = ?
                  AND read_at IS NULL
                LIMIT 1
                """,
                (kind, task_id, body),
            ).fetchone()
        return row is not None
