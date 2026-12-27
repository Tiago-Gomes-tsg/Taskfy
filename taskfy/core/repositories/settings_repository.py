from __future__ import annotations

from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class SettingsRepository(BaseRepository):
    def get(self, key: str, default: str | None = None) -> str | None:
        with self.scope() as connection:
            row = connection.execute("SELECT value FROM app_settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default

    def get_int(self, key: str, default: int) -> int:
        try:
            return int(self.get(key) or default)
        except ValueError:
            return default

    def set(self, key: str, value: str) -> None:
        with self.scope() as connection:
            connection.execute(
                """
                INSERT INTO app_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at
                """,
                (key, value, utc_now_iso()),
            )

    def delete(self, key: str) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM app_settings WHERE key = ?", (key,))

    def all(self) -> dict[str, str]:
        with self.scope() as connection:
            rows = connection.execute("SELECT key, value FROM app_settings").fetchall()
        return {row["key"]: row["value"] for row in rows}
