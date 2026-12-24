from __future__ import annotations

import os
from datetime import timedelta

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.study import StudyRound, choices_for, read_cards, same_answer
from taskfy.core.time_utils import local_today, to_local
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def service(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path)).flashcard_service


def fill(service, count: int = 4, name: str = "Capitais"):
    deck = service.get_or_create_deck(name)
    return deck, [service.create_card(deck.id, f"{name} pergunta {i}", f"{name} resposta {i}") for i in range(count)]


# Rules


def test_a_missed_card_comes_back_until_it_is_right(service):
    _deck, cards = fill(service, 3)
    round_ = StudyRound(cards)
    round_.answer(False)
    round_.answer(True)
    round_.answer(True)
    assert round_.card.id == cards[0].id
    round_.answer(False)
    round_.answer(True)
    assert round_.card is None
    assert (round_.right_first_time, round_.total) == (2, 3)
    assert [card.id for card in round_.missed] == [cards[0].id]


def test_cards_are_due_from_the_start_of_the_day(service):
    _deck, cards = fill(service, 1)
    due = to_local(service.review_card(cards[0].id, "good").due_at)
    assert due.date() == local_today() + timedelta(days=1)
    assert (due.hour, due.minute) == (0, 0)


def test_intervals_grow_and_have_a_limit(service):
    assert [service.next_interval(0, rating) for rating in ("again", "hard", "good", "easy")] == [0, 1, 1, 3]
    assert [service.next_interval(8, rating) for rating in ("again", "hard", "good", "easy")] == [0, 8, 16, 24]
    assert service.next_interval(300, "easy") == 365


def test_choices_have_the_answer_once_and_no_repeats(service):
    deck, cards = fill(service, 6)
    twin = service.create_card(deck.id, "outra", cards[0].back.upper())
    fill(service, 6, "Rios")
    choices = choices_for(cards[0], service.list_cards())
    assert len(choices) == len(set(choices)) == 4
    assert choices.count(cards[0].back) == 1
    assert twin.back not in choices
    assert all(text.startswith("Capitais") for text in choices)


def test_typed_answers_ignore_accents_and_punctuation():
    assert same_answer(" nao,  e o NÚCLEO", "Não, é o núcleo.")
    assert same_answer("2 + 2", "2 + 2")
    assert not same_answer("-5", "5")
    assert not same_answer("", "?")
    assert not same_answer("!", "?")


@pytest.mark.parametrize(
    ("name", "content", "expected"),
    [
        ("a.csv", "pergunta;resposta\nBrasil;Brasília\nChile;Santiago\n", [("Brasil", "Brasília"), ("Chile", "Santiago")]),
        ("b.csv", 'one,"um, 1"\ntwo,dois\n', [("one", "um, 1"), ("two", "dois")]),
        ("c.txt", "sol, lua\tsun, moon\n\nmar\tsea\n", [("sol, lua", "sun, moon"), ("mar", "sea")]),
        (
            "anki.txt",
            "#separator:tab\n#html:true\n#deck column:1\nIngl\u00eas\t<b>to&nbsp;run</b>\tcorrer<br>fugir\n",
            [("to run", "correr\nfugir")],
        ),
    ],
)
def test_card_files(tmp_path, name, content, expected):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    assert read_cards(path) == expected


def test_card_file_from_excel_and_an_empty_one(tmp_path):
    path = tmp_path / "excel.csv"
    path.write_bytes("ação;verbo\r\n".encode("cp1252"))
    assert read_cards(path) == [("ação", "verbo")]
    path.write_text("so uma coluna\n", encoding="utf-8")
    with pytest.raises(ValidationError):
        read_cards(path)


def test_import_skips_cards_the_deck_already_has(service):
    pairs = [("a", "1"), ("b", "2"), ("a", "1")]
    assert service.import_cards("Novo", pairs)[1] == 2
    service.archive_card(service.list_cards()[0].id)
    assert service.import_cards("novo", pairs)[1] == 0


def test_archived_cards_can_come_back_and_search_ignores_accents(service):
    deck, _cards = fill(service, 1)
    card = service.create_card(deck.id, "Fotossíntese", "Luz em energia")
    assert [c.id for c in service.list_cards(search="FOTOSSINTESE")] == [card.id]
    service.archive_card(card.id)
    assert [c.id for c in service.list_cards(archived=True)] == [card.id]
    service.restore_card(card.id)
    assert len(service.list_cards()) == 2


