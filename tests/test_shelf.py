"""The folders of the shelf, and comics in RAR."""

from __future__ import annotations

import sqlite3
import zipfile
from pathlib import Path

import pytest
from comics import make_rar
from test_reading_repositories import make_pdf

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.errors import ValidationError
from taskfy.core.services import comic_archive
from taskfy.core.shelf import category_of, guess
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.link.library import Library, SharedFolder, kind_of
from taskfy.link.store import LinkStore

JPG = b"\xff\xd8"
PAGES = {"cap/10.jpg": JPG + b"dez", "cap/2.jpg": JPG + b"dois", "leia.txt": b"nada", "__MACOSX/1.jpg": b"nada"}


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path / "dados"))


def test_a_comic_is_read_from_where_it_is(services, tmp_path):
    shelf, reading = services.book_service, services.reading_service
    for name in ("Edição 1.cbr", "本 2.cbr"):  # tar cannot open a path in another alphabet by itself.
        source = make_rar(tmp_path / name, PAGES)
        before = source.read_bytes()
        book = shelf.import_book(source)
        assert (book.kind, book.title, book.file_path, category_of(book)) == ("cbz", source.stem, str(source), "comic")
        assert [reading.page(book, index) for index in (0, 1)] == [JPG + b"dois", JPG + b"dez"]
        assert reading.pages(book).page_count == 2
        assert shelf.import_book(source).id == book.id
        shelf.delete(book.id)
        assert source.read_bytes() == before
    assert not [path for path in services.config.books_dir.rglob("*") if path.is_file()]


def test_names_with_accents_and_marks(tmp_path):
    odd = tmp_path / "a.zip"  # The program treats it as it treats a RAR.
    names = ("ação [1].jpg", "acao 1.jpg", "a??o.png", "é/1.jpg")
    with zipfile.ZipFile(odd, "w") as archive:
        for number, name in enumerate(names):
            archive.writestr(name, JPG + bytes([number]))
    assert comic_archive.names(odd) == names
    assert [comic_archive.read(odd, name)[-1] for name in names] == [0, 1, 2, 3]
    with zipfile.ZipFile(odd, "a") as archive:
        archive.writestr("漢字.jpg", JPG)
    with pytest.raises(ValidationError, match="alfabeto"):
        comic_archive.names(odd)


def test_a_missing_file_is_told_and_found_again(services, tmp_path):
    shelf, reading = services.book_service, services.reading_service
    services.link.library.folders = services.link.shared_folders
    source = make_rar(tmp_path / "Edição 1.rar", PAGES)
    book = shelf.import_book(source, collection="Série")
    reading.save_page(book, 1, 2)
    services.link.scan_library()
    [item] = services.link.library.items()
    assert (item.name, item.kind) == ("Edição 1.cbr", "book")
    copy = item.copies[0]
    assert services.link.library.path_of(copy.file_id)[0] == source

    other = tmp_path / "outro disco"
    other.mkdir()
    source.rename(other / source.name)
    assert shelf.is_missing(shelf.get(book.id))
    for read in (lambda: reading.page(book, 0), lambda: reading.pages(book)):
        with pytest.raises(ValidationError, match="ligue o disco"):
            read()
    services.link.scan_library()
    assert [item.sha256 for item in services.link.library.items()] == [item.sha256]  # The reading still belongs to it.

    result = shelf.import_many(shelf.importable(other))
    assert not result.already and result.added[0].id != book.id  # In another collection, it is another book.
    shelf.delete(result.added[0].id)
    assert shelf.import_many([(other / source.name, "Série")]).added[0].id == book.id
    assert reading.pages(shelf.get(book.id)).page_index == 1
    services.link.scan_library()
    assert [item.sha256 for item in services.link.library.items()] == [item.sha256]


def test_a_copy_is_made_only_when_asked(services, tmp_path):
    source = make_rar(tmp_path / "a.cbr", PAGES)
    book = services.book_service.import_book(source, copy_file=True)
    assert services.config.books_dir in Path(book.file_path).parents
    source.unlink()
    assert services.reading_service.page(book, 0) == JPG + b"dois"
    assert services.book_service.sync_library() == 0
    services.book_service.delete(book.id)
    assert not Path(book.file_path).exists()


def test_the_content_counts_more_than_the_name(services, tmp_path):
    named_rar = tmp_path / "um.cbr"
    with zipfile.ZipFile(named_rar, "w") as archive:
        archive.writestr("1.png", b"um")
    assert services.reading_service.page(services.book_service.import_book(named_rar), 0) == b"um"
    named_zip = make_rar(tmp_path / "dois.cbz", {"1.png": JPG + b"dois"})
    assert services.reading_service.page(services.book_service.import_book(named_zip), 0) == JPG + b"dois"


def test_a_bad_cbr_leaves_nothing_behind(services, tmp_path):
    broken = make_rar(tmp_path / "cortado.cbr", {"1.jpg": JPG * 2500, "2.jpg": JPG * 2500})
    broken.write_bytes(broken.read_bytes()[:7000])
    for source, why in (
        (broken, "danificado"),
        (make_rar(tmp_path / "vazio.cbr", {"leia.txt": b"oi"}), "páginas"),
        (make_rar(tmp_path / "senha.cbr", {"1.jpg": b"x" * 64}, locked=True), "senha"),
    ):
        with pytest.raises(ValidationError, match=why):
            services.book_service.import_book(source)
    assert not services.book_service.list_books()
    assert not list(services.book_service.arriving_dir.iterdir()) and not list(services.book_service.comics_dir.iterdir())


