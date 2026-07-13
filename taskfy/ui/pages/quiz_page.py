from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.models.entities import Flashcard
from taskfy.ui.components.inline_notice import InlineNotice
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon


class QuizPage(QWidget):
    data_changed = None

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.cards: list[Flashcard] = []
        self.index = 0
        self.showing_answer = False
        self._build()

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        title = QLabel("Quizzes")
        title.setObjectName("PageTitle")
        root.addWidget(title)

        controls = QHBoxLayout()
        self.deck_filter = QComboBox()
        self.deck_filter.currentIndexChanged.connect(lambda _index: self.start_quiz())
        self.due_filter = QComboBox()
        self.due_filter.addItem("Somente revisoes pendentes", True)
        self.due_filter.addItem("Todos os flashcards", False)
        self.due_filter.currentIndexChanged.connect(lambda _index: self.start_quiz())
        reload_button = QPushButton("Reiniciar")
        reload_button.setProperty("buttonRole", "toolbar")
        reload_button.setIcon(icon("check"))
        reload_button.clicked.connect(self.start_quiz)
        controls.addWidget(self.deck_filter, 1)
        controls.addWidget(self.due_filter)
        controls.addWidget(reload_button)
        root.addLayout(controls)

        self.notice = InlineNotice()
        root.addWidget(self.notice)

        self.card = QFrame()
        self.card.setObjectName("Card")
        apply_cartoon_shadow(self.card, offset=5)
        card_layout = QVBoxLayout(self.card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)
        self.counter = QLabel()
        self.counter.setObjectName("Muted")
        self.prompt = QLabel()
        self.prompt.setObjectName("TaskTitle")
        self.prompt.setWordWrap(True)
        self.answer = QLabel()
        self.answer.setObjectName("Muted")
        self.answer.setWordWrap(True)
        card_layout.addWidget(self.counter)
        card_layout.addWidget(self.prompt, 2)
        card_layout.addWidget(self.answer, 2)
        root.addWidget(self.card, 1)

        actions = QHBoxLayout()
        self.show_answer = QPushButton("Mostrar resposta")
        self.show_answer.setObjectName("PrimaryButton")
        self.show_answer.clicked.connect(self.reveal_answer)
        self.wrong_button = QPushButton("Errei")
        self.wrong_button.setProperty("buttonRole", "danger")
        self.wrong_button.clicked.connect(lambda: self.answer_card("again"))
        self.right_button = QPushButton("Acertei")
        self.right_button.setProperty("buttonRole", "create")
        self.right_button.clicked.connect(lambda: self.answer_card("good"))
        for button in (self.show_answer, self.wrong_button, self.right_button):
            actions.addWidget(button)
        root.addLayout(actions)

    def refresh(self) -> None:
        current = self.deck_filter.currentData()
        self.deck_filter.blockSignals(True)
        self.deck_filter.clear()
        self.deck_filter.addItem("Todos os baralhos", None)
        for deck in self.services.flashcard_service.list_decks():
            self.deck_filter.addItem(f"{deck.name} ({deck.due_count}/{deck.card_count})", deck.id)
        if current is not None:
            index = self.deck_filter.findData(current)
            if index >= 0:
                self.deck_filter.setCurrentIndex(index)
        self.deck_filter.blockSignals(False)
        self.start_quiz()

    def start_quiz(self) -> None:
        deck_id = self.deck_filter.currentData()
        due_only = bool(self.due_filter.currentData())
        self.cards = self.services.flashcard_service.list_cards(deck_id, due_only=due_only)
        self.index = 0
        self.showing_answer = False
        self._render()

    def reveal_answer(self) -> None:
        self.showing_answer = True
        self._render()

    def answer_card(self, rating: str) -> None:
        if not self.cards:
            return
        if not self.showing_answer:
            self.reveal_answer()
            return
        card = self.cards[self.index]
        self.services.flashcard_service.review_card(card.id, rating)
        self.notice.show_message("Resposta registrada.")
        self.index += 1
        self.showing_answer = False
        self._render()

    def _render(self) -> None:
        if not self.cards or self.index >= len(self.cards):
            self.counter.setText("")
            self.prompt.setText("Nenhum flashcard para o quiz")
            self.answer.setText("Crie flashcards ou altere o filtro para todos os cartões.")
            self.show_answer.setEnabled(False)
            self.wrong_button.setEnabled(False)
            self.right_button.setEnabled(False)
            return
        card = self.cards[self.index]
        self.counter.setText(f"{self.index + 1}/{len(self.cards)} | {card.deck_name or 'Baralho'}")
        self.prompt.setText(card.front)
        self.answer.setText(card.back if self.showing_answer else "Resposta oculta")
        self.show_answer.setEnabled(not self.showing_answer)
        self.wrong_button.setEnabled(self.showing_answer)
        self.right_button.setEnabled(self.showing_answer)
