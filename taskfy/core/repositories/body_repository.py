from __future__ import annotations

from taskfy.core.models.entities import BodyMeasure
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class BodyRepository(BaseRepository):
    def measures(self) -> list[BodyMeasure]:
        """From the oldest day to the newest."""
        with self.scope() as connection:
            return [BodyMeasure.from_row(row) for row in connection.execute("SELECT * FROM body_measures ORDER BY day, id")]

    def save(self, measure: str, day: str, value: float) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO body_measures (mark, measure, day, value, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT (mark) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                (f"{measure}|{day}", measure, day, value, now, now),
            )

    def remove(self, measure: str, day: str) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM body_measures WHERE mark = ?", (f"{measure}|{day}",))
