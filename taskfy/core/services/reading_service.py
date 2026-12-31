from __future__ import annotations

import hashlib
import ipaddress
import json
import shutil
import sqlite3
import zipfile
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote, urlsplit
from uuid import uuid4

from taskfy.core.backup import address_keys
from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.models.entities import Book, BookSource, ReadingRepository
from taskfy.core.repositories.book_repository import BookRepository
from taskfy.core.repositories.reading_repository import ReadingRepositoryStore
from taskfy.core.services.book_service import BookService
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations import pdf_pages
from taskfy.integrations.catalogs import client, feed
from taskfy.integrations.catalogs.model import Download, Entry, Feed

OFFERED = "reading.offered_catalogs"
# Comics that Evaristo Ramos published himself, with a Creative Commons BY-NC-ND licence.
ATURA_CAMUIRA = (
    "atura-camuira-a-olho-da-morte-01",
    "atura-camuira-a-olho-da-morte-02",
    "atura-camuira-a-olho-da-morte-parte-03",
    "atura-camuira-a-olho-da-morte-parte-04",
    "atura-camuira-a-olho-da-morte-parte-05",
    "atura-camuira-vers2-2025-cap1-e-2",
    "chororo-de-quadrinista-cap-01",
)
# Ready to use. Only works that are free, or given away by their authors, belong here.
SUGGESTIONS = (
    (
        "Livros em português (Project Gutenberg)",
        "https://www.gutenberg.org/ebooks/search.opds/?query=l.pt",
        "Clássicos em domínio público: Machado de Assis, Eça de Queirós, Camões",
    ),
    ("Project Gutenberg", "https://www.gutenberg.org/ebooks.opds/", "Mais de 75 mil livros em domínio público"),
    (
        "Mangá: Give My Regards to Black Jack",
        "https://densho810.com/free/",
        "Os 13 volumes, em inglês e japonês, distribuídos pelo autor, Shuho Sato",
    ),
    (
        "HQ: Homem-Grilo",
        "https://homemgrilo.com/wp-json/wp/v2/comic?per_page=100&order=asc&_fields=id,title,content",
        "Super-herói brasileiro de Cadu Simões, em português, licença livre",
    ),
    (
        "HQ: Aturá Camuirá",
        "https://archive.org/advancedsearch.php?q=identifier:("
        + "+OR+".join(ATURA_CAMUIRA)
        + ")&fl[]=identifier&fl[]=title&fl[]=creator&rows=50&output=json",
        "Terror brasileiro de Evaristo Ramos, em português, liberado pelo autor",
    ),
    (
        "HQ: Pepper&Carrot",
        "https://www.peppercarrot.com/0_sources/episodes.json",
        "Fantasia de David Revoy, em português, licença livre",
    ),
    ("Livros em espanhol (textos.info)", "https://www.textos.info/catalogo.atom", "Biblioteca digital aberta"),
    (
        "Livros livres em inglês (Unglue.it)",
        "https://unglue.it/api/opds/",
        "Livros atuais com licença livre, muitos de estudo e tecnologia",
    ),
)


