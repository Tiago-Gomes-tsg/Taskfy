from __future__ import annotations

import hashlib
import os
import sqlite3
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from fake_extensions import LINK, PACKAGE, FakeEngine
from PySide6.QtWidgets import QApplication, QPushButton

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.backup import address_keys
from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.services.extension_service import is_ours, repository_link
from taskfy.integrations.catalogs import client, extension_engine
from taskfy.integrations.catalogs.extension_engine import ExtensionEngine
from taskfy.integrations.catalogs.feed import ExtensionRepositoryLink
from taskfy.integrations.speech.whisper import Package
from taskfy.link.errors import LinkError
from taskfy.ui.components.extension_list import ExtensionList
from taskfy.ui.components.form_dialog import FormDialog
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.windows.main_window import MainWindow


def use(services, *, ready: bool = True) -> FakeEngine:
    extensions = services.reading_service.extensions
    extensions.engine = FakeEngine(ready=ready)
    extensions.folder().mkdir(parents=True, exist_ok=True)
    return extensions.engine


@pytest.fixture()
def services(tmp_path):
    services = build_services(AppConfig.for_testing(tmp_path))
    use(services)
    return services


def test_which_links_are_repositories_of_extensions():
    assert repository_link(f"  {LINK} ") == LINK
    assert repository_link("https://a.example/repo.json") and repository_link("https://a.example/x/index.pb")
    assert repository_link("tachiyomi://add-repo?url=https%3A%2F%2Fa.example%2Findex.min.json") == "https://a.example/index.min.json"
    # As people paste them: without the beginning, or the page of GitHub about the file.
    assert repository_link("a.example/raw/repo/index.pb") == "https://a.example/raw/repo/index.pb"
    assert repository_link("https://github.com/ana/obras/blob/repo/repo.json") == "https://github.com/ana/obras/raw/repo/repo.json"
    for piece in ("repo/index.pb", "/raw/repo/index.pb", "obras/repo/repo.json"):
        with pytest.raises(ValidationError, match="incompleto"):
            repository_link(piece)
    for other in ("a.example/opds", "https://a.example/opds", "tachiyomi://add-repo?url=file:///c:/x", "file:///index.min.json", "", "http://["):
        assert not repository_link(other)


def test_the_common_way_refuses_a_link_of_extensions(services):
    """The AI adds catalogs by it, and must not bring code of somebody else."""
    with pytest.raises(ExtensionRepositoryLink):
        services.reading_service.add_repository(LINK)
    assert not services.reading_service.extensions.engine.asked


def test_from_the_link_to_the_next_chapter(services):
    reading = services.reading_service
    engine = reading.extensions.engine
    repository, name = reading.add_extension_store(LINK)
    assert name == "Repositório de teste" and is_ours(repository.url)
    assert reading.add_extension_store(LINK)[0].id == repository.id
    assert reading.is_extensions(repository.id)
    assert reading.open_feed(repository.id).entries == ()

    reading.extensions.change(PACKAGE, "install")
    source = reading.open_feed(repository.id).entries[0]
    popular = reading.open_feed(repository.id, source.feed_url)
    assert [item.title for item in reading.open_feed(repository.id, popular.next_url).entries] == ["Terceira"]
    assert [item.title for item in reading.search(repository.id, popular.search_url, "Outra História").entries] == ["Outra História"]
    assert reading.cover(repository.id, popular.entries[0].cover_url).startswith(b"\x89PNG")

    chapters = reading.open_feed(repository.id, popular.entries[0].feed_url).entries
    assert [item.title for item in chapters] == ["Capítulo 3", "Capítulo 2", "Capítulo 1"]
    book = reading.read_online(repository.id, chapters[-1])
    assert (book.title, book.collection, book.category) == ("Aventura Inventada: Capítulo 1", "Aventura Inventada", "manga")
    assert reading.pages(book).page_count == 3
    reading.page(book, 2)
    assert engine.pictures[-1] == "/api/v1/manga/1/chapter/11/page/2"
    reading.save_page(book, 1, 3)
    assert reading.pages(book).page_index == 1

    second = reading.read_next(book)
    assert second.title.endswith("Capítulo 2") and reading.read_next(book).id == second.id
    assert reading.read_next(reading.read_next(second)) is None


