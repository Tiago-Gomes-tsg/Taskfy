from __future__ import annotations

from collections.abc import Iterable

from taskfy.core.models.entities import AnimeEpisode, AnimeSeries
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

SERIES = """
    SELECT s.*, COUNT(e.id) AS episode_count, COUNT(e.watched_at) AS watched_count
    FROM anime_series s LEFT JOIN anime_episodes e ON e.series_id = s.id
"""


class AnimeRepository(BaseRepository):
    """Series, their episodes and what was already watched."""

    def create(self, title: str, kind: str, url: str, cover_url: str) -> AnimeSeries:
        with self.scope() as connection:
            cursor = connection.execute(
                "INSERT INTO anime_series (title, kind, url, cover_url, created_at) VALUES (?, ?, ?, ?, ?)",
                (title, kind, url, cover_url, utc_now_iso()),
            )
            series_id = int(cursor.lastrowid)
        series = self.get(series_id)
        assert series is not None
        return series

    def get(self, series_id: int) -> AnimeSeries | None:
        with self.scope() as connection:
            row = connection.execute(f"{SERIES} WHERE s.id = ? GROUP BY s.id", (series_id,)).fetchone()
        return AnimeSeries.from_row(row) if row else None

    def by_url(self, url: str) -> AnimeSeries | None:
        with self.scope() as connection:
            row = connection.execute(f"{SERIES} WHERE s.url = ? GROUP BY s.id", (url,)).fetchone()
        return AnimeSeries.from_row(row) if row else None

    def list_all(self) -> list[AnimeSeries]:
        with self.scope() as connection:
            rows = connection.execute(f"{SERIES} GROUP BY s.id ORDER BY fold(s.title)").fetchall()
        return [AnimeSeries.from_row(row) for row in rows]

    def rename(self, series_id: int, title: str) -> None:
        with self.scope() as connection:
            connection.execute("UPDATE anime_series SET title = ? WHERE id = ?", (title, series_id))

    def delete(self, series_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM anime_series WHERE id = ?", (series_id,))

    def episodes(self, series_id: int) -> list[AnimeEpisode]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT * FROM anime_episodes WHERE series_id = ? ORDER BY number, id", (series_id,)
            ).fetchall()
        return [AnimeEpisode.from_row(row) for row in rows]

    def episode(self, episode_id: int) -> AnimeEpisode | None:
        with self.scope() as connection:
            row = connection.execute("SELECT * FROM anime_episodes WHERE id = ?", (episode_id,)).fetchone()
        return AnimeEpisode.from_row(row) if row else None

    def save_episodes(
        self, series_id: int, found: Iterable[tuple[int, str, str]], *, remove_missing: bool
    ) -> None:
        """Add or update (number, title, address). What was watched is kept."""
        found = list(found)
        with self.scope() as connection:
            if not connection.execute("SELECT 1 FROM anime_series WHERE id = ?", (series_id,)).fetchone():
                return  # removed while the list was loading
            connection.executemany(
                """
                INSERT INTO anime_episodes (series_id, number, title, address) VALUES (?, ?, ?, ?)
                ON CONFLICT (series_id, address) DO UPDATE SET number = excluded.number, title = excluded.title
                """,
                [(series_id, *item) for item in found],
            )
            if remove_missing:
                addresses = {address for _number, _title, address in found}
                rows = connection.execute(
                    "SELECT id, address FROM anime_episodes WHERE series_id = ?", (series_id,)
                ).fetchall()
                connection.executemany(
                    "DELETE FROM anime_episodes WHERE id = ?",
                    [(row["id"],) for row in rows if row["address"] not in addresses],
                )

    def set_watched(self, episode_id: int, watched: bool) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE anime_episodes SET watched_at = ?, position_ms = 0 WHERE id = ?",
                (utc_now_iso() if watched else None, episode_id),
            )

    def set_position(self, episode_id: int, position_ms: int) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE anime_episodes SET position_ms = ? WHERE id = ?", (position_ms, episode_id)
            )
