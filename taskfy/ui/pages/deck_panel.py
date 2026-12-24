from __future__ import annotations

from PySide6.QtCore import QPoint, QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QLineEdit, QMenu, QVBoxLayout, QWidget

from taskfy.core.models.entities import Flashcard, FlashcardDeck
from taskfy.core.time_utils import format_day, local_day, parse_iso, utc_now
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    confirm,
    label,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.icons.icon_loader import icon

MAX_ROWS = 60


def show_menu(source: QWidget, anchor: QWidget, entries) -> None:
    menu = QMenu(source)
    menu.aboutToHide.connect(menu.deleteLater)
    for text, icon_name, callback in entries:
        menu.addAction(icon(icon_name), text).triggered.connect(lambda _checked=False, run=callback: run())
    menu.popup(anchor.mapToGlobal(QPoint(0, anchor.height())))


class DeckPanel(QWidget):
    """The cards of one deck, or of all of them: search, create, edit and archive."""

    closed = Signal()
    changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.flashcard_service
        self.deck: FlashcardDeck | None = None
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(200)
        self._debounce.timeout.connect(self.refresh)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.title = ElidedLabel("", "PageTitle")
        self.deck_buttons = [
            button("Editar baralho", lambda: self.edit_deck(self.deck), "edit"),
            button("Excluir baralho", self.confirm_delete_deck, "delete", danger=True),
        ]
        header = row(
            button("", self.closed.emit, "left", tooltip="Voltar"),
            self.title,
            *self.deck_buttons,
            button("Novo cartão", lambda: self.edit_card(None), "plus", primary=True),
        )
        header.setStretch(1, 1)
        root.addLayout(header)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar nas perguntas e respostas")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda _text: self._debounce.start())
        self.archived = QCheckBox("Arquivados")
        self.archived.toggled.connect(lambda _checked: self.refresh())
        filters = row(self.search, self.archived, spacing=14)
        filters.setStretch(0, 1)
        root.addLayout(filters)
        self.count = label()
        root.addWidget(self.count)
        scroll, self.items = scroll_column()
        root.addWidget(scroll, 1)

    def open(self, deck: FlashcardDeck | None) -> None:
        self.deck = deck
        for field in (self.search, self.archived):
            field.blockSignals(True)
        self.search.clear()
        self.archived.setChecked(False)
        for field in (self.search, self.archived):
            field.blockSignals(False)
        self.refresh()

    def refresh(self) -> None:
        if self.deck:
            self.deck = next((deck for deck in self.service.list_decks() if deck.id == self.deck.id), None)
        self.title.setText(self.deck.name if self.deck else "Todos os cartões")
        for item in self.deck_buttons:
            item.setVisible(self.deck is not None)
        cards = self.service.list_cards(
            self.deck.id if self.deck else None, archived=self.archived.isChecked(), search=self.search.text()
        )
        shown = f"Mostrando {MAX_ROWS} de {len(cards)} cartões. Use a busca para achar os outros."
        self.count.setText(shown if len(cards) > MAX_ROWS else f"{len(cards)} cartões" if len(cards) != 1 else "1 cartão")
        self.count.setVisible(bool(cards))
        clear_layout(self.items)
        for card in cards[:MAX_ROWS]:
            self.items.addWidget(self._row(card))
        if not cards:
            self.items.addWidget(self._empty())
        self.items.addStretch(1)

    def _empty(self) -> EmptyState:
        if self.search.text().strip():
            return EmptyState("Nenhum cartão encontrado", "Mude a busca.")
        if self.archived.isChecked():
            return EmptyState("Nada arquivado", "Os cartões arquivados ficam aqui, fora das revisões.")
        empty = EmptyState("Nenhum cartão", "Crie um cartão com pergunta e resposta.", "Novo cartão")
        empty.action_requested.connect(lambda: self.edit_card(None))
        return empty

    def _row(self, card: Flashcard) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        due = parse_iso(card.due_at)
        when = "para revisar" if not due or due <= utc_now() else f"volta {format_day(local_day(card.due_at))}"
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(ElidedLabel(card.front, "TaskTitle"))
        texts.addWidget(ElidedLabel(card.back))
        texts.addWidget(ElidedLabel("arquivado" if card.archived_at else f"{card.deck_name}  ·  {when}", "Muted"))
        entries = [("Editar", "edit", lambda: self.edit_card(card))]
        if card.archived_at:
            entries.append(("Desarquivar", "restore", lambda: self.restore_card(card.id)))
        else:
            entries.append(("Arquivar", "archive", lambda: self.archive_card(card.id)))
        entries.append(("Excluir", "delete", lambda: self.confirm_delete_card(card)))
        more = button("", lambda: show_menu(self, more, entries), "more", tooltip="Mais ações")
        layout = row(texts, more)
        layout.setStretch(0, 1)
        layout.setContentsMargins(14, 9, 10, 10)
        frame.setLayout(layout)
        return frame

    def _changed(self, message: str) -> None:
        toast(self, message)
        self.refresh()
        self.changed.emit()

    def edit_deck(self, deck: FlashcardDeck | None) -> None:
        def save(values: dict) -> None:
            if deck:
                self.service.update_deck(deck.id, values["name"], values["description"])
            else:
                self.service.create_deck(values["name"], values["description"])
            self._changed("Baralho salvo.")

        open_form(
            self,
            "Editar baralho" if deck else "Novo baralho",
            [
                Field("name", "Nome", deck.name if deck else "", hint="Ex.: Biologia"),
                Field("description", "Descrição", deck.description if deck else "", hint="Opcional"),
            ],
            save,
        )

    def edit_card(self, card: Flashcard | None) -> None:
        # The first card should not require creating a deck first.
        decks = self.service.list_decks() or [self.service.get_or_create_deck("Geral")]

        def save(values: dict) -> None:
            fields = (values["deck"], values["front"], values["back"])
            if card:
                self.service.update_card(card.id, *fields)
            else:
                self.service.create_card(*fields)
            self._changed("Cartão salvo.")

        open_form(
            self,
            "Editar cartão" if card else "Novo cartão",
            [
                Field("front", "Pergunta", card.front if card else "", "text"),
                Field("back", "Resposta", card.back if card else "", "text"),
                Field(
                    "deck",
                    "Baralho",
                    card.deck_id if card else self.deck.id if self.deck else None,
                    "choice",
                    options=tuple((deck.name, deck.id) for deck in decks),
                ),
            ],
            save,
        )

    def archive_card(self, card_id: int) -> None:
        self.service.archive_card(card_id)
        self._changed("Cartão arquivado. Ele fica na opção Arquivados.")

    def restore_card(self, card_id: int) -> None:
        self.service.restore_card(card_id)
        self._changed("Cartão de volta às revisões.")

    def confirm_delete_card(self, card: Flashcard) -> None:
        def delete() -> None:
            self.service.delete_card(card.id)
            self._changed("Cartão excluído.")

        confirm(self, "Excluir cartão?", f"{card.front}\n\nEsta ação não pode ser desfeita.", "Excluir", delete)

    def confirm_delete_deck(self) -> None:
        deck = self.deck

        def delete() -> None:
            self.service.delete_deck(deck.id)
            toast(self, "Baralho excluído.")
            self.changed.emit()
            self.closed.emit()

        confirm(
            self,
            "Excluir baralho?",
            f"{deck.name}\n\nTodos os cartões dele, até os arquivados, também serão excluídos, sem volta.",
            "Excluir baralho",
            delete,
        )
