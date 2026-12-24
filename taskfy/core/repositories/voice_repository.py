from __future__ import annotations

from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class VoiceRepository(BaseRepository):
    """How the voice of the AI is. Without a row, it is the usual one."""

    def get(self) -> tuple[int, int, int] | None:
        with self.scope() as connection:
            row = connection.execute("SELECT speed, pitch, robot FROM voice_tone").fetchone()
        return tuple(row) if row else None

    def save(self, speed: int, pitch: int, robot: int) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO voice_tone (id, speed, pitch, robot, created_at, updated_at) VALUES (1, ?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET speed = excluded.speed, pitch = excluded.pitch, robot = excluded.robot, "
                "updated_at = excluded.updated_at",
                (speed, pitch, robot, now, now),
            )
