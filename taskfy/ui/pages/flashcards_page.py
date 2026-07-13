from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.models.entities import Flashcard
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon


class FlashcardsPage(QWidget):
    data_changed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(150)
        self._debounce.timeout.connect(self.refresh)
        self.editing_card_id: int | None = None
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Flashcards")
        title.setObjectName("PageTitle")
        root.addWidget(title)
        self.notice = InlineNotice()
        root.addWidget(self.notice)

        top = QHBoxLayout()
        deck_box = QFrame()
        deck_box.setObjectName("Card")
        apply_cartoon_shadow(deck_box, offset=4)
        deck_layout = QVBoxLayout(deck_box)
        deck_layout.addWidget(QLabel("Baralhos"))
        self.deck_manage_combo = QComboBox()
        self.deck_manage_combo.currentIndexChanged.connect(lambda _index: self.fill_selected_deck())
        self.deck_name = QLineEdit()
        self.deck_name.setPlaceholderText("Ex.: Biologia")
        self.deck_description = QLineEdit()
        self.deck_description.setPlaceholderText("Descricao opcional")
        add_deck = QPushButton("Criar baralho")
        add_deck.setProperty("buttonRole", "create")
        add_deck.setIcon(icon("check"))
        add_deck.clicked.connect(self.create_deck)
        save_deck = QPushButton("Salvar edicao")
        save_deck.setProperty("buttonRole", "edit")
        save_deck.setIcon(icon("edit"))
        save_deck.clicked.connect(self.update_deck)
        delete_deck = QPushButton("Excluir baralho")
        delete_deck.setProperty("buttonRole", "danger")
        delete_deck.setIcon(icon("delete"))
        delete_deck.clicked.connect(self.confirm_delete_deck)
        deck_actions = QHBoxLayout()
        deck_actions.addWidget(add_deck)
        deck_actions.addWidget(save_deck)
        deck_actions.addWidget(delete_deck)
        deck_layout.addWidget(self.deck_manage_combo)
        deck_layout.addWidget(self.deck_name)
        deck_layout.addWidget(self.deck_description)
        deck_layout.addLayout(deck_actions)
        top.addWidget(deck_box, 1)

        card_box = QFrame()
        card_box.setObjectName("Card")
        apply_cartoon_shadow(card_box, offset=4)
        card_layout = QVBoxLayout(card_box)
        card_layout.addWidget(QLabel("Novo flashcard"))
        self.deck_combo = QComboBox()
        self.front_input = QTextEdit()
        self.front_input.setFixedHeight(72)
        self.front_input.setPlaceholderText("Frente / pergunta")
        self.back_input = QTextEdit()
        self.back_input.setFixedHeight(72)
        self.back_input.setPlaceholderText("Verso / resposta")
        self.card_submit = QPushButton("Criar flashcard")
        self.card_submit.setObjectName("PrimaryButton")
        self.card_submit.setIcon(icon("check"))
        self.card_submit.clicked.connect(self.save_card)
        cancel_card_edit = QPushButton("Cancelar edicao")
        cancel_card_edit.setProperty("buttonRole", "toolbar")
        cancel_card_edit.clicked.connect(self.cancel_card_edit)
        card_actions = QHBoxLayout()
        card_actions.addWidget(self.card_submit)
        card_actions.addWidget(cancel_card_edit)
        card_layout.addWidget(self.deck_combo)
        card_layout.addWidget(self.front_input)
        card_layout.addWidget(self.back_input)
        card_layout.addLayout(card_actions)
        top.addWidget(card_box, 1)
        root.addLayout(top)

        filters = QHBoxLayout()
        self.review_deck_filter = QComboBox()
        self.review_deck_filter.currentIndexChanged.connect(lambda _index: self.refresh_cards())
        self.due_only = QCheckBox("Somente revisao pendente")
        self.due_only.setChecked(True)
        self.due_only.stateChanged.connect(lambda _state: self.refresh_cards())
        filters.addWidget(self.review_deck_filter)
        filters.addWidget(self.due_only)
        filters.addStretch(1)
        root.addLayout(filters)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.content = QWidget()
        self.card_layout = QVBoxLayout(self.content)
        self.card_layout.setSpacing(10)
        self.scroll.setWidget(self.content)
        root.addWidget(self.scroll, 1)

    def refresh(self) -> None:
        decks = self.services.flashcard_service.list_decks()
        current_deck = self.deck_combo.currentData()
        current_filter = self.review_deck_filter.currentData()
        current_manage = self.deck_manage_combo.currentData()
        for combo in (self.deck_combo, self.review_deck_filter, self.deck_manage_combo):
            combo.blockSignals(True)
            combo.clear()
        self.deck_manage_combo.addItem("Selecione para editar", None)
        self.review_deck_filter.addItem("Todos os baralhos", None)
        for deck in decks:
            label = f"{deck.name} ({deck.due_count}/{deck.card_count})"
            self.deck_combo.addItem(label, deck.id)
            self.review_deck_filter.addItem(label, deck.id)
            self.deck_manage_combo.addItem(deck.name, deck.id)
        self._restore_combo(self.deck_combo, current_deck)
        self._restore_combo(self.review_deck_filter, current_filter)
        self._restore_combo(self.deck_manage_combo, current_manage)
        for combo in (self.deck_combo, self.review_deck_filter, self.deck_manage_combo):
            combo.blockSignals(False)
        self.refresh_cards()

    def refresh_cards(self) -> None:
        self._clear_cards()
        cards = self.services.flashcard_service.list_cards(
            self.review_deck_filter.currentData(),
            due_only=self.due_only.isChecked(),
        )
        if not cards:
            empty = EmptyState(
                "Nenhum flashcard para revisar",
                "Crie um baralho e adicione cartoes para comecar.",
                "",
            )
            self.card_layout.addWidget(empty)
            self.card_layout.addStretch(1)
            return
        for card in cards:
            self.card_layout.addWidget(self._card_row(card))
        self.card_layout.addStretch(1)

    def _card_row(self, card: Flashcard) -> QFrame:
        row = QFrame()
        row.setObjectName("TaskCard")
        apply_cartoon_shadow(row, offset=3)
        layout = QVBoxLayout(row)
        layout.setContentsMargins(12, 10, 12, 10)
        front = QLabel(card.front)
        front.setObjectName("TaskTitle")
        front.setWordWrap(True)
        back = QLabel(card.back)
        back.setObjectName("Muted")
        back.setWordWrap(True)
        back.setVisible(False)
        meta = QLabel(f"{card.deck_name or 'Baralho'} | proxima: {card.due_at or 'agora'}")
        meta.setObjectName("Muted")
        actions = QHBoxLayout()
        show = QPushButton("Mostrar resposta")
        show.clicked.connect(lambda checked=False, label=back: label.setVisible(True))
        edit = QPushButton("Editar")
        edit.setIcon(icon("edit"))
        edit.clicked.connect(lambda checked=False, item=card: self.edit_card(item))
        again = QPushButton("Errei")
        hard = QPushButton("Dificil")
        good = QPushButton("Bom")
        easy = QPushButton("Facil")
        again.clicked.connect(lambda checked=False, card_id=card.id: self.review(card_id, "again"))
        hard.clicked.connect(lambda checked=False, card_id=card.id: self.review(card_id, "hard"))
        good.clicked.connect(lambda checked=False, card_id=card.id: self.review(card_id, "good"))
        easy.clicked.connect(lambda checked=False, card_id=card.id: self.review(card_id, "easy"))
        archive = QPushButton("Arquivar")
        archive.setProperty("buttonRole", "danger")
        archive.clicked.connect(lambda checked=False, card_id=card.id: self.archive_card(card_id))
        delete = QPushButton("Excluir")
        delete.setProperty("buttonRole", "danger")
        delete.setIcon(icon("delete"))
        delete.clicked.connect(lambda checked=False, card_id=card.id: self.confirm_delete_card(card_id))
        for button in (show, edit, again, hard, good, easy, archive, delete):
            actions.addWidget(button)
        layout.addWidget(front)
        layout.addWidget(back)
        layout.addWidget(meta)
        layout.addLayout(actions)
        return row

    def create_deck(self) -> None:
        try:
            deck = self.services.flashcard_service.create_deck(
                self.deck_name.text(), self.deck_description.text()
            )
            self.deck_name.clear()
            self.deck_description.clear()
            self.notice.show_message(f"Baralho criado: {deck.name}")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def update_deck(self) -> None:
        deck_id = self.deck_manage_combo.currentData()
        if not deck_id:
            self.notice.show_message("Selecione um baralho para editar.")
            return
        try:
            deck = self.services.flashcard_service.update_deck(
                deck_id,
                self.deck_name.text(),
                self.deck_description.text(),
            )
            self.notice.show_message(f"Baralho atualizado: {deck.name}")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def confirm_delete_deck(self) -> None:
        deck_id = self.deck_manage_combo.currentData()
        if not deck_id:
            self.notice.show_message("Selecione um baralho para excluir.")
            return
        name = self.deck_manage_combo.currentText()
        dialog = ConfirmDialog(
            "Excluir baralho",
            f"{name}\n\nOs flashcards deste baralho tambem serao excluidos.",
            confirm_text="Excluir baralho",
            destructive=True,
            parent=self,
        )
        overlay = ModalOverlay(dialog, self._overlay_parent())
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: self.delete_deck(deck_id, overlay))
        overlay.show()

    def delete_deck(self, deck_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        try:
            self.services.flashcard_service.delete_deck(deck_id)
            self.deck_name.clear()
            self.deck_description.clear()
            self.notice.show_message("Baralho excluido.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def fill_selected_deck(self) -> None:
        deck_id = self.deck_manage_combo.currentData()
        if not deck_id:
            return
        for deck in self.services.flashcard_service.list_decks():
            if deck.id == deck_id:
                self.deck_name.setText(deck.name)
                self.deck_description.setText(deck.description)
                return

    def save_card(self) -> None:
        if self.editing_card_id:
            self.update_card()
        else:
            self.create_card()

    def create_card(self) -> None:
        deck_id = self.deck_combo.currentData()
        if not deck_id:
            self.notice.show_message("Crie ou selecione um baralho.")
            return
        try:
            self.services.flashcard_service.create_card(
                deck_id,
                self.front_input.toPlainText(),
                self.back_input.toPlainText(),
            )
            self.front_input.clear()
            self.back_input.clear()
            self.notice.show_message("Flashcard criado.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def edit_card(self, card: Flashcard) -> None:
        self.editing_card_id = card.id
        self._restore_combo(self.deck_combo, card.deck_id)
        self.front_input.setPlainText(card.front)
        self.back_input.setPlainText(card.back)
        self.card_submit.setText("Salvar flashcard")
        self.notice.show_message("Editando flashcard selecionado.")

    def update_card(self) -> None:
        deck_id = self.deck_combo.currentData()
        if not self.editing_card_id or not deck_id:
            self.cancel_card_edit()
            return
        try:
            self.services.flashcard_service.update_card(
                self.editing_card_id,
                deck_id,
                self.front_input.toPlainText(),
                self.back_input.toPlainText(),
            )
            self.cancel_card_edit(clear_notice=False)
            self.notice.show_message("Flashcard atualizado.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def cancel_card_edit(self, *, clear_notice: bool = True) -> None:
        self.editing_card_id = None
        self.front_input.clear()
        self.back_input.clear()
        self.card_submit.setText("Criar flashcard")
        if clear_notice:
            self.notice.show_message("Edicao cancelada.")

    def review(self, card_id: int, rating: str) -> None:
        self.services.flashcard_service.review_card(card_id, rating)
        self.notice.show_message("Revisao registrada.")
        self.data_changed.emit()
        self.refresh()

    def archive_card(self, card_id: int) -> None:
        self.services.flashcard_service.archive_card(card_id)
        self.notice.show_message("Flashcard arquivado.")
        self.data_changed.emit()
        self.refresh()

    def confirm_delete_card(self, card_id: int) -> None:
        dialog = ConfirmDialog(
            "Excluir flashcard",
            "Esta acao remove o flashcard permanentemente.",
            confirm_text="Excluir flashcard",
            destructive=True,
            parent=self,
        )
        overlay = ModalOverlay(dialog, self._overlay_parent())
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(lambda: self.delete_card(card_id, overlay))
        overlay.show()

    def delete_card(self, card_id: int, overlay: ModalOverlay) -> None:
        overlay.close()
        try:
            self.services.flashcard_service.delete_card(card_id)
            if self.editing_card_id == card_id:
                self.cancel_card_edit(clear_notice=False)
            self.notice.show_message("Flashcard excluido.")
            self.data_changed.emit()
            self.refresh()
        except TaskfyError as exc:
            self.notice.show_message(str(exc))

    def _restore_combo(self, combo: QComboBox, value: object) -> None:
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return

    def _clear_cards(self) -> None:
        while self.card_layout.count():
            item = self.card_layout.takeAt(0)
            if widget := item.widget():
                widget.deleteLater()

    def _overlay_parent(self) -> QWidget:
        window = self.window()
        if hasattr(window, "centralWidget") and window.centralWidget():
            return window.centralWidget()
        return self