def test_the_same_chapter_of_another_group_is_not_the_next_one(services):
    reading = services.reading_service
    engine = reading.extensions.engine
    first, second = engine.chapters[:2]
    engine.chapters = [
        first, first | {"id": 50, "scanlator": "Grupo B", "sourceOrder": 2},
        second | {"id": 51, "scanlator": "Grupo B", "sourceOrder": 3}, second | {"sourceOrder": 4},
    ]  # fmt: skip
    entry = reading.extensions.following(f"{reading.extensions.home()}capitulo/11/{{pageNumber}}")
    assert entry.id == "capitulo-12"


def test_addresses_of_another_computer_or_invented_are_refused(services):
    extensions = services.reading_service.extensions
    home = extensions.home()
    with pytest.raises(TaskfyError, match="outro computador"):
        extensions.feed("http://extensoes.invalid/outromarca/serie/1")
    for bad in ("figura/0?de=/api/v1/settings", "figura/0?de=http://a.example/x", "figura/0?de=/api/v1/manga/1/thumbnail/../../x", "capitulo/11/9", "capitulo/11/x"):
        with pytest.raises(TaskfyError):
            extensions.picture(home + bad)
    assert not extensions.engine.pictures


def test_offline_mode_stops_it(services):
    services.settings_service.set_bool("privacy.offline_mode", True)
    with pytest.raises(TaskfyError, match="offline"):
        services.reading_service.extensions.stores()
    assert not services.reading_service.extensions.engine.asked


def test_the_backup_does_not_take_the_address_for_a_key(services, tmp_path):
    reading = services.reading_service
    repository, _name = reading.add_extension_store(LINK)
    database = tmp_path / "copia.db"
    with sqlite3.connect(services.config.db_path) as source, sqlite3.connect(database) as copy:
        source.backup(copy)
    source.close()
    copy.close()
    address_keys.take_out(database)
    copy = sqlite3.connect(database)
    assert (repository.url,) in copy.execute("SELECT url FROM reading_repositories").fetchall()
    copy.close()


def test_removing_the_repository_removes_the_program(services):
    reading = services.reading_service
    repository, _name = reading.add_extension_store(LINK)
    reading.remove_repository(repository.id)
    assert not reading.extensions.ready()
    assert repository.id not in {item.id for item in reading.list_repositories()}


# From the phone


class Asked:
    def __init__(self, **data):
        self.data = data

    def json(self) -> dict:
        return self.data


def phone(services, path: str, **data) -> dict:
    return services.link.routes.find("POST", f"/extensoes/{path}")[0](Asked(**data))


def finished(services, **data) -> dict:
    work = phone(services, "fazer", **data)["work"]
    limit = time.monotonic() + 10
    while not (now := phone(services, "andamento", work=work))["done"]:
        assert time.monotonic() < limit
        time.sleep(0.01)
    return now


def test_the_phone_adds_and_installs_only_with_the_permission_to_control(services):
    engine = services.reading_service.extensions.engine
    with pytest.raises(LinkError, match="ligue o controle") as refused:
        phone(services, "fazer", action="add", value=LINK)
    assert refused.value.status == 403 and not engine.asked and not phone(services, "sobre")["allowed"]

    services.settings_service.set_bool("control.remote", True)
    added = finished(services, action="add", value=LINK)["result"]
    assert added["name"] == "Repositório de teste" and services.reading_service.is_extensions(
        next(item.id for item in services.reading_service.list_repositories() if item.url == added["url"])
    )
    assert finished(services, action="install", value=PACKAGE)["result"] == {} and engine.installed
    listed = finished(services, action="list")["result"]
    assert [item["url"] for item in listed["links"]] == [LINK] and listed["extensions"][0]["package"] == PACKAGE
    assert finished(services, action="remove_link", value=LINK)["error"] == "" and not engine.stores


def test_the_phone_hears_what_went_wrong(services):
    services.settings_service.set_bool("control.remote", True)
    assert "index.pb" in finished(services, action="add", value="https://a.example/index.pb")["error"]
    services.reading_service.extensions.engine.here = False
    assert "Falta o leitor" in finished(services, action="add", value=LINK)["error"]
    assert finished(services, action="add", value=LINK, download=True)["result"]["name"]
    for wrong in ({"action": "remove"}, {"action": "install"}, {"action": "add", "value": "x" * 3000}):
        with pytest.raises(ValidationError):
            phone(services, "fazer", **wrong)
    with pytest.raises(NotFoundError):
        phone(services, "andamento", work="nada")


