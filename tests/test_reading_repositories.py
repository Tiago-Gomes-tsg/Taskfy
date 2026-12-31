from __future__ import annotations

import base64
import json
import os
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtGui import QImage

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services.reading_service import SUGGESTIONS
from taskfy.integrations.catalogs import client, feed
from taskfy.integrations.catalogs.model import Download, Entry

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
)
ROOT = """<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:pse="http://vaemendis.net/opds-pse/ns">
  <title>Biblioteca de teste</title>
  <link rel="self" type="application/atom+xml" href="/opds"/>
  <link rel="search" type="application/opensearchdescription+xml" href="/search.xml"/>
  <link rel="next" type="application/atom+xml" href="/opds?page=2"/>
  <entry><id>serie</id><title>Séries</title>
    <link rel="subsection" type="application/atom+xml;profile=opds-catalog" href="series"/></entry>
  <entry><id>v1</id><title>Volume 1</title><author><name>Ana</name></author>
    <content type="html">&lt;p&gt;Um &amp;amp; dois&lt;/p&gt;</content>
    <link rel="http://opds-spec.org/image/thumbnail" type="image/png" href="/cover.png"/>
    <link rel="http://opds-spec.org/acquisition" type="application/zip" href="/v1.cbz"/>
    <link rel="http://opds-spec.org/acquisition/buy" type="application/pdf" href="/loja"/>
    <link rel="http://vaemendis.net/opds-pse/stream" type="image/png" pse:count="3"
          href="/page/{pageNumber}?w={maxWidth}"/></entry>
  <entry><id>ruim</id><title>Arquivo falso</title>
    <link rel="http://opds-spec.org/acquisition" type="application/epub+zip" href="/fake.epub"/></entry>
</feed>"""
SEARCH = """<OpenSearchDescription xmlns="http://a9.com/-/spec/opensearch/1.1/">
  <Url type="text/html" template="/html?q={searchTerms}"/>
  <Url type="application/atom+xml" template="/find?q={searchTerms}&amp;p={startPage?}"/>
</OpenSearchDescription>"""
FOUND = '<feed xmlns="http://www.w3.org/2005/Atom"><title>{}</title></feed>'


def comic(*names: str) -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("ComicInfo.xml", "<ComicInfo/>")
        for name in names:
            archive.writestr(name, name.encode())
    return buffer.getvalue()


