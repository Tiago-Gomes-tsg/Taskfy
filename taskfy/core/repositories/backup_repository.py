from __future__ import annotations

from taskfy.core.models.entities import BackupRecord
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class BackupRepository(BaseRepository):
    def create(
        self,
        file_path: str,
        location: str,
        size_bytes: int,
        checksum: str,
        status: str,
        notes: str = "",
    ) -> BackupRecord:
        with self.scope() as connection:
            cursor = connection.execute(
                """
                INSERT INTO backup_history
                    (file_path, location, size_bytes, checksum, status, created_at, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (file_path, location, size_bytes, checksum, status, utc_now_iso(), notes),
            )
            backup_id = int(cursor.lastrowid)
        record = self.get(backup_id)
        assert record is not None
        return record

    def get(self, backup_id: int) -> BackupRecord | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT * FROM backup_history WHERE id = ?", (backup_id,)
            ).fetchone()
        return BackupRecord.from_row(row) if row else None

    def list_recent(self, limit: int = 50) -> list[BackupRecord]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM backup_history ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return [BackupRecord.from_row(row) for row in rows]