# The program


def test_it_answers_only_here_and_with_a_password():
    lines = "\n".join(extension_engine._arguments(4000, "segredo"))
    assert "-Djava.io.tmpdir=./temporarios" in lines  # Nothing is left in the temporary folder of Windows.
    for wanted in ("ip=127.0.0.1", "authMode=BASIC_AUTH", "authPassword=segredo", "webUIEnabled=false", "initialOpenInBrowserEnabled=false"):
        assert wanted in lines
    assert lines.isascii()


def test_a_download_that_is_not_the_original_is_not_kept(tmp_path, monkeypatch):
    engine = ExtensionEngine(java=lambda: tmp_path / "java")
    monkeypatch.setattr(client, "download", lambda _url, target, progress: target.write_bytes(b"outro"))
    with pytest.raises(ValidationError, match="não confere"):
        engine.install(tmp_path / "leitor")
    assert not list((tmp_path / "leitor").iterdir())

    monkeypatch.setattr(extension_engine, "SERVER", Package("https://a.example/x", 5, hashlib.sha256(b"outro").hexdigest()))
    assert engine.install(tmp_path / "leitor") and engine.ready(tmp_path / "leitor")
    engine.remove(tmp_path / "leitor")
    assert not (tmp_path / "leitor").exists()


def test_without_java_nothing_is_downloaded(tmp_path, monkeypatch):
    monkeypatch.setattr(client, "download", lambda *_args, **_more: pytest.fail("baixou"))
    with pytest.raises(ValidationError, match="Java 21"):
        ExtensionEngine(java=lambda: None).install(tmp_path / "leitor")


# The screen


@pytest.fixture()
def window(tmp_path):
    app = QApplication.instance() or QApplication([])
    window = MainWindow(build_services(AppConfig.for_testing(tmp_path)))
    use(window.services, ready=False)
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


def test_paste_the_link_install_and_read(window):
    page = window.pages["bookshelf"]
    page.mode_buttons["catalog"].click()
    page.catalog.add_repository()
    dialog = window.findChild(FormDialog)
    dialog.inputs["url"].setText(LINK)
    dialog.submitted.emit()
    # Nothing is downloaded before the person reads the risk and agrees.
    wait(lambda: buttons(window, "Baixar e adicionar"))
    assert not page.catalog.service.extensions.ready()
    buttons(window.findChildren(ModalOverlay)[-1], "Baixar e adicionar")[0].click()

    wait(lambda: buttons(page.catalog, "Instalar"))
    listed = page.catalog.findChild(ExtensionList)
    assert listed.languages.currentData() == "pt-BR" and len(listed.matching()) == 1
    listed.languages.setCurrentIndex(0)
    assert len(listed.matching()) == 2
    listed.search.setText("fonte")
    wait(lambda: len(buttons(page.catalog, "Instalar")) == 1)
    buttons(page.catalog, "Instalar")[0].click()
    wait(lambda: page.catalog.service.extensions.engine.installed and buttons(page.catalog, "Remover"))

    page.catalog.go_back()
    wait(lambda: buttons(page.catalog, "Abrir"))
    buttons(page.catalog, "Abrir")[0].click()
    wait(lambda: len(buttons(page.catalog, "Abrir")) == 2)
    buttons(page.catalog, "Abrir")[0].click()
    wait(lambda: len(buttons(page.catalog, "Ler")) == 3)
    buttons(page.catalog, "Ler")[-1].click()

    reader = page.page_reader
    wait(lambda: reader.count == 3 and page.book and page.book.progress_percent == 33)
    assert not reader.next_chapter.isVisible()
    reader.go_to(2)
    wait(lambda: page.book.progress_percent == 100)
    assert reader.next_chapter.isVisible()
    reader.next_chapter.click()
    wait(lambda: page.book.title.endswith("Capítulo 2") and reader.count == 3)
    assert not reader.next_chapter.isVisible()
