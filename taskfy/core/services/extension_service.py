"""Reading with extensions made for Mihon. The person chooses every repository and every extension.

What comes from the extensions has addresses under HOST, a name that never exists on the internet. The first part of
the path is the mark of this computer, because the numbers of series and chapters are only valid here.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
from collections import OrderedDict
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlencode, urlsplit

from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.text import fold
from taskfy.integrations.agents.local_model import roomy_folder
from taskfy.integrations.catalogs.extension_engine import ExtensionEngine
from taskfy.integrations.catalogs.model import Entry, Feed

HOST = "extensoes.invalid"
NAME = "Extensões do Mihon"
FOLDER = "reading.extensions.folder"
MARK = "marca.txt"
FOLDER_NAME = "leitor de extensões"
KEPT_CHAPTERS = 30
_LINK = re.compile(r"/(index(\.min)?\.(json|pb)|repo\.json)$", re.IGNORECASE)


@dataclass(frozen=True, slots=True)
class Extension:
    package: str
    name: str
    language: str
    version: str
    installed: bool
    has_update: bool
    adult: bool
    store: str = ""


@dataclass(frozen=True, slots=True)
class Store:
    name: str
    url: str


def repository_link(text: str) -> str:
    """The address of a repository of extensions, or nothing when the text is not one. Mihon also uses links of its own."""
    text = text.strip().strip("<>\"'\u200b\ufeff").strip()
    try:
        parts = urlsplit(text)
        if parts.scheme.lower() in {"tachiyomi", "mihon", "aniyomi"} and parts.netloc == "add-repo":
            text = parse_qs(parts.query).get("url", [""])[0]
            parts = urlsplit(text)
            return _raw(text) if parts.scheme in {"http", "https"} and parts.hostname else ""
        if "://" not in text:
            if not _LINK.search(parts.path):
                return ""
            if "." not in text.split("/")[0]:  # Only the end of a link, such as repo/index.pb.
                raise ValidationError("Este link está incompleto. Cole o link inteiro, começando com https://.")
            text = f"https://{text}"
            parts = urlsplit(text)
        return _raw(text) if parts.scheme in {"http", "https"} and _LINK.search(parts.path) else ""
    except ValueError:
        return ""


def _raw(url: str) -> str:
    """GitHub shows a page about the file at /blob/, and the file itself at /raw/."""
    return re.sub(r"^(https?://(?:www\.)?github\.com/[^/]+/[^/]+)/blob/", r"\1/raw/", url, flags=re.IGNORECASE)


def is_ours(url: str) -> bool:
    return url.startswith(f"http://{HOST}/")


class ExtensionService:
    def __init__(self, settings: SettingsService, data_dir: Path, engine: ExtensionEngine | None = None):
        self.settings = settings
        self.data_dir = data_dir
        self.engine = engine or ExtensionEngine()
        self._pages: OrderedDict[int, list[str]] = OrderedDict()
        self._pages_lock = threading.Lock()
        self._home = ""

    # The program

    def folder(self) -> Path:
        # A copy restored in another computer brings the address of a folder that is not there.
        if (chosen := self.settings.get(FOLDER)) and self.engine.ready(Path(chosen)):
            return Path(chosen)
        return roomy_folder(self.data_dir / FOLDER_NAME, FOLDER_NAME)

    def ready(self) -> bool:
        return self.engine.ready(self.folder())

    def install(self) -> bool:
        self._check_online()
        folder = self.folder()
        installed = self.engine.install(folder)
        if installed:
            self.settings.set(FOLDER, str(folder))  # Another disk may have more space one day.
        return installed

    def remove(self) -> None:
        folder = self.folder()
        self.engine.remove(folder, MARK)
        self.settings.set(FOLDER, "")
        self._home = ""

    def home(self) -> str:
        """The address of the repository that shows the sources of this computer."""
        if self._home:
            return self._home
        if not self.ready():
            return f"http://{HOST}/nenhum/"
        file = self.folder() / MARK  # Beside the numbers it stands for, and not in the backup.
        if not file.is_file():
            file.write_text("".join(secrets.choice("abcdefghijkmnpqrstuvwxyz") for _ in range(10)), encoding="ascii")
        self._home = f"http://{HOST}/{file.read_text(encoding='ascii').strip()}/"
        return self._home

    # Repositories and extensions

    def stores(self) -> list[Store]:
        found = self._ask("{extensionStores{nodes{name indexUrl}}}")["extensionStores"]["nodes"]
        return [Store(str(item["name"]), str(item["indexUrl"])) for item in found]

    def add_store(self, url: str) -> Store:
        query = "mutation($url:String!){addExtensionStore(input:{indexUrl:$url}){extensionStore{name indexUrl}}}"
        try:
            added = self._ask(query, {"url": url})["addExtensionStore"]["extensionStore"]
        except ValidationError as exc:
            raise ValidationError(
                "Não consegui ler este repositório. Confira o link e a internet: ele costuma terminar em index.pb, repo.json "
                "ou index.min.json."
            ) from exc
        return Store(str(added["name"]), str(added["indexUrl"]))

    def remove_store(self, url: str) -> None:
        self._ask("mutation($url:String!){removeExtensionStore(input:{indexUrl:$url}){clientMutationId}}", {"url": url})

    def extensions(self) -> list[Extension]:
        """What the repositories offer now, and what is installed."""
        fields = "pkgName name lang versionName isInstalled hasUpdate contentWarning storeIndexUrl"
        found = self._ask(f"mutation{{fetchExtensions(input:{{}}){{extensions{{{fields}}}}}}}")
        items = [
            Extension(
                str(item["pkgName"]), str(item["name"]), str(item["lang"]), str(item["versionName"]), bool(item["isInstalled"]),
                bool(item["hasUpdate"]), item["contentWarning"] not in (None, "SAFE"), str(item["storeIndexUrl"] or ""),
            )
            for item in (found.get("fetchExtensions") or {}).get("extensions") or []
            # The reader of files of the program itself. Taskfy has its own.
            if not str(item["pkgName"]).endswith(".localsource")
        ]  # fmt: skip
        return sorted(items, key=lambda item: (not item.installed, fold(item.name), item.language))

    def change(self, package: str, action: str) -> None:
        if action not in {"install", "update", "uninstall"}:
            raise ValidationError("Ação desconhecida.")
        self._check_online()
        query = (
            "mutation($id:String!){updateExtension(input:{id:$id,patch:{" + action + ":true}}){extension{pkgName isInstalled}}}"
        )
        self._ask(query, {"id": package})

    # What the catalog shows

    def feed(self, url: str) -> Feed:
        kind, number, query = self._place(url)
        if not kind:
            return self._sources()
        if kind == "fonte":
            return self._titles(number, query)
        if kind == "serie":
            return self._chapters(number)
        raise ValidationError("Endereço inválido.")

    def _sources(self) -> Feed:
        nodes = self._ask("{sources{nodes{id displayName lang iconUrl}}}")["sources"]["nodes"]
        home = self.home()
        entries = [
            Entry(
                id=f"fonte-{item['id']}", title=str(item["displayName"]), summary=f"Idioma: {item['lang']}",
                cover_url=self._picture_url(item["iconUrl"]), feed_url=f"{home}fonte/{item['id']}",
            )
            for item in nodes
            if str(item["id"]) != "0"  # Files of the program itself.
        ]  # fmt: skip
        return Feed(NAME, tuple(sorted(entries, key=lambda item: fold(item.title))))

    def _titles(self, source: int, query: dict[str, str]) -> Feed:
        text, page = query.get("busca", "").strip(), max(1, int(query["pagina"]) if query.get("pagina", "").isdecimal() else 1)
        wanted = {"source": str(source), "type": "SEARCH" if text else "POPULAR", "page": page, "query": text or None}
        found = self._ask(
            "mutation($source:LongString!,$type:FetchSourceMangaType!,$page:Int!,$query:String){fetchSourceManga("
            "input:{source:$source,type:$type,page:$page,query:$query}){hasNextPage mangas{id title author thumbnailUrl}}}",
            wanted,
        )["fetchSourceManga"]
        here = f"{self.home()}fonte/{source}"
        entries = tuple(
            Entry(
                id=f"serie-{item['id']}", title=str(item["title"] or "Sem título"), author=str(item["author"] or ""),
                cover_url=self._picture_url(item["thumbnailUrl"]), feed_url=f"{self.home()}serie/{item['id']}",
            )
            for item in found["mangas"]
        )  # fmt: skip
        following = f"{here}?{urlencode({'busca': text, 'pagina': page + 1}, quote_via=quote)}" if found["hasNextPage"] else ""
        return Feed("Busca" if text else "Populares", entries, following, f"{here}?busca={{searchTerms}}")

    def _chapters(self, series: int) -> Feed:
        found = self._ask(
            "mutation($id:Int!){fetchChapters(input:{mangaId:$id}){chapters{id name scanlator uploadDate sourceOrder}}}", {"id": series}
        )["fetchChapters"]["chapters"]  # fmt: skip
        about = self._ask("query($id:Int!){manga(id:$id){title author}}", {"id": series})["manga"]
        entries = [self._chapter(item, about) for item in sorted(found, key=lambda item: -int(item["sourceOrder"]))]
        return Feed(str(about["title"]), tuple(entries))

    def _chapter(self, item: dict, about: dict) -> Entry:
        details = [text for text in (_day(item.get("uploadDate")), str(item.get("scanlator") or "")) if text]
        return Entry(
            id=f"capitulo-{item['id']}",
            title=str(item["name"] or "Capítulo"),
            author=str(about["author"] or ""),
            summary=", ".join(details),
            pages_url=f"{self.home()}capitulo/{item['id']}/{{pageNumber}}",
            series=str(about["title"] or ""),
        )

    # Pages

    def page_count(self, pages_url: str) -> int:
        return len(self._pages_of(self._chapter_id(pages_url)))

    def picture(self, url: str) -> tuple[bytes, str]:
        """A page of a chapter or a cover, and its type."""
        self._check_online()
        parts = urlsplit(url)
        kind, number, query = self._place(url)
        if kind == "figura":
            path = query.get("de", "")
            if not re.fullmatch(r"/api/v1/(manga/\d+/thumbnail|extension/icon/[\w.%+-]+)(\?[\w=&%.+-]*)?", path):
                raise ValidationError("Endereço inválido.")
            return self.engine.picture(self.folder(), path)
        index = parts.path.rsplit("/", 1)[-1]
        if kind != "capitulo" or not index.isdecimal():
            raise ValidationError("Endereço inválido.")
        pages = self._pages_of(number)
        if int(index) >= len(pages):
            raise NotFoundError("Esta página não existe mais na fonte.")
        return self.engine.picture(self.folder(), pages[int(index)])

    def _pages_of(self, chapter: int) -> list[str]:
        with self._pages_lock:
            if chapter in self._pages and self.engine.running():
                self._pages.move_to_end(chapter)
                return self._pages[chapter]
        found = self._ask("mutation($id:Int!){fetchChapterPages(input:{chapterId:$id}){pages}}", {"id": chapter})
        pages = [str(page) for page in (found.get("fetchChapterPages") or {}).get("pages") or []]
        if not pages:
            raise ValidationError("A fonte não devolveu nenhuma página deste capítulo.")
        with self._pages_lock:
            self._pages[chapter] = pages
            while len(self._pages) > KEPT_CHAPTERS:
                self._pages.popitem(last=False)
        return pages

    def following(self, pages_url: str) -> Entry | None:
        """The chapter after this one. When two groups translated the same one, the same group is preferred."""
        chapter = self._chapter_id(pages_url)
        found = self._ask(
            "query($id:Int!){chapter(id:$id){id sourceOrder chapterNumber scanlator manga{title author chapters{nodes{"
            "id name scanlator uploadDate sourceOrder chapterNumber}}}}}",
            {"id": chapter},
        )["chapter"]
        later = [item for item in found["manga"]["chapters"]["nodes"] if item["sourceOrder"] > found["sourceOrder"]]
        if (number := found["chapterNumber"]) is not None and number >= 0:
            later = [item for item in later if item["chapterNumber"] is None or item["chapterNumber"] != number]
        if not later:
            return None
        first = min(later, key=lambda item: item["sourceOrder"])
        same = [
            item for item in later
            if item["scanlator"] == found["scanlator"] and item["chapterNumber"] == first["chapterNumber"]
        ]  # fmt: skip
        return self._chapter(same[0] if same else first, found["manga"])

    # Helpers

    def _chapter_id(self, url: str) -> int:
        kind, number, _query = self._place(url)
        if kind != "capitulo":
            raise ValidationError("Endereço inválido.")
        return number

    def _place(self, url: str) -> tuple[str, int, dict[str, str]]:
        """The kind of page, its number and what comes after the question mark."""
        home = self.home()
        if not url.startswith(home):
            raise NotFoundError("Este título foi aberto com as extensões de outro computador.")
        parts = urlsplit(url[len(home) :])
        query = {name: values[0] for name, values in parse_qs(parts.query).items()}
        if not parts.path:
            return "", 0, query
        match = re.fullmatch(r"(fonte|serie|capitulo|figura)/(\d{1,20})(/[^/]+)?", parts.path)
        if not match:
            raise ValidationError("Endereço inválido.")
        return match.group(1), int(match.group(2)), query

    def _picture_url(self, path: object) -> str:
        return f"{self.home()}figura/0?{urlencode({'de': path})}" if path else ""

    def _ask(self, query: str, values: dict | None = None) -> dict:
        self._check_online()
        try:
            return self.engine.ask(self.folder(), query, values)
        except json.JSONDecodeError as exc:
            raise ValidationError("O leitor de extensões respondeu algo que o Taskfy não entende.") from exc

    def _check_online(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para usar as extensões."
            )


def _day(moment: object) -> str:
    try:
        value = int(str(moment))
        return datetime.fromtimestamp(value / 1000, UTC).strftime("%d/%m/%Y") if value > 0 else ""
    except (ValueError, OSError, OverflowError):
        return ""
