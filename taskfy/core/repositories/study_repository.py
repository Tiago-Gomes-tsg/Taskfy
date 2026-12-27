from __future__ import annotations

from collections.abc import Iterable

from taskfy.core.models.entities import (
    RoutineItem,
    StreakRule,
    StudyBlock,
    StudyPause,
    StudyRoutine,
    StudySession,
    StudySubject,
)
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

TABLES = {
    "study_routine": StudyRoutine, "routine_items": RoutineItem, "study_subjects": StudySubject,
    "study_blocks": StudyBlock, "study_sessions": StudySession, "streak_rules": StreakRule, "study_pauses": StudyPause,
}  # fmt: skip


class StudyRepository(BaseRepository):
    """The routine, the subjects, the week of study, what was done and the rules of the streaks."""

    def rows(self, table: str, ending: str = "", *values) -> list:
        with self.scope() as connection:
            return [TABLES[table].from_row(row) for row in connection.execute(f"SELECT * FROM {table} {ending}", values)]

    def save(self, table: str, row_id: int | None, **values) -> int:
        [saved] = self.save_all(table, [(row_id, values)])
        return saved

    def save_all(self, table: str, rows: Iterable[tuple[int | None, dict]]) -> list[int]:
        """All or nothing. A new row whose mark already exists is left as it is, and its id comes as 0.

        The tools of the agent run in another process, and both may make the same session at the same time.
        """
        assert table in TABLES
        now, saved = utc_now_iso(), []
        with self.scope() as connection:
            for row_id, values in rows:
                values = {**values, "updated_at": now}
                if row_id is None:
                    values.setdefault("created_at", now)
                    marks = ", ".join("?" * len(values))
                    cursor = connection.execute(
                        f"INSERT OR IGNORE INTO {table} ({', '.join(values)}) VALUES ({marks})", tuple(values.values())
                    )
                    saved.append(int(cursor.lastrowid) if cursor.rowcount == 1 else 0)
                else:
                    names = ", ".join(f"{name} = ?" for name in values)
                    connection.execute(f"UPDATE {table} SET {names} WHERE id = ?", (*values.values(), row_id))
                    saved.append(row_id)
        return saved

    def delete(self, table: str, row_id: int) -> None:
        assert table in TABLES
        with self.scope() as connection:
            connection.execute(f"DELETE FROM {table} WHERE id = ?", (row_id,))

    # What the streaks count, all by local day.

    def _tuples(self, sql: str, *values) -> list[tuple]:
        with self.scope() as connection:
            return [tuple(row) for row in connection.execute(sql, values)]

    def reviews(self) -> list[tuple[str, int, int]]:
        """Day, deck and how many cards were reviewed."""
        return self._tuples(
            "SELECT date(r.reviewed_at, 'localtime'), c.deck_id, COUNT(*) FROM flashcard_reviews r "
            "JOIN flashcards c ON c.id = r.flashcard_id GROUP BY 1, 2"
        )

    def focus(self) -> list[tuple[str, int, str, int]]:
        """Day, task, its category and the seconds of focus."""
        return self._tuples(
            "SELECT date(f.started_at, 'localtime'), f.task_id, COALESCE(c.name, ''), SUM(f.elapsed_seconds) "
            "FROM focus_sessions f JOIN tasks t ON t.id = f.task_id LEFT JOIN categories c ON c.id = t.category_id "
            "WHERE f.ended_at IS NOT NULL GROUP BY 1, 2"
        )

    def gym_days(self) -> list[str]:
        return [day for (day,) in self._tuples("SELECT DISTINCT date(done_at, 'localtime') FROM gym_sets")]
