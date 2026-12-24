from __future__ import annotations

import os
import threading
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QLabel

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.link import discovery
from taskfy.ui.dialogs.knock_dialog import KnockDialog, show_number
from taskfy.ui.pages.devices_page import CodeDialog, WaitDialog
from taskfy.ui.pages.files_page import format_size
from taskfy.ui.windows.main_window import MainWindow


def wait(condition, seconds: float = 10) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "a tela não chegou ao estado esperado"
        QApplication.processEvents()
        time.sleep(0.005)


@pytest.fixture()
def pair_of(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(discovery, "own_addresses", lambda: ["127.0.0.1"])
    services = []
    for name in ("pc", "notebook"):
        one = build_services(AppConfig.for_testing(tmp_path / name))
        one.link._preferred_port, one.link._host, one.link._discovery_port = 0, "127.0.0.1", 0
        one.link.settings.set("link.name", name)
        services.append(one)
    window = MainWindow(services[0])
    window.show()
    app.processEvents()
    yield window, services[0], services[1]
    window.close()
    for one in services:
        one.link.stop()


def test_connect_share_and_download_through_the_screens(pair_of, tmp_path):
    window, pc, notebook = pair_of
    window.show_page("devices")
    page = window.pages["devices"]
    assert not pc.link.running() and "desligada" in page.status.text()

    page.show_code()
    code = page.window().findChild(CodeDialog).code.text()
    folder = tmp_path / "Aulas"
    folder.mkdir()
    (folder / "aula.pdf").write_bytes(b"%PDF-1.4\n%fim")
    notebook.link.share_folder(folder)
    notebook.task_service.create_task({"title": "Veio do notebook"})
    notebook.link.join("127.0.0.1", pc.link.port, code)
    wait(lambda: page.window().findChild(CodeDialog) is None)
    assert not pc.link.desk.is_open()

    wait(lambda: any(t.title == "Veio do notebook" for t in pc.task_service.list_tasks()))
    files = window.pages["files"]
    window.show_page("files")
    wait(lambda: files.table.rowCount() == 1)
    files.table.selectRow(0)
    assert files.table.item(0, 3).text() == "notebook"
    assert files.stream_button.isVisible() and files.download_button.isEnabled()
    assert not files.open_button.isVisible()

    files.download()
    wait(lambda: any(book.kind == "pdf" for book in pc.book_service.list_books()))
    wait(lambda: files.table.rowCount() == 1 and "Este computador" in files.table.item(0, 3).text())
    files.table.selectRow(0)
    assert files.open_button.isVisible() and not files.download_button.isVisible()


def test_a_device_of_the_network_enters_with_a_click(pair_of):
    window, pc, notebook = pair_of
    pc.link.set_enabled(True)
    numbers, entered = [], []

    def ask():
        entered.append(notebook.link.ask_to_join("127.0.0.1", pc.link.port, numbers.append, threading.Event()))

    asking = threading.Thread(target=ask)
    asking.start()
    wait(lambda: window.findChild(KnockDialog))
    dialog = window.findChild(KnockDialog)
    assert not dialog.accept_button.isEnabled() and pc.link.devices() == []
    wait(lambda: numbers and dialog.accept_button.isEnabled())
    assert any(show_number(numbers[0]) == line.text() for line in dialog.findChildren(QLabel))
    dialog.accept_button.click()
    wait(lambda: entered)
    asking.join()
    assert [device.name for device in pc.link.devices()] == ["notebook"]


def test_asking_from_the_devices_page_and_giving_up(pair_of):
    window, _pc, notebook = pair_of
    notebook.link.set_enabled(True)
    window.show_page("devices")
    page = window.pages["devices"]
    page.ask_permission("127.0.0.1", notebook.link.port)
    dialog = window.findChild(WaitDialog)
    wait(lambda: notebook.link.door.waiting() and dialog.number.text())
    assert dialog.number.text() == show_number(notebook.link.door.waiting().number)
    dialog.closed.emit()
    assert dialog._given_up.is_set() and notebook.link.devices() == []


def test_closing_the_code_makes_it_useless(pair_of):
    window, pc, _notebook = pair_of
    window.show_page("devices")
    window.pages["devices"].show_code()
    assert pc.link.desk.is_open()
    window.findChild(CodeDialog).closed.emit()
    wait(lambda: not pc.link.desk.is_open())


def test_sizes():
    assert [format_size(n) for n in (5, 1500, 2_500_000, 3_000_000_000)] == [
        "5 B",
        "2 KB",
        "2,5 MB",
        "3,0 GB",
    ]
