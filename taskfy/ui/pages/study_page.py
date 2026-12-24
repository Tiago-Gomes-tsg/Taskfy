from __future__ import annotations

import random
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QGridLayout, QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import FlashcardDeck
from taskfy.core.study import read_cards
from taskfy.ui.components.chart_widgets import DayBars
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.study_session import MODES, StudySession
from taskfy.ui.components.widgets import (
    PAGE_MARGINS,
    ElidedLabel,
    button,
    card,
    clear_layout,
    label,
    refills,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.pages.deck_panel import DeckPanel, show_menu
from taskfy.ui.utils.file_picker import pick_card_file

TRAINING_ROUND = 20


class StudyPage(QWidget):
    """Decks and reviews. Opens on the overview, and shows a deck or a round in the same place."""

    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.service = services.flashcard_service
        self.session = StudySession(services)
        self.session.closed.connect(self.show_overview)
        self.session.reviewed.connect(self.data_changed.emit)
        self.panel = DeckPanel(services)
        self.panel.closed.connect(self.show_overview)
        self.panel.changed.connect(self._deck_changed)
        self.stack = QStackedWidget()
        self.overview = self._build_overview()
        for widget in (self.overview, self.panel, self.session):
            self.stack.addWidget(widget)
        root = QVBoxLayout(self)
        root.setContentsMargins(*PAGE_MARGINS)
        root.addWidget(self.stack)

    def _build_overview(self) -> QWidget:
        overview = QWidget()
        root = QVBoxLayout(overview)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.review_button = button("Revisar agora", self.start_review, "play", primary=True)
        root.addLayout(
            row(
                label("Estudar", "PageTitle", wrap=False),
                1,
                button("Importar", self.import_cards, "upload", tooltip="Arquivo CSV ou TXT, também o do Anki"),
                button("Novo baralho", lambda: self.panel.edit_deck(None), "plus"),
                button("Novo cartão", self.create_card, "plus"),
                self.review_button,
            )
        )
        scroll, content = scroll_column()
        content.setSpacing(12)
        root.addWidget(scroll, 1)
        self.stats = {
            "due": StatCard("Para revisar"),
            "today": StatCard("Revisões hoje"),
            "streak": StatCard("Sequência"),
            "remembered": StatCard("Acertos em 30 dias"),
        }
        grid = QGridLayout()
        grid.setSpacing(12)
        for column, stat in enumerate(self.stats.values()):
            grid.addWidget(stat, 0, column)
            grid.setColumnStretch(column, 1)
        content.addLayout(grid)
        self.all_cards = button("Todos os cartões", lambda: self.open_deck(None), "search")
        content.addLayout(row(label("Baralhos", "SectionTitle", wrap=False), 1, self.all_cards))
        self.decks = QVBoxLayout()
        self.decks.setSpacing(8)
        content.addLayout(self.decks)
        self.chart = DayBars("Revisões por dia")
        self.chart_card = card("Revisões por dia", self.chart)[0]
        content.addWidget(self.chart_card)
        content.addStretch(1)
        return overview

    # Navigation

    def refresh(self) -> None:
        current = self.stack.currentWidget()
        if current is self.panel:
            self.panel.refresh()
        elif current is self.overview:
            self._refresh_overview()
        # A round in progress stays as it was left.

    def show_overview(self) -> None:
        self.stack.setCurrentWidget(self.overview)
        self._refresh_overview()

    def open_deck(self, deck: FlashcardDeck | None) -> None:
        self.panel.open(deck)
        self.stack.setCurrentWidget(self.panel)

    def start_review(self, deck: FlashcardDeck | None = None) -> None:
        """Review what is due. A review already in progress goes on, unless a deck was asked for."""
        session = self.session
        if deck is None and self.stack.currentWidget() is session and session.mode == "review" and session.round.card:
            session.setFocus()
            return
        cards = self.service.list_cards(deck.id if deck else None, due_only=True)
        if not cards:
            self.show_overview()
            toast(self, "Nada para revisar agora.")
            return
        self._start("review", deck, cards)

    def start_training(self, mode: str, deck: FlashcardDeck) -> None:
        cards = self.service.list_cards(deck.id)
        self._start(mode, deck, random.sample(cards, min(TRAINING_ROUND, len(cards))))

    def _start(self, mode: str, deck: FlashcardDeck | None, cards: list) -> None:
        self.stack.setCurrentWidget(self.session)
        pool = self.service.list_cards() if mode == "choice" else []
        self.session.start(mode, deck.name if deck else "todos os baralhos", cards, pool)

    def _deck_changed(self) -> None:
        self.data_changed.emit()
        if self.stack.currentWidget() is self.overview:
            self._refresh_overview()

    # Overview

    @refills(lambda self: self.decks)
    def _refresh_overview(self) -> None:
        decks = self.service.list_decks()
        summary = self.service.review_summary()
        due = sum(deck.due_count for deck in decks)
        streak = self.services.gamification_service.snapshot()["streaks"]["flashcards"]
        remembered = summary["remembered_percent"]
        self.stats["due"].set_values(str(due), "cartão" if due == 1 else "cartões")
        self.stats["today"].set_values(str(summary["today"]))
        self.stats["streak"].set_values(f"{streak} dia" if streak == 1 else f"{streak} dias", "revisando")
        self.stats["remembered"].set_values("–" if remembered is None else f"{remembered}%")
        self.review_button.setEnabled(due > 0)
        self.chart.set_rows([(f"{day:%d/%m}", count, str(count)) for day, count in summary["by_day"]])
        self.chart_card.setVisible(remembered is not None)
        self.all_cards.setVisible(bool(decks))
        clear_layout(self.decks)
        # What needs attention comes first.
        for deck in sorted(decks, key=lambda item: (-item.due_count, item.name.casefold())):
            self.decks.addWidget(self._deck_row(deck))
        if not decks:
            empty = EmptyState(
                "Comece com um cartão",
                "Escreva uma pergunta e a resposta. O Taskfy mostra o cartão de novo antes de você esquecer.",
                "Novo cartão",
            )
            empty.action_requested.connect(self.create_card)
            self.decks.addWidget(empty)

    def _deck_row(self, deck: FlashcardDeck) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        texts = QVBoxLayout()
        texts.setSpacing(1)
        texts.addWidget(ElidedLabel(deck.name, "TaskTitle"))
        details = [f"{deck.card_count} cartão" if deck.card_count == 1 else f"{deck.card_count} cartões"]
        if deck.due_count:
            details.append(f"{deck.due_count} para revisar")
        if deck.learned_count:
            details.append(f"{deck.learned_count} já aprendido(s)")
        texts.addWidget(ElidedLabel("  ·  ".join(details), "Muted"))
        items = [texts]
        if deck.due_count:
            items.append(button("Revisar", lambda: self.start_review(deck), "play"))
        if deck.card_count:
            train = button("Treinar", lambda: show_menu(self, train, self._training_entries(deck)), "check")
            train.setToolTip("Quiz com os cartões do baralho, sem mudar as datas de revisão")
            items.append(train)
        items.append(button("Ver cartões", lambda: self.open_deck(deck), "list"))
        layout = row(*items)
        layout.setStretch(0, 1)
        layout.setContentsMargins(14, 8, 10, 9)
        frame.setLayout(layout)
        return frame

    def _training_entries(self, deck: FlashcardDeck) -> list:
        entries = [(MODES["typing"], "edit", lambda: self.start_training("typing", deck))]
        # With a single card there is no wrong answer to offer.
        if sum(item.card_count for item in self.service.list_decks()) > 1:
            entries.insert(0, (MODES["choice"], "list", lambda: self.start_training("choice", deck)))
        return entries

    def create_card(self) -> None:
        self.panel.deck = None
        self.panel.edit_card(None)

    def import_cards(self) -> None:
        if path := pick_card_file(self):
            self.import_file(path)

    def import_file(self, path: Path) -> None:
        try:
            cards = read_cards(path)
        except TaskfyError as exc:
            toast(self, str(exc))
            return

        def save(values: dict) -> None:
            deck, added = self.service.import_cards(values["name"], cards)
            repeated = len(cards) - added
            toast(self, f"{added} cartões em {deck.name}." + (f" {repeated} repetido(s)." if repeated else ""))
            self._deck_changed()

        first = cards[0]
        open_form(
            self,
            f"Importar {len(cards)} cartões",
            [Field("name", "Baralho", path.stem, hint=f"Primeiro cartão: {first[0][:60]}")],
            save,
            "Importar",
        )