class ReadingService:
    """Repositories of books and comics, and reading page by page."""

    def __init__(
        self,
        store: ReadingRepositoryStore,
        books: BookRepository,
        book_service: BookService,
        settings: SettingsService,
    ):
        self.store = store
        self.books = books
        self.book_service = book_service
        self.settings = settings

    # Repositories

    def list_repositories(self) -> list[ReadingRepository]:
        return self.store.list_all()

    def add_repository(
        self, url: str, name: str = "", username: str = "", password: str = ""
    ) -> ReadingRepository:
        """Open the catalog once and keep it only if it works."""
        typed, username = url.strip(), username.strip()
        # A password does not go open through the network without the person asking for it.
        url = _complete_url(f"https://{typed}" if username and typed and "://" not in typed else typed)
        if any(item.url == url for item in self.store.list_all()):
            raise ValidationError("Este repositório já foi adicionado.")
        login = client.Login(url, username, password) if username else None
        try:
            catalog = self._feed(url, login, url)
        except ValidationError as exc:
            if login and "://" not in typed and _is_local(typed):
                raise ValidationError(
                    f"{exc} Se este servidor só tem http, escreva http:// na frente do endereço. Assim a senha vai sem "
                    "proteção pela sua rede."
                ) from exc
            raise
        if login:
            self.settings.set_secret(secret_name(url), password)
        try:
            return self.store.create(
                (name.strip() or catalog.title or urlsplit(url).hostname or url)[:80], url, username
            )
        except sqlite3.IntegrityError as exc:
            raise ValidationError("Este repositório já foi adicionado.") from exc

    def add_ready_catalogs(self) -> None:
        """Put the suggested catalogs in the list, once each: the ones the user removed do not come back."""
        offered = _read_set(self.settings.get(OFFERED))
        present = {item.url for item in self.store.list_all()}
        for name, url, _description in SUGGESTIONS:
            if url not in offered | present:
                self.store.create(name, url, "")
        self.settings.set(OFFERED, json.dumps(sorted(offered | {url for _name, url, _text in SUGGESTIONS})))

    def missing_suggestions(self) -> list[tuple[str, str, str]]:
        present = {item.url for item in self.store.list_all()}
        return [item for item in SUGGESTIONS if item[1] not in present]

    def remove_repository(self, repository_id: int) -> None:
        repository = self._repository(repository_id)
        self.store.delete(repository_id)
        self.settings.delete_secret(secret_name(repository.url))

    # Catalog

    def open_feed(self, repository_id: int, url: str = "") -> Feed:
        repository = self._repository(repository_id)
        return self._feed(url or repository.url, self._login(repository), repository.url)

    def search(self, repository_id: int, search_url: str, text: str) -> Feed:
        repository = self._repository(repository_id)
        login = self._login(repository)
        if "{searchTerms" not in search_url:
            self._check_online()
            search_url = feed.search_template(*client.get(search_url, login, home=repository.url))
        if "{searchTerms" not in search_url:
            raise ValidationError("A busca deste repositório não funciona no Taskfy.")
        url = search_url.replace("{searchTerms?}", "{searchTerms}")
        url = url.replace("{searchTerms}", quote(text.strip(), safe=""))
        # The other parameters of the template are optional.
        while "{" in url and "}" in url[url.index("{") :]:
            start = url.index("{")
            url = url[:start] + url[url.index("}", start) + 1 :]
        return self._feed(url, login, repository.url)

    def cover(self, repository_id: int, url: str) -> bytes:
        if not url.startswith("data:"):
            self._check_online()
        repository = self._repository(repository_id)
        return client.get(url, self._login(repository), client.MAX_IMAGE_BYTES, home=repository.url)[0]

    def saved_books(self, repository_id: int) -> dict[tuple[str, str], int]:
        return self.store.saved_books(repository_id)

    def read_online(self, repository_id: int, entry: Entry) -> Book:
        """Put a title on the shelf without downloading it."""
        if not entry.pages_url:
            raise ValidationError("Este título não pode ser lido sem baixar.")
        if saved := self.store.saved_books(repository_id).get((entry.id, "online")):
            return self.book_service.get(saved)
        book = self.book_service.add_online(entry.title, entry.author, entry.pages_url)
        self.store.save_source(BookSource(book.id, repository_id, entry.id, 0, entry.page_count))
        return book

    def download(
        self,
        repository_id: int,
        entry: Entry,
        item: Download,
        progress: Callable[[int], object] | None = None,
    ) -> Book:
        if saved := self.store.saved_books(repository_id).get((entry.id, item.kind)):
            return self.book_service.get(saved)
        self._check_online()
        repository = self._repository(repository_id)
        login = self._login(repository)
        temporary = self.book_service.extracted_dir / f"{uuid4().hex}.download"
        try:
            client.download(item.url, temporary, login, progress, home=repository.url)
            if item.kind == "pdf":
                _unpack_pdf(temporary)
            book = self.book_service.add_file(temporary, item.kind, entry.title, entry.author)
        finally:
            temporary.unlink(missing_ok=True)
        pages = pdf_pages.count(Path(book.file_path)) if entry.comic and book.kind == "pdf" else 0
        self.store.save_source(BookSource(book.id, repository_id, entry.id, 0, pages))
        return book

    # Pages

    def opens_as_pages(self, book: Book) -> bool:
        """Whether a PDF was last read by page, or has no text to extract."""
        if book.kind != "pdf":
            return False
        source = self.store.source(book.id)
        if source and source.page_count:
            return True
        try:
            return not pdf_pages.has_text(self.book_service.file_of(book))
        except ValidationError:  # left to the text reader
            return False

    def prefer_text(self, book: Book) -> None:
        if source := self.store.source(book.id):
            source.page_count = 0
            self.store.save_source(source)

    def pages(self, book: Book) -> BookSource:
        """Where the reader stopped, and how many pages there are."""
        source = self.store.source(book.id) or BookSource(book.id, None, "", 0, 0)
        if book.kind == "cbz":
            source.page_count = len(self.book_service.comic_pages(self.book_service.file_of(book)))
        elif book.kind == "pdf":
            source.page_count = pdf_pages.count(self.book_service.file_of(book))
        source.page_index = max(0, min(source.page_index, source.page_count - 1))
        return source

    def page(self, book: Book, index: int) -> bytes:
        if book.kind == "cbz":
            return self.book_service.comic_page(self.book_service.file_of(book), index)
        if book.kind == "pdf":
            return pdf_pages.render(self.book_service.file_of(book), index)
        self._check_online()
        source = self.store.source(book.id)
        repository = self.store.get(source.repository_id) if source and source.repository_id else None
        # Without its repository, a title still opens when the server asks for no password.
        login = self._login(repository) if repository else None
        url = feed.page_url(book.file_path, index)
        return client.get(url, login, client.MAX_IMAGE_BYTES, home=repository.url if repository else url)[0]

    def save_page(self, book: Book, index: int, page_count: int) -> Book:
        updated = self.book_service.update_progress(book.id, round((index + 1) * 100 / page_count))
        source = self.store.source(book.id) or BookSource(book.id, None, "", 0, 0)
        source.page_index, source.page_count = index, page_count
        self.store.save_source(source)
        return updated

    # Helpers

    def _feed(self, url: str, login: client.Login | None, home: str) -> Feed:
        self._check_online()
        if address_keys.MARK in url:
            raise ValidationError(
                "O endereço deste catálogo tinha uma chave, e ela não vai nas cópias de segurança. Remova o catálogo e "
                "adicione de novo com o endereço completo."
            )
        return feed.parse(*client.get(url, login, home=home))

    def _repository(self, repository_id: int) -> ReadingRepository:
        repository = self.store.get(repository_id)
        if not repository:
            raise NotFoundError("Repositório não encontrado.")
        return repository

    def _login(self, repository: ReadingRepository) -> client.Login | None:
        if not repository.username:
            return None
        password = self.settings.get_secret(secret_name(repository.url)) or ""
        return client.Login(repository.url, repository.username, password)

    def _check_online(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para usar repositórios."
            )


