from __future__ import annotations

from taskfy.core.models.entities import Flashcard, FlashcardDeck
from taskfy.core.repositories.base import BaseRepository
from taskfy.core.text import fold
from taskfy.core.time_utils import utc_now_iso

# A card counts as learned when its next review is at least this many days away.
LEARNED_DAYS = 21

DECK_SELECT = f"""
SELECT
    d.*,
    COUNT(CASE WHEN c.archived_at IS NULL THEN c.id END) AS card_count,
    COALESCE(SUM(CASE WHEN c.archived_at IS NULL AND (c.due_at IS NULL OR c.due_at <= ?) THEN 1 ELSE 0 END), 0) AS due_count,
    COUNT(CASE WHEN c.archived_at IS NULL AND c.interval_days >= {LEARNED_DAYS} THEN c.id END) AS learned_count
FROM flashcard_decks d
LEFT JOIN flashcards c ON c.deck_id = d.id
"""

CARD_SELECT = """
SELECT c.*, d.name AS deck_name
FROM flashcards c
JOIN flashcard_decks d ON d.id = c.deck_id
"""


class FlashcardRepository(BaseRepository):
    def create_deck(self, name: str, description: str = "") -> FlashcardDeck:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                """
                INSERT INTO flashcard_decks (name, description, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (name, description, now, now),
            )
            deck_id = int(cursor.lastrowid)
        deck = self.get_deck(deck_id)
        assert deck is not None
        return deck

    def get_deck(self, deck_id: int) -> FlashcardDeck | None:
        now = utc_now_iso()
        with self.scope() as connection:
            row = connection.execute(
                DECK_SELECT + " WHERE d.id = ? GROUP BY d.id",
                (now, deck_id),
            ).fetchone()
        return FlashcardDeck.from_row(row) if row else None

    def get_deck_by_name(self, name: str) -> FlashcardDeck | None:
        now = utc_now_iso()
        with self.scope() as connection:
            row = connection.execute(
                DECK_SELECT + " WHERE LOWER(d.name) = LOWER(?) GROUP BY d.id",
                (now, name),
            ).fetchone()
        return FlashcardDeck.from_row(row) if row else None

    def list_decks(self) -> list[FlashcardDeck]:
        now = utc_now_iso()
        with self.scope() as connection:
            rows = connection.execute(
                DECK_SELECT + " GROUP BY d.id ORDER BY d.updated_at DESC",
                (now,),
            ).fetchall()
        return [FlashcardDeck.from_row(row) for row in rows]

    def update_deck(self, deck_id: int, name: str, description: str) -> FlashcardDeck | None:
        with self.scope() as connection:
            connection.execute(
                """
                UPDATE flashcard_decks
                SET name = ?, description = ?, updated_at = ?
                WHERE id = ?
                """,
                (name, description, utc_now_iso(), deck_id),
            )
        return self.get_deck(deck_id)

    def delete_deck(self, deck_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM flashcard_decks WHERE id = ?", (deck_id,))

    def create_card(self, deck_id: int, front: str, back: str) -> Flashcard:
        now = utc_now_iso()
        with self.scope() as connection:
            cursor = connection.execute(
                """
                INSERT INTO flashcards (deck_id, front, back, due_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (deck_id, front, back, now, now, now),
            )
            card_id = int(cursor.lastrowid)
        card = self.get_card(card_id)
        assert card is not None
        return card

    def create_cards(self, deck_id: int, cards: list[tuple[str, str]]) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.executemany(
                """
                INSERT INTO flashcards (deck_id, front, back, due_at, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [(deck_id, front, back, now, now, now) for front, back in cards],
            )

    def get_card(self, card_id: int) -> Flashcard | None:
        with self.scope() as connection:
            row = connection.execute(CARD_SELECT + " WHERE c.id = ?", (card_id,)).fetchone()
        return Flashcard.from_row(row) if row else None

    def list_cards(
        self,
        deck_id: int | None = None,
        *,
        due_only: bool = False,
        archived: bool = False,
        search: str = "",
    ) -> list[Flashcard]:
        clauses = [f"c.archived_at IS {'NOT ' if archived else ''}NULL"]
        params: list[object] = []
        if search:
            clauses.append("(INSTR(fold(c.front), ?) OR INSTR(fold(c.back), ?))")
            params += [fold(search)] * 2
        if deck_id:
            clauses.append("c.deck_id = ?")
            params.append(deck_id)
        if due_only:
            clauses.append("(c.due_at IS NULL OR c.due_at <= ?)")
            params.append(utc_now_iso())
        sql = CARD_SELECT + " WHERE " + " AND ".join(clauses) + " ORDER BY c.due_at ASC, c.created_at ASC"
        with self.scope() as connection:
            rows = connection.execute(sql, params).fetchall()
        return [Flashcard.from_row(row) for row in rows]

    def update_card(self, card_id: int, deck_id: int, front: str, back: str) -> Flashcard | None:
        with self.scope() as connection:
            connection.execute(
                """
                UPDATE flashcards
                SET deck_id = ?, front = ?, back = ?, updated_at = ?
                WHERE id = ?
                """,
                (deck_id, front, back, utc_now_iso(), card_id),
            )
        return self.get_card(card_id)

    def review_card(self, card_id: int, rating: str, next_due_at: str, interval_days: int) -> Flashcard | None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO flashcard_reviews (flashcard_id, rating, reviewed_at) VALUES (?, ?, ?)",
                (card_id, rating, now),
            )
            connection.execute(
                """
                UPDATE flashcards
                SET due_at = ?, interval_days = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_due_at, interval_days, now, card_id),
            )
        return self.get_card(card_id)

    def archive_card(self, card_id: int) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE flashcards SET archived_at = ?, updated_at = ? WHERE id = ?",
                (utc_now_iso(), utc_now_iso(), card_id),
            )

    def restore_card(self, card_id: int) -> None:
        with self.scope() as connection:
            connection.execute(
                "UPDATE flashcards SET archived_at = NULL, updated_at = ? WHERE id = ?",
                (utc_now_iso(), card_id),
            )

    def delete_card(self, card_id: int) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM flashcards WHERE id = ?", (card_id,))

    def review_count(self) -> int:
        with self.scope() as connection:
            row = connection.execute("SELECT COUNT(*) AS count FROM flashcard_reviews").fetchone()
        return int(row["count"] if row else 0)

    def reviews_by_day(self, days: int) -> dict[str, tuple[int, int]]:
        """Local day to (reviews, remembered) for the last `days` days."""
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT date(reviewed_at, 'localtime') AS day, COUNT(*) AS total,
                       SUM(CASE WHEN rating <> 'again' THEN 1 ELSE 0 END) AS remembered
                FROM flashcard_reviews
                WHERE date(reviewed_at, 'localtime') > date('now', 'localtime', ?)
                GROUP BY day
                """,
                (f"-{int(days)} days",),
            ).fetchall()
        return {row["day"]: (row["total"], row["remembered"]) for row in rows}

    def review_days(self, limit: int = 365) -> list[str]:
        with self.scope() as connection:
            rows = connection.execute(
                """
                SELECT date(reviewed_at, 'localtime') AS day
                FROM flashcard_reviews
                GROUP BY day
                ORDER BY day DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [row["day"] for row in rows]
