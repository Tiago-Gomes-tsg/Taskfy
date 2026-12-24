from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QLineEdit, QProgressBar, QPushButton, QVBoxLayout, QWidget

from taskfy.core.models.entities import Flashcard
from taskfy.core.study import StudyRound, choices_for, same_answer
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    label,
    row,
    scroll_column,
)

RATINGS = (("Errei", "again"), ("Difícil", "hard"), ("Bom", "good"), ("Fácil", "easy"))
MODES = {
    "review": "Revisão",
    "choice": "Múltipla escolha",
    "typing": "Escrever a resposta",
}


class ChoiceButton(QPushButton):
    """An answer of the multiple choice. Unlike a plain button, long text takes more lines."""

    def __init__(self, number: int, text: str):
        super().__init__()
        self.answer = text
        self.setObjectName("ChoiceButton")
        self.setAccessibleName(text)
        self.caption = label(f"{number}.  {' '.join(text.split())}", "")
        self.caption.setParent(self)
        self.caption.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def _caption_height(self) -> int:
        return self.caption.heightForWidth(max(80, self.width() - 32))

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(200, max(44, self._caption_height() + 22))

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        height = self._caption_height()
        # The bottom border is thicker than the top one.
        self.caption.setGeometry(16, (self.height() - height) // 2 - 1, self.width() - 32, height)
        self.updateGeometry()


class StudySession(QWidget):
    """One round of cards. Only the review mode changes when a card is seen again."""

    closed = Signal()
    reviewed = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.flashcard_service
        self.mode = "review"
        self.title = ""
        self.round = StudyRound([])
        self.pool: list[Flashcard] = []
        self.revealed = False
        self.remembered = False
        self.choices: list[ChoiceButton] = []
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._build()
        self._shortcut(("Space", "Return", "Enter"), self._advance)
        self._shortcut(("Esc",), self.closed.emit)
        for number in range(1, 5):
            self._shortcut((str(number),), lambda index=number - 1: self._pick(index))

    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        self.heading = ElidedLabel("", "PageTitle")
        header = row(self.heading, button("Sair", self.closed.emit, "close", tooltip="Sair da rodada (Esc)"))
        header.setStretch(0, 1)
        root.addLayout(header)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Progresso da rodada")
        self.counter = label("", wrap=False)
        status = row(self.progress, self.counter, spacing=12)
        status.setStretch(0, 1)
        root.addLayout(status)

        self.deck = label("", wrap=False)
        self.question = label("", "StudyQuestion")
        self.answer = label("", "StudyAnswer")
        self.verdict = label("", "SectionTitle")
        self.input = QLineEdit()
        self.input.setPlaceholderText("Escreva a resposta e tecle Enter")
        self.input.setAccessibleName("Sua resposta")
        self.input.setFixedWidth(460)
        self.options = QVBoxLayout()
        self.options.setSpacing(8)
        scroll, content = scroll_column()
        content.setSpacing(16)
        content.addWidget(self.deck)
        content.addStretch(1)
        for widget in (self.question, self.answer, self.verdict):
            content.addWidget(widget)
        content.addWidget(self.input)
        content.setAlignment(self.input, Qt.AlignmentFlag.AlignHCenter)
        content.addLayout(self.options)
        content.addStretch(1)
        for widget in (self.deck, self.question, self.answer, self.verdict):
            widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
        panel, layout = card("")
        layout.addWidget(scroll, 1)
        root.addWidget(panel, 1)
        self.controls = row()
        root.addLayout(self.controls)
        self.hint = label("", wrap=False)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.hint)

    def _shortcut(self, keys: tuple[str, ...], callback: Callable[[], object]) -> None:
        shortcut = QShortcut(self)
        shortcut.setKeys([QKeySequence(key) for key in keys])
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(callback)

    def start(self, mode: str, title: str, cards: list[Flashcard], pool: list[Flashcard]) -> None:
        """`pool` is where the wrong answers of the multiple choice come from."""
        self.mode, self.title, self.pool = mode, title, pool
        self.round = StudyRound(cards)
        self.heading.setText(f"{MODES[mode]}: {title}")
        self._show_card()

    def _show_card(self) -> None:
        self.revealed = False
        item = self.round.card
        self.progress.setRange(0, max(1, self.round.total))
        self.progress.setValue(self.round.done)
        self.counter.setText(f"{self.round.done} de {self.round.total}")
        self.answer.hide()
        self.verdict.hide()
        self.choices = []
        clear_layout(self.options)
        clear_layout(self.controls)
        self.input.setVisible(item is not None and self.mode == "typing")
        if item is None:
            self._show_result()
            return
        again = "  ·  de novo" if item.id in {card.id for card in self.round.missed} else ""
        self.deck.setText(f"{item.deck_name}{again}")
        self.question.setText(item.front)
        self.answer.setText(item.back)
        if self.mode == "review":
            self._set_controls(button("Mostrar resposta", self._advance, primary=True))
            self.hint.setText("Espaço mostra a resposta")
        elif self.mode == "choice":
            for index, text in enumerate(choices_for(item, self.pool)):
                self._add_choice(index, text)
            self.hint.setText(f"Teclas 1 a {len(self.choices)} escolhem")
        else:
            self.input.setReadOnly(False)
            self.input.clear()
            self._set_controls(
                button("Conferir", self._advance, primary=True), button("Não sei", self._reveal_typing)
            )
            self.hint.setText("Acentos, maiúsculas e pontuação não contam")
        (self.input if self.mode == "typing" else self).setFocus()

    def _add_choice(self, index: int, text: str) -> None:
        choice = ChoiceButton(index + 1, text)
        choice.clicked.connect(lambda _checked=False: self._pick(index))
        self.options.addWidget(choice)
        self.choices.append(choice)

    def _set_controls(self, *buttons: QPushButton) -> None:
        clear_layout(self.controls)
        self.controls.addStretch(1)
        for item in buttons:
            self.controls.addWidget(item)
        self.controls.addStretch(1)

    def _advance(self) -> None:
        """Space and Enter: show, check or continue, whichever comes next."""
        item = self.round.card
        if item is None:
            self.closed.emit()
        elif self.revealed:
            if self.mode != "review":
                self._answered(self.remembered)
        elif self.mode == "review":
            self._reveal_review(item)
        elif self.mode == "typing" and self.input.text().strip():
            self._reveal_typing()

    def _reveal_review(self, item: Flashcard) -> None:
        self.revealed = True
        self.answer.show()
        buttons = []
        for number, (text, rating) in enumerate(RATINGS, start=1):
            days = self.service.next_interval(item.interval_days, rating)
            when = "ainda hoje" if not days else "1 dia" if days == 1 else f"{days} dias"
            rate = button(f"{text}  ·  {when}", lambda value=rating: self._rate(value), danger=rating == "again")
            rate.setToolTip(f"Tecla {number}")
            buttons.append(rate)
        self._set_controls(*buttons)
        self.hint.setText("Como foi? Teclas 1 a 4. O tempo é quando o cartão volta.")
        self.setFocus()

    def _rate(self, rating: str) -> None:
        self.service.review_card(self.round.card.id, rating)
        # Repeated cards must offer the interval they have now.
        self.round.queue[0] = self.service.get_card(self.round.card.id)
        self.reviewed.emit()
        self._answered(rating != "again")

    def _pick(self, index: int) -> None:
        if self.mode == "review" and self.revealed and self.round.card and index < len(RATINGS):
            self._rate(RATINGS[index][1])
        elif self.mode == "choice" and not self.revealed and index < len(self.choices):
            expected = self.round.card.back
            chosen = self.choices[index].answer
            for choice in self.choices:
                text = choice.answer
                choice.setEnabled(False)
                choice.setProperty("result", "right" if text == expected else "wrong" if text == chosen else "")
                choice.style().polish(choice)
            self._judge(chosen == expected)

    def _reveal_typing(self) -> None:
        self.input.setReadOnly(True)
        self.answer.show()
        right = same_answer(self.input.text(), self.round.card.back)
        self._judge(right)
        if not right and self.input.text().strip():
            self._set_controls(
                button("Continuar", self._advance, primary=True),
                button("Minha resposta também vale", lambda: self._answered(True), "check"),
            )

    def _judge(self, right: bool) -> None:
        self.revealed = True
        self.remembered = right
        self.verdict.setText("Certo!" if right else "Não foi dessa vez. Este cartão volta no fim.")
        self.verdict.show()
        self._set_controls(button("Continuar", self._advance, primary=True))
        self.hint.setText("Espaço ou Enter continua")
        self.setFocus()

    def _answered(self, remembered: bool) -> None:
        self.round.answer(remembered)
        self._show_card()

    def _show_result(self) -> None:
        self.deck.setText("")
        self.question.setText("Rodada terminada")
        self.answer.setText(f"Você acertou {self.round.right_first_time} de {self.round.total} de primeira.")
        self.answer.show()
        missed = list(self.round.missed)
        if missed:
            self.verdict.setText("Para rever: " + ", ".join(card.front for card in missed[:5]))
            self.verdict.show()
        self._set_controls(
            button("Voltar", self.closed.emit, primary=True),
            *(
                [button("Treinar os que errei", lambda: self.start("typing", self.title, missed, self.pool), "restore")]
                if missed
                else []
            ),
        )
        self.hint.setText("")
        self.setFocus()