def _unpack_pdf(path: Path) -> None:
    """Some sites deliver the PDF inside a ZIP."""
    if not zipfile.is_zipfile(path):
        return
    unpacked = path.with_suffix(".unpacked")
    try:
        with zipfile.ZipFile(path) as archive:
            found = [item for item in archive.infolist() if item.filename.lower().endswith(".pdf")]
            if len(found) != 1 or found[0].file_size > client.MAX_BOOK_BYTES:
                raise ValidationError("O arquivo baixado não tem um PDF que o Taskfy consiga abrir.")
            with archive.open(found[0]) as source, unpacked.open("wb") as target:
                shutil.copyfileobj(source, target, client.CHUNK)
        unpacked.replace(path)
    except (OSError, zipfile.BadZipFile, NotImplementedError, RuntimeError) as exc:
        raise ValidationError("Não foi possível abrir o arquivo baixado.") from exc
    finally:
        unpacked.unlink(missing_ok=True)


def secret_name(url: str) -> str:
    # By address, not by id: a restored backup may give the same id to another server.
    return "repository:" + hashlib.sha256(url.encode("utf-8")).hexdigest()


def _complete_url(text: str) -> str:
    url = text.strip()
    if not url:
        raise ValidationError("Informe o endereço do repositório.")
    if "://" not in url:
        url = f"{'http' if _is_local(url) else 'https'}://{url}"
    try:
        parts = urlsplit(url)
        embedded_login = parts.username is not None
    except ValueError as exc:
        raise ValidationError("O endereço do repositório não é válido.") from exc
    if embedded_login:
        raise ValidationError("Tire o usuário e a senha do endereço e use os campos abaixo.")
    return url


def _is_local(address: str) -> bool:
    """Servers at home rarely have a certificate, so an address without a scheme uses http there."""
    host = address.split("/")[0].rsplit(":", 1)[0]
    try:
        return ipaddress.ip_address(host).is_private
    except ValueError:
        return host == "localhost" or host.endswith(".local") or "." not in host


def _read_set(text: str | None) -> set[str]:
    try:
        return {str(item) for item in json.loads(text or "[]")}
    except (ValueError, TypeError):
        return set()
