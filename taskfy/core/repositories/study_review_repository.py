from __future__ import annotations

from taskfy.core.repositories.base import BaseRepository


class StudyReviewRepository(BaseRepository):
    """Counts of what was studied. An empty name counts everything."""

    def _number(self, sql: str, *values: object) -> int:
        with self.scope() as connection:
            return int(connection.execute(sql, values).fetchone()[0] or 0)

    def _names(self, table: str) -> list[str]:
        with self.scope() as connection:
            return [row["name"] for row in connection.execute(f"SELECT name FROM {table} ORDER BY name COLLATE NOCASE")]

    def decks(self) -> list[str]:
        return self._names("flashcard_decks")

    def notebooks(self) -> list[str]:
        return self._names("notebooks")

    def reviews(self, deck: str = "", *, right: bool = False) -> int:
        return self._number(
            "SELECT COUNT(*) FROM flashcard_reviews r JOIN flashcards c ON c.id = r.flashcard_id"
            " JOIN flashcard_decks d ON d.id = c.deck_id WHERE (? = '' OR fold(d.name) = fold(?)) AND (? = 0 OR r.rating <> 'again')",
            deck, deck, int(right),
        )  # fmt: skip

    def lessons(self, notebook: str = "") -> int:
        return self._number(
            "SELECT COUNT(*) FROM study_materials m LEFT JOIN notebooks n ON n.id = m.notebook_id"
            " WHERE m.kind = 'video' AND m.seen_at IS NOT NULL AND (? = '' OR fold(n.name) = fold(?))",
            notebook, notebook,
        )  # fmt: skip

    def homework_done(self, notebook: str = "") -> int:
        return self._number(
            "SELECT COUNT(*) FROM study_homework h JOIN tasks t ON t.id = h.task_id LEFT JOIN notebooks n ON n.id = h.notebook_id"
            " WHERE t.status = 'done' AND t.deleted_at IS NULL AND (? = '' OR fold(n.name) = fold(?))",
            notebook, notebook,
        )  # fmt: skip

    def deck_facts(self) -> list[dict]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT d.name, COUNT(DISTINCT c.id) AS cards, COUNT(r.id) AS reviews,"
                " COALESCE(SUM(r.rating <> 'again'), 0) AS right FROM flashcard_decks d"
                " LEFT JOIN flashcards c ON c.deck_id = d.id AND c.archived_at IS NULL"
                " LEFT JOIN flashcard_reviews r ON r.flashcard_id = c.id AND r.reviewed_at > datetime('now', '-30 days')"
                " GROUP BY d.id ORDER BY d.name COLLATE NOCASE LIMIT 40"
            ).fetchall()
        return [dict(row) for row in rows]

    def hard_cards(self, limit: int) -> list[dict]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT c.front, COUNT(*) AS missed FROM flashcard_reviews r JOIN flashcards c ON c.id = r.flashcard_id"
                " WHERE r.rating = 'again' AND c.archived_at IS NULL AND r.reviewed_at > datetime('now', '-30 days')"
                " GROUP BY c.id ORDER BY missed DESC, c.id LIMIT ?",
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]