def test_review_summary(service):
    _deck, cards = fill(service, 4)
    assert service.review_summary()["remembered_percent"] is None
    for card, rating in zip(cards, ("good", "easy", "hard", "again"), strict=True):
        service.review_card(card.id, rating)
    summary = service.review_summary()
    assert (summary["today"], summary["remembered_percent"]) == (4, 75)
    assert summary["by_day"][-1] == (local_today(), 4)


# Interface


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.resize(1280, 760)
    window.show()
    window.activateWindow()
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    app.processEvents()


def press(window, key) -> None:
    QApplication.processEvents()
    QTest.keyClick(window.focusWidget(), key)
    QApplication.processEvents()


def test_review_with_the_keyboard(window):
    service = window.services.flashcard_service
    _deck, cards = fill(service, 2)
    window.show_page("dashboard")
    window.pages["dashboard"].review_button.click()
    session = window.pages["study"].session
    assert session.isVisible()

    press(window, Qt.Key.Key_3)  # Nothing to rate before the answer is shown.
    assert session.round.done == 0
    press(window, Qt.Key.Key_Space)
    assert session.answer.isVisible()
    press(window, Qt.Key.Key_1)
    assert service.get_card(cards[0].id).interval_days == 0
    for rating in (Qt.Key.Key_3, Qt.Key.Key_4):
        press(window, Qt.Key.Key_Space)
        press(window, rating)
    assert session.round.card is None
    assert service.list_cards(due_only=True) == []
    assert "1 de 2" in session.answer.text()
    press(window, Qt.Key.Key_Space)
    assert window.pages["study"].overview.isVisible()


def test_leaving_the_page_keeps_the_round(window):
    fill(window.services.flashcard_service, 3)
    window.review_cards()
    press(window, Qt.Key.Key_Space)
    press(window, Qt.Key.Key_3)
    window.show_page("tasks")
    window.review_cards()
    session = window.pages["study"].session
    assert session.isVisible()
    assert (session.round.done, session.round.total) == (1, 3)


def test_training_does_not_change_the_review_dates(window):
    service = window.services.flashcard_service
    deck, _cards = fill(service, 4)
    page = window.pages["study"]
    window.show_page("study")
    page.start_training("choice", deck)
    right = page.session.round.card.back
    index = next(i for i, item in enumerate(page.session.choices) if item.answer == right)
    press(window, Qt.Key.Key_1 + index)
    assert page.session.verdict.text() == "Certo!"
    press(window, Qt.Key.Key_Return)
    assert page.session.round.done == 1
    assert service.review_summary()["today"] == 0
    assert len(service.list_cards(due_only=True)) == 4


def test_typing_an_answer(window):
    service = window.services.flashcard_service
    deck = service.create_deck("Datas")
    service.create_card(deck.id, "Independência", "7 de setembro de 1822.")
    page = window.pages["study"]
    window.show_page("study")
    page.start_training("typing", deck)
    QApplication.processEvents()
    QTest.keyClicks(window.focusWidget(), "7 DE setembro de 1822")
    assert page.session.input.text() == "7 DE setembro de 1822"
    press(window, Qt.Key.Key_Return)
    assert page.session.verdict.text() == "Certo!"
    press(window, Qt.Key.Key_Return)
    assert page.session.round.card is None


def test_import_from_the_page(window, tmp_path):
    path = tmp_path / "Verbos.csv"
    path.write_text("go;ir\nsee;ver\n", encoding="utf-8")
    page = window.pages["study"]
    window.show_page("study")
    page.import_file(path)
    from taskfy.ui.components.form_dialog import FormDialog

    window.findChild(FormDialog).submitted.emit()
    decks = window.services.flashcard_service.list_decks()
    assert [(deck.name, deck.card_count) for deck in decks] == [("Verbos", 2)]


def test_deleting_the_open_deck_returns_to_the_overview(window):
    deck, _cards = fill(window.services.flashcard_service, 1)
    page = window.pages["study"]
    window.show_page("study")
    page.open_deck(deck)
    page.panel.confirm_delete_deck()
    from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog

    window.findChild(ConfirmDialog).confirmed.emit()
    assert page.overview.isVisible()
    assert window.services.flashcard_service.list_decks() == []