def make_pdf(path, pages: list[str]):
    """A PDF written by hand, because the test platform has no fonts to embed."""
    kids = " ".join(f"{4 + 2 * index} 0 R" for index in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for index, text in enumerate(pages):
        drawing = f"0 0 90 90 re f BT /F1 12 Tf 20 150 Td ({text}) Tj ET"
        objects += [
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 600] /Resources << /Font << /F1 3 0 R >> >> "
            f"/Contents {5 + 2 * index} 0 R >>",
            f"<< /Length {len(drawing)} >>\nstream\n{drawing}\nendstream",
        ]
    data, offsets = "%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{number} 0 obj\n{item}\nendobj\n"
    table = "".join(f"{offset:010d} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    data += f"xref\n0 {size}\n0000000000 65535 f \n{table}trailer\n<< /Size {size} /Root 1 0 R >>\n"
    path.write_bytes(f"{data}startxref\n{data.index('xref')}\n%%EOF".encode("latin-1"))
    return path


class Server(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.seen: list[tuple[str, str | None]] = []
        self.password = ""
        self.redirect_to = ""
        self.files: dict[str, bytes] = {}
        self.url = f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        login = self.headers.get("Authorization")
        self.server.seen.append((self.path, login))
        if self.path == "/away":
            self.send_response(302)
            self.send_header("Location", self.server.redirect_to)
            self.end_headers()
            return
        expected = "Basic " + base64.b64encode(f"ana:{self.server.password}".encode()).decode()
        if self.server.password and login != expected:
            self.send_error(401)
            return
        path = self.path.split("?")[0]
        body = self.server.files.get(path) or {
            "/opds": ROOT.encode(),
            "/search.xml": SEARCH.encode(),
            "/find": FOUND.format(self.path.replace("&", "&amp;")).encode(),
            "/cover.png": PNG,
            "/v1.cbz": comic("10.jpg", "2.jpg", "1.jpg"),
            "/fake.epub": b"<html>Entre na sua conta</html>",
            "/index.min.json": b'[{"name":"x","pkg":"a.b","apk":"x.apk"}]',
            "/html": b"<html><body>oi</body></html>",
        }.get(path, PNG if path.startswith("/page/") else None)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


@pytest.fixture()
def server():
    server = Server()
    threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture()
def services(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path))


def test_catalog_is_browsed_and_searched(services, server):
    reading = services.reading_service
    repository = reading.add_repository(f"{server.url}/opds")
    assert repository.name == "Biblioteca de teste"

    catalog = reading.open_feed(repository.id)
    folder, volume, _fake = catalog.entries
    assert folder.feed_url == f"{server.url}/series"
    assert catalog.next_url == f"{server.url}/opds?page=2"
    assert (volume.author, volume.summary, volume.page_count) == ("Ana", "Um & dois", 3)
    assert [item.kind for item in volume.downloads] == ["cbz"]
    assert reading.cover(repository.id, volume.cover_url) == PNG

    found = reading.search(repository.id, catalog.search_url, "dom & casmurro")
    assert found.title == "/find?q=dom%20%26%20casmurro&p="


def test_online_title_keeps_the_page_and_survives_the_repository(services, server):
    reading = services.reading_service
    repository = reading.add_repository(f"{server.url}/opds")
    volume = reading.open_feed(repository.id).entries[1]

    book = reading.read_online(repository.id, volume)
    assert reading.read_online(repository.id, volume).id == book.id
    assert reading.page(book, 2) == PNG
    assert server.seen[-1][0] == "/page/2?w=1600"
    assert reading.save_page(book, 1, 3).progress_percent == 67
    assert (reading.pages(book).page_index, reading.pages(book).page_count) == (1, 3)

    reading.remove_repository(repository.id)
    assert reading.list_repositories() == []
    assert reading.page(book, 0) == PNG
    assert reading.pages(book).page_index == 1


def test_download_goes_to_the_shelf_in_page_order(services, server):
    reading = services.reading_service
    repository = reading.add_repository(f"{server.url}/opds")
    _folder, volume, fake = reading.open_feed(repository.id).entries

    book = reading.download(repository.id, volume, volume.downloads[0])
    assert (book.title, book.author, book.kind) == ("Volume 1", "Ana", "cbz")
    assert reading.pages(book).page_count == 3
    assert [reading.page(book, index) for index in range(3)] == [b"1.jpg", b"2.jpg", b"10.jpg"]
    assert reading.saved_books(repository.id) == {("v1", "cbz"): book.id}
    assert len(services.book_service.list_books()) == 1

    with pytest.raises(ValidationError, match="EPUB válido"):
        reading.download(repository.id, fake, fake.downloads[0])
    assert len(services.book_service.list_books()) == 1
    assert not list(services.book_service.extracted_dir.glob("*.download"))


def test_password_is_required_encrypted_and_stays_on_its_server(services, server):
    reading = services.reading_service
    server.password = "segredo-123"
    with pytest.raises(ValidationError, match="usuário e a senha"):
        reading.add_repository(f"{server.url}/opds")
    assert reading.list_repositories() == []

    repository = reading.add_repository(f"{server.url}/opds", "Casa", "ana", "segredo-123")
    assert reading.open_feed(repository.id).entries
    close_connections(services.config.db_path)  # Everything goes to the file.
    assert b"segredo-123" not in services.config.db_path.read_bytes()

    other = Server()
    threading.Thread(target=lambda: other.serve_forever(poll_interval=0.02), daemon=True).start()
    try:
        server.redirect_to = f"{other.url}/opds"
        reading.open_feed(repository.id, f"{server.url}/away")
        reading.open_feed(repository.id, f"{other.url}/opds")
        assert other.seen == [("/opds", None), ("/opds", None)]
        server.redirect_to = f"{server.url}/opds"
        assert reading.open_feed(repository.id, f"{server.url}/away").entries
    finally:
        other.shutdown()
        other.server_close()


def test_wrong_addresses_are_explained(services, server, tmp_path):
    reading = services.reading_service
    for address, message in (
        ("", "Informe"),
        (f"{server.url}/index.min.json", "Mihon"),
        (f"{server.url}/html", "página comum"),
        (f"{server.url}/nada", "não encontrou"),
        ((tmp_path / "x").as_uri(), "http"),
        ("https://ana:senha@example.org/opds", "Tire o usuário"),
    ):
        with pytest.raises(ValidationError, match=message):
            reading.add_repository(address)
    server.redirect_to = (tmp_path / "x").as_uri()
    with pytest.raises(TaskfyError):
        reading.add_repository(f"{server.url}/away")


@pytest.mark.parametrize("key", ["privacy.offline_mode", "privacy.block_external"])
def test_offline_mode_makes_no_request(services, server, key):
    reading = services.reading_service
    repository = reading.add_repository(f"{server.url}/opds")
    volume = reading.open_feed(repository.id).entries[1]
    book = reading.read_online(repository.id, volume)
    services.settings_service.set_bool(key, True)
    before = len(server.seen)
    for call in (
        lambda: reading.open_feed(repository.id),
        lambda: reading.search(repository.id, f"{server.url}/search.xml", "x"),
        lambda: reading.cover(repository.id, volume.cover_url),
        lambda: reading.download(repository.id, volume, volume.downloads[0]),
        lambda: reading.page(book, 0),
        lambda: reading.add_repository(f"{server.url}/opds?outro"),
    ):
        with pytest.raises(TaskfyError, match="offline"):
            call()
    assert len(server.seen) == before


def test_comic_import_and_backup(services, tmp_path):
    source = tmp_path / "Meu mangá.zip"
    source.write_bytes(comic("cap/02.png", "cap/01.png", "__MACOSX/01.png"))
    book = services.book_service.import_book(source)
    assert (book.kind, book.title) == ("cbz", "Meu mangá")
    assert services.reading_service.page(book, 0) == b"cap/01.png"

    services.reading_service.save_page(book, 1, 2)
    backup = services.backup_service.create_local_backup()
    services.book_service.delete(book.id)
    services.backup_service.restore_backup(backup)
    restored = services.book_service.list_books(kinds=("cbz", "online"))
    assert [item.title for item in restored] == ["Meu mangá"]
    # A backup may come from anyone, so a path that this computer no longer had is not followed. Importing brings it back.
    assert services.book_service.is_missing(restored[0])
    assert services.book_service.import_book(source).id == restored[0].id
    restored = services.book_service.list_books()
    assert services.reading_service.pages(restored[0]).page_index == 1

    empty = tmp_path / "fotos.zip"
    empty.write_bytes(comic())
    with pytest.raises(ValidationError, match="páginas"):
        services.book_service.import_book(empty)


def test_pepper_and_gutenberg_formats():
    episodes = b'[{"name":"ep01_Potion-of-Flight","total_pages":4,"translated_languages":["en","pt"]}]'
    entry = feed.parse(episodes, "https://www.peppercarrot.com/0_sources/episodes.json").entries[0]
    assert entry.title == "Episódio 1: Potion of Flight"
    assert entry.page_count == 5
    assert feed.page_url(entry.pages_url, 3).endswith("/low-res/pt_Pepper-and-Carrot_by-David-Revoy_E01P03.jpg")

    data = FOUND.format("Gutenberg").encode()
    assert "{searchTerms}" in feed.parse(data, "https://www.gutenberg.org/ebooks.opds/").search_url
    assert client.get("data:image/png;base64," + base64.b64encode(PNG).decode())[0] == PNG


def test_ready_catalogs_come_once(services):
    reading = services.reading_service
    reading.add_ready_catalogs()
    found = reading.list_repositories()
    assert len(found) == len(SUGGESTIONS) and not reading.missing_suggestions()
    reading.remove_repository(found[0].id)
    reading.add_ready_catalogs()
    assert len(reading.list_repositories()) == len(SUGGESTIONS) - 1
    assert [item[1] for item in reading.missing_suggestions()] == [found[0].url]


def test_zipped_pdf_comic_is_read_by_page(services, server, tmp_path):
    reading = services.reading_service
    pdf = make_pdf(tmp_path / "v.pdf", ["Falas com texto de verdade dentro do PDF, em cada quadro."] * 3)
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.write(pdf, "v.pdf")
    server.files = {"/v.zip": buffer.getvalue(), "/bad.zip": comic("1.jpg")}
    repository = reading.add_repository(f"{server.url}/opds")

    seen = []
    item = Download("pdf", f"{server.url}/v.zip")
    book = reading.download(repository.id, Entry("v", "V", downloads=(item,), comic=True), item, seen.append)
    assert seen[-1] == 100 and book.kind == "pdf"
    assert reading.opens_as_pages(book) and reading.pages(book).page_count == 3
    assert QImage.fromData(reading.page(book, 2)).width() == 1600
    reading.prefer_text(book)
    assert not reading.opens_as_pages(book)

    bad = Download("pdf", f"{server.url}/bad.zip")
    with pytest.raises(ValidationError):
        reading.download(repository.id, Entry("b", "B", downloads=(bad,)), bad)
    assert not list(services.book_service.extracted_dir.iterdir())


def test_known_sites():
    grilo = [{"id": 7, "title": {"rendered": "A &#8211; B"}, "content": {"rendered": "".join(
        f'<img data-orig-file="https://i0.wp.com/homemgrilo.com/wp-content/uploads/{n}.webp?fit=7&amp;ssl=1">'
        for n in (1, 2)
    )}}]
    url = "https://homemgrilo.com/wp-json/wp/v2/comic?per_page=100"
    entry = feed.parse(json.dumps(grilo).encode(), url).entries[0]
    assert (entry.title, entry.page_count) == ("A – B", 2)
    assert feed.page_url(entry.pages_url, 1) == "https://homemgrilo.com/wp-content/uploads/2.webp"

    page = b'<a href="dl/002bj.zip"><a href="dl/enbj010.zip"><a href="dl/enbj002.zip"><a href="dl/cover.zip">'
    volumes = feed.parse(page, "https://densho810.com/free/").entries
    assert [item.downloads[0].url[-11:] for item in volumes] == ["enbj002.zip", "enbj010.zip", "l/002bj.zip"]
    assert {item.author for item in volumes} == {"SHUHO SATO", "佐藤秀峰"}
    with pytest.raises(ValidationError):
        feed.parse(b"<html></html>", "https://densho810.com/free/")

    found = b'{"response":{"docs":[{"identifier":"b","title":"B"},{"identifier":"a","title":"A","creator":"X"}]}}'
    listed = feed.parse(found, "https://archive.org/advancedsearch.php?q=x").entries
    assert [item.feed_url for item in listed] == ["https://archive.org/metadata/a", "https://archive.org/metadata/b"]
    item = (
        b'{"metadata":{"identifier":"a","title":"A"},"files":[{"name":"x y.pdf","source":"original"},'
        b'{"name":"x_text.pdf","source":"derivative"},{"name":"a.xml","source":"original"}]}'
    )
    (only,) = feed.parse(item, "https://archive.org/metadata/a").entries
    assert only.comic and only.downloads[0].url == "https://archive.org/download/a/x%20y.pdf"

    portuguese = feed.parse(FOUND.format("x").encode(), "https://www.gutenberg.org/ebooks/search.opds/?query=l.pt")
    assert portuguese.search_url.endswith("?query=l.pt%20{searchTerms}")