def test_a_folder_comes_whole_and_only_once(services, tmp_path):
    root = tmp_path / "HQs"
    for series, number in (("Série B", 10), ("Série B", 2), ("Série A", 1)):
        (root / series).mkdir(parents=True, exist_ok=True)
        make_rar(root / series / f"n {number}.cbr", {"1.jpg": JPG + f"{series}{number}".encode()})
    (root / "Série A" / "quebrado.cbr").write_bytes(b"Rar!\x1a\x07\x00nada")
    (root / "Série A" / "nota.txt").write_text("oi")
    shelf, steps = services.book_service, []
    files = shelf.importable(root)
    assert len(files) == 4
    result = shelf.import_many(files, lambda done, total: steps.append((done, total)))
    assert (len(result.added), result.already, [name for name, _why in result.failed]) == (3, 0, ["quebrado.cbr"])
    assert steps == [(0, 4), (1, 4), (2, 4), (3, 4)]
    comics = shelf.collections(shelf.folders()["comic"])
    assert list(comics) == ["Série A", "Série B"]
    assert [book.title for book in shelf.in_order(comics["Série B"])] == ["n 2", "n 10"]
    result = shelf.import_many(shelf.importable(root))
    assert (len(result.added), result.already) == (0, 3)
    result = shelf.import_many([(root / "Série A" / "n 1.cbr", "Outra")], stopped=lambda: True)
    assert result.stopped and not result.added


def test_the_folder_is_chosen_for_any_file(services, tmp_path):
    shelf = services.book_service
    book = shelf.import_book(make_pdf(tmp_path / "relatorio.pdf", ["Um texto comprido o bastante para ser lido."]))
    assert category_of(book) == "book"
    shelf.place([book.id], category="comic", collection="  Minha   série ")
    assert [(item.title, item.collection) for item in shelf.folders()["comic"]] == [("relatorio", "Minha série")]
    shelf.place([book.id], category="")
    assert category_of(shelf.get(book.id)) == "book"
    with pytest.raises(ValidationError):
        shelf.place([book.id], category="revista")


def test_what_tells_the_folder_alone(services, tmp_path):
    assert [guess("epub", "Mangá"), guess("pdf", "Mangas do Zé"), guess("pdf", "HQ 1"), guess("pdf", "Redes")] == ["book", "manga", "comic", "book"]
    assert [guess("cbz", "Edição 1"), guess("cbz", "1", "Mangás"), guess("online", "x")] == ["comic", "manga", "comic"]
    told = tmp_path / "a.cbz"
    with zipfile.ZipFile(told, "w") as archive:
        archive.writestr("1.jpg", b"1")
        archive.writestr("ComicInfo.xml", "<ComicInfo><Manga>YesAndRightToLeft</Manga></ComicInfo>")
    assert category_of(services.book_service.import_book(told)) == "manga"
    assert [kind_of(tmp_path / name) for name in ("a.cbr", "a.CBZ", "a.cb7", "a.zip", "a.rar")] == ["book", "book", "book", "other", "other"]


def test_the_agent_sees_and_changes_the_folders(services, tmp_path):
    services.book_service.import_book(make_pdf(tmp_path / "Turma.pdf", ["x"]))
    tools = ToolBox(services)
    tools.editar_item("livro", "Turma", estante="quadrinhos", colecao="Clássicos")
    assert "Quadrinhos › Clássicos" in tools.listar_livros(estante="Quadrinhos")
    assert "Turma" not in tools.listar_livros(estante="Livros")
    with pytest.raises(ValidationError):
        tools.editar_item("livro", "Turma", estante="revistas")


def test_a_shelf_from_an_older_version_opens(tmp_path):
    config = AppConfig.for_testing(tmp_path / "velho")
    services = build_services(config)
    services.book_service.import_book(make_rar(tmp_path / "a.cbr", {"1.jpg": JPG}))
    from taskfy.core.database.connection import close_connections

    close_connections()
    with sqlite3.connect(config.db_path) as connection:
        connection.execute("ALTER TABLE books DROP COLUMN category")
        connection.execute("ALTER TABLE books DROP COLUMN collection")
    connection.close()
    assert len(build_services(config).book_service.folders()["comic"]) == 1


def test_a_newer_version_finds_out_the_kind_of_an_old_file(tmp_path):
    folder = tmp_path / "pasta"
    folder.mkdir()
    (folder / "Edição 1.cbr").write_bytes(b"Rar!")
    store = LinkStore(tmp_path / "grupo.db")
    library = Library(store, "pc", lambda: [SharedFolder(folder, "Pasta")])
    library.scan()
    with store.scope() as db:
        db.execute("UPDATE files SET kind = 'other'")
    assert library.scan()
    assert [item.kind for item in library.items()] == ["book"]
    assert not library.scan()
