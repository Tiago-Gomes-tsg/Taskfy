from __future__ import annotations

from datetime import timedelta

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.models.entities import Flashcard, FlashcardDeck
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.flashcard_repository import FlashcardRepository
from taskfy.core.time_utils import utc_now


class FlashcardService:
    def __init__(self, flashcards: FlashcardRepository, activity: ActivityRepository):
        self.flashcards = flashcards
        self.activity = activity

    def create_deck(self, name: str, description: str = "") -> FlashcardDeck:
        name = name.strip()
        if not name:
            raise ValidationError("Informe o nome do baralho.")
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
            raise NotFoundError("Baralho nao encontrado.")
        name = name.strip()
        if not name:
            raise ValidationError("Informe o nome do baralho.")
        deck = self.flashcards.update_deck(deck_id, name, description.strip())
        if not deck:
            raise NotFoundError("Baralho nao encontrado.")
        self.activity.record("flashcard_deck_updated", "flashcard_deck", deck.id, deck.name)
        return deck

    def delete_deck(self, deck_id: int) -> None:
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho nao encontrado.")
        self.flashcards.delete_deck(deck_id)
        self.activity.record("flashcard_deck_deleted", "flashcard_deck", deck_id)

    def create_card(self, deck_id: int, front: str, back: str) -> Flashcard:
        front = front.strip()
        back = back.strip()
        if not front or not back:
            raise ValidationError("Informe frente e verso do flashcard.")
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho nao encontrado.")
        card = self.flashcards.create_card(deck_id, front, back)
        self.activity.record("flashcard_created", "flashcard", card.id, card.front)
        return card

    def list_cards(self, deck_id: int | None = None, *, due_only: bool = False) -> list[Flashcard]:
        return self.flashcards.list_cards(deck_id, due_only=due_only)

    def update_card(self, card_id: int, deck_id: int, front: str, back: str) -> Flashcard:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard nao encontrado.")
        if not self.flashcards.get_deck(deck_id):
            raise NotFoundError("Baralho nao encontrado.")
        front = front.strip()
        back = back.strip()
        if not front or not back:
            raise ValidationError("Informe frente e verso do flashcard.")
        card = self.flashcards.update_card(card_id, deck_id, front, back)
        if not card:
            raise NotFoundError("Flashcard nao encontrado.")
        self.activity.record("flashcard_updated", "flashcard", card.id, card.front)
        return card

    def review_card(self, card_id: int, rating: str) -> Flashcard:
        card = self.flashcards.get_card(card_id)
        if not card:
            raise NotFoundError("Flashcard nao encontrado.")
        interval = self._next_interval(card.interval_days, rating)
        next_due = (utc_now() + timedelta(days=interval)).isoformat(timespec="seconds")
        updated = self.flashcards.review_card(card_id, rating, next_due, interval)
        assert updated is not None
        self.activity.record("flashcard_reviewed", "flashcard", card_id, rating)
        return updated

    def archive_card(self, card_id: int) -> None:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard nao encontrado.")
        self.flashcards.archive_card(card_id)
        self.activity.record("flashcard_archived", "flashcard", card_id)

    def delete_card(self, card_id: int) -> None:
        if not self.flashcards.get_card(card_id):
            raise NotFoundError("Flashcard nao encontrado.")
        self.flashcards.delete_card(card_id)
        self.activity.record("flashcard_deleted", "flashcard", card_id)

    def _next_interval(self, current: int, rating: str) -> int:
        if rating == "again":
            return 0
        if rating == "hard":
            return max(1, current)
        if rating == "good":
            return max(1, current * 2 or 1)
        if rating == "easy":
            return max(3, current * 3 or 3)
        raise ValidationError("Revisao invalida.")
