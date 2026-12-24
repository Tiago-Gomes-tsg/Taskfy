from __future__ import annotations

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton
from test_reading_repositories import Server, make_pdf

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.services.reading_service import SUGGESTIONS
from taskfy.ui.components.form_dialog import FormDialog
from taskfy.ui.windows.main_window import MainWindow


@pytest.fixture()
def server():
    server = Server()
    threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    window.resize(1280, 760)
    window.show()
    window.show_page("bookshelf")
    app.processEvents()
    yield window
    window.force_quit = True
    window.close()
    app.processEvents()


def wait(condition, seconds: float = 8) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "a tela não chegou ao estado esperado"
        QApplication.processEvents()
        time.sleep(0.005)


def buttons(widget, text: str) -> list[QPushButton]:
    return [item for item in widget.findChildren(QPushButton) if item.text() == text and item.isVisible()]


def open_catalog(window, server):
    page = window.pages["bookshelf"]
    page.mode_buttons["catalog"].click()
    wait(lambda: len(buttons(page.catalog, "Adicionar")) == len(SUGGESTIONS))  # the suggestions
    page.catalog.add_repository()
    dialog = window.findChild(FormDialog)
    dialog.inputs["url"].setText(f"{server.url}/opds")
    dialog.submitted.emit()
    wait(lambda: buttons(page.catalog, "Ler"))
    return page


def test_add_a_repository_and_read_online(window, server):
    page = open_catalog(window, server)
    buttons(page.catalog, "Ler")[0].click()
    reader = page.page_reader
    wait(lambda: page.book and page.book.progress_percent == 33)
    assert page.stack.currentIndex() == 0
    assert not reader.left.isEnabled()

    QTest.keyClick(reader.scroll, Qt.Key.Key_Right)
    wait(lambda: page.book.progress_percent == 67)
    reader.reversed.setChecked(True)
    QTest.keyClick(reader.scroll, Qt.Key.Key_Left)
    wait(lambda: page.book.progress_percent == 100)
    assert reader.position.text() == "3 de 3"
    assert not reader.left.isEnabled() and reader.right.isEnabled()

    reader.expand.click()
    assert page.shelf.isHidden()
    page.open_book(page.book.id)
    wait(lambda: reader.position.text() == "3 de 3")
    page._set_book(None)
    assert not page.shelf.isHidden()


def test_download_button_turns_into_read(window, server):
    page = open_catalog(window, server)
    buttons(page.catalog, "Baixar CBZ")[0].click()
    wait(lambda: buttons(page.catalog, "Ler CBZ"))
    assert [book.kind for book in window.services.book_service.list_books()] == ["cbz"]

    buttons(page.catalog, "Baixar EPUB")[0].click()
    wait(lambda: buttons(page.catalog, "Baixar EPUB"))  # the server sent a web page, so it can be tried again
    assert len(window.services.book_service.list_books()) == 1


def test_search_back_and_remove(window, server):
    page = open_catalog(window, server)
    catalog = page.catalog
    catalog.search_input.setText("abc")
    catalog.search()
    wait(lambda: any(path.startswith("/find?q=abc") for path, _login in server.seen))
    assert len(catalog.trail) == 2
    catalog.back_button.click()
    wait(lambda: buttons(catalog, "Ler"))

    catalog.service.remove_repository(catalog.repositories.currentData())
    window.refresh_all()
    QApplication.processEvents()
    assert buttons(catalog, "Adicionar")
    assert not catalog.search_input.isVisible()


def test_ready_catalogs_are_offered_again_after_the_first_one(window, server):
    catalog = open_catalog(window, server).catalog
    catalog.ready_button.click()
    wait(lambda: len(buttons(catalog, "Adicionar")) == len(SUGGESTIONS))
    catalog.back_button.click()
    wait(lambda: buttons(catalog, "Ler"))


def test_pdf_comic_opens_as_pages_and_can_show_its_text(window, tmp_path):
    page = window.pages["bookshelf"]
    books = window.services.book_service
    book = books.import_book(make_pdf(tmp_path / "comic.pdf", ["", ""]))
    page.open_book(book.id)
    wait(lambda: page.page_reader.position.text() == "1 de 2" and page.book.progress_percent == 50)
    assert buttons(page, "Ver texto")
    buttons(page, "Ver texto")[0].click()
    wait(lambda: page.reader_text.toPlainText() not in ("", "Extraindo o texto..."))
    assert page.reader_stack.currentWidget() is page.reader_text

    text = books.import_book(make_pdf(tmp_path / "text.pdf", ["Uma frase comprida o bastante para valer como texto."]))
    page.open_book(text.id)
    wait(lambda: "frase comprida" in page.reader_text.toPlainText())
    buttons(page, "Ver páginas")[0].click()
    wait(lambda: page.page_reader.position.text() == "1 de 1")


def test_shelf_filters_by_format(window):
    page = window.pages["bookshelf"]
    for index in range(page.kind_filter.count()):
        page.kind_filter.setCurrentIndex(index)
    assert page.kind_filter.currentText() == "Mangás e quadrinhos"
