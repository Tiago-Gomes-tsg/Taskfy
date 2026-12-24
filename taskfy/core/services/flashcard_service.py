from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

from taskfy.core.errors import NotFoundError, ValidationError, unique_name
from taskfy.core.models.entities import Flashcard, FlashcardDeck
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.flashcard_repository import FlashcardRepository
from taskfy.core.time_utils import last_days, local_today, utc_now_iso

MAX_INTERVAL_DAYS = 365


class FlashcardService:
    def __init__(self, flashcards: FlashcardRepository, activity: ActivityRepository):
        self.flashcards = flashcards
        self.activity = activity

    def create_deck(self, name: str, description: str = "") -> FlashcardDeck:
        name = name.strip()
        if not name:
            raise ValidationError("Informe o nome do baralho.")
        with unique_name("um baralho"):
            deck = self.flashcards.create_deck(name, description.strip())
        self.activity.record("flashcard_deck_created", "flashcard_deck", deck.id, deck.name)
        return deck

    def get_or_create_deck(self, name: str, description: str = "") -> FlashcardDeck:
        name = name.strip()
        if not name:
            raise ValidationError("Informe o nome do baralho.")
        deck = self.flashcards.get_deck_by_name(name)
        if deck:
            return deck
        return self.create_deck(name, description)

    def list_decks(self) -> list[FlashcardDeck]:
        return self.flashcards.list_decks()

    def update_deck(self, deck_id: int, name: str, description: str = "") -> FlashcardDeck:
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho não encontrado.")
        name = name.strip()
        if not name:
            raise ValidationError("Informe o nome do baralho.")
        with unique_name("um baralho"):
            deck = self.flashcards.update_deck(deck_id, name, description.strip())
        if not deck:
            raise NotFoundError("Baralho não encontrado.")
        self.activity.record("flashcard_deck_updated", "flashcard_deck", deck.id, deck.name)
        return deck

    def delete_deck(self, deck_id: int) -> None:
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho não encontrado.")
        self.flashcards.delete_deck(deck_id)
        self.activity.record("flashcard_deck_deleted", "flashcard_deck", deck_id)

    def create_card(self, deck_id: int, front: str, back: str) -> Flashcard:
        front = front.strip()
        back = back.strip()
        if not front or not back:
            raise ValidationError("Informe frente e verso do flashcard.")
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho não encontrado.")
        card = self.flashcards.create_card(deck_id, front, back)
        self.activity.record("flashcard_created", "flashcard", card.id, card.front)
        return card

    def get_card(self, card_id: int) -> Flashcard:
        card = self.flashcards.get_card(card_id)
        if not card:
            raise NotFoundError("Flashcard não encontrado.")
        return card

    def list_cards(
        self,
        deck_id: int | None = None,
        *,
        due_only: bool = False,
        archived: bool = False,
        search: str = "",
    ) -> list[Flashcard]:
        return self.flashcards.list_cards(deck_id, due_only=due_only, archived=archived, search=search.strip())

    def import_cards(self, deck_name: str, cards: list[tuple[str, str]]) -> tuple[FlashcardDeck, int]:
        """Add cards to a deck, creating it when needed. Cards it already has are skipped."""
        deck = self.get_or_create_deck(deck_name)
        known = {(card.front, card.back) for card in self.list_cards(deck.id)}
        known |= {(card.front, card.back) for card in self.list_cards(deck.id, archived=True)}
        new = [pair for pair in dict.fromkeys(cards) if pair not in known]
        self.flashcards.create_cards(deck.id, new)
        self.activity.record("flashcards_imported", "flashcard_deck", deck.id, str(len(new)))
        return deck, len(new)

    def review_summary(self) -> dict:
        """What the study page shows: reviews today, remembered share in 30 days, and reviews per day."""
        by_day = self.flashcards.reviews_by_day(30)
        total = sum(reviews for reviews, _remembered in by_day.values())
        remembered = sum(remembered for _reviews, remembered in by_day.values())
        return {
            "today": by_day.get(local_today().isoformat(), (0, 0))[0],
            "remembered_percent": round(100 * remembered / total) if total else None,
            "by_day": [(day, by_day.get(day.isoformat(), (0, 0))[0]) for day in last_days(14)],
        }

    def update_card(self, card_id: int, deck_id: int, front: str, back: str) -> Flashcard:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard não encontrado.")
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho não encontrado.")
        front = front.strip()
        back = back.strip()
        if not front or not back:
            raise ValidationError("Informe frente e verso do flashcard.")
        card = self.flashcards.update_card(card_id, deck_id, front, back)
        if not card:
            raise NotFoundError("Flashcard não encontrado.")
        self.activity.record("flashcard_updated", "flashcard", card.id, card.front)
        return card

    def review_card(self, card_id: int, rating: str) -> Flashcard:
        card = self.flashcards.get_card(card_id)
        if not card:
            raise NotFoundError("Flashcard não encontrado.")
        interval = self.next_interval(card.interval_days, rating)
        next_due = self._due_after(interval)
        updated = self.flashcards.review_card(card_id, rating, next_due, interval)
        assert updated is not None
        self.activity.record("flashcard_reviewed", "flashcard", card_id, rating)
        return updated

    def archive_card(self, card_id: int) -> None:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard não encontrado.")
        self.flashcards.archive_card(card_id)
        self.activity.record("flashcard_archived", "flashcard", card_id)

    def restore_card(self, card_id: int) -> None:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard não encontrado.")
        self.flashcards.restore_card(card_id)
        self.activity.record("flashcard_restored", "flashcard", card_id)

    def delete_card(self, card_id: int) -> None:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard não encontrado.")
        self.flashcards.delete_card(card_id)
        self.activity.record("flashcard_deleted", "flashcard", card_id)

    def _due_after(self, days: int) -> str:
        """The card is due from the start of that day, not from the hour of this review."""
        if not days:
            return utc_now_iso()
        midnight = datetime.combine(local_today() + timedelta(days=days), time()).astimezone()
        return midnight.astimezone(UTC).isoformat(timespec="seconds")

    def next_interval(self, current: int, rating: str) -> int:
        if rating == "again":
            return 0
        if rating == "hard":
            return max(1, current)
        if rating == "good":
            return min(MAX_INTERVAL_DAYS, max(1, current * 2))
        if rating == "easy":
            return min(MAX_INTERVAL_DAYS, max(3, current * 3))
        raise ValidationError("Revisão inválida.")
