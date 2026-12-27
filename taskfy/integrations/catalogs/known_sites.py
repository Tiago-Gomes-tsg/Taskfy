"""Sites without an OPDS catalog, whose authors allow their works to be read or copied freely."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from html import unescape
from pathlib import PurePosixPath
from urllib.parse import quote, urljoin, urlsplit

from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs.model import Download, Entry, Feed

FIRST_NUMBER = re.compile(r"\d+")


def read(data: bytes, url: str) -> Feed | None:
    """The catalog of a known site, or None when the address is not one of them."""
    parts = urlsplit(url)
    for host, path, reader in READERS:
        if parts.hostname == host and parts.path.startswith(path):
            try:
                return reader(data, url)
            except (ValueError, KeyError, TypeError, AttributeError) as exc:
                raise ValidationError("Este site mudou de formato e o Taskfy não conseguiu ler a lista.") from exc
    return None


def _pepper_and_carrot(data: bytes, url: str) -> Feed:
    entries = []
    for episode in json.loads(data):
        name = str(episode["name"])
        match = re.fullmatch(r"ep(\d+)_([\w.,'&!-]+)", name)
        if not match:
            continue
        language = "pt" if "pt" in episode["translated_languages"] else "en"
        number = match.group(1)
        image = urljoin(url, f"{name}/low-res/{language}_Pepper-and-Carrot_by-David-Revoy_E{number}")
        entries.append(
            Entry(
                id=name,
                title=f"Episódio {int(number)}: {match.group(2).replace('-', ' ')}",
                author="David Revoy",
                summary="Quadrinho livre, licença Creative Commons Atribuição 4.0. peppercarrot.com",
                cover_url=f"{image}.jpg",
                pages_url=f"{image}P{{pageNumber:2}}.jpg",
                # Page 0 is the title strip and is not part of the total.
                page_count=int(episode["total_pages"]) + 1,
            )
        )
    return Feed("Pepper&Carrot", tuple(entries))


def _homem_grilo(data: bytes, url: str) -> Feed:
    entries = []
    for comic in json.loads(data):
        pages = [
            f"https://homemgrilo.com/{path}"
            # The page points at a copy on another server, which often answers that it does not exist.
            for path in re.findall(
                r'data-orig-file="https://[^"\s]*?homemgrilo\.com/(wp-content/uploads/[^"\s?]+)',
                comic["content"]["rendered"],
            )
        ]
        if not pages:
            continue
        entries.append(
            Entry(
                id=f"homem-grilo-{comic['id']}",
                title=_plain(comic["title"]["rendered"]),
                author="Cadu Simões",
                summary="Licença Creative Commons Atribuição-CompartilhaIgual 4.0. homemgrilo.com",
                cover_url=pages[0],
                pages_url="\n".join(pages),
                page_count=len(pages),
            )
        )
    return Feed("Homem-Grilo", tuple(entries))


def _black_jack(data: bytes, url: str) -> Feed:
    """The volumes on the author's page. His terms ask for the title and the author's name to be shown."""
    found = set(re.findall(r'href="(dl/(?:enbj\d{3}|\d{3}bj)\.zip)"', data.decode("utf-8", "replace")))
    entries = []
    for path in sorted(found, key=lambda name: ("enbj" not in name, name)):
        english = "enbj" in path
        number = int(FIRST_NUMBER.search(path).group())
        entries.append(
            Entry(
                id=path,
                title=f"Give My Regards to Black Jack, volume {number}"
                if english
                else f"ブラックジャックによろしく, volume {number}",
                author="SHUHO SATO" if english else "佐藤秀峰",
                summary=f"{'Em inglês' if english else 'Em japonês'}. Cerca de 400 MB, pode demorar. Distribuído pelo autor.",
                cover_url=urljoin(url, f"img/img-free-{number - 1}.png"),
                downloads=(Download("pdf", urljoin(url, path)),),
                comic=True,
            )
        )
    if not entries:
        raise ValueError("no volumes")
    return Feed("Give My Regards to Black Jack", tuple(entries))


def _archive_list(data: bytes, url: str) -> Feed:
    entries = []
    for item in json.loads(data)["response"]["docs"]:
        name = quote(str(item["identifier"]), safe="")
        entries.append(
            Entry(
                id=name,
                title=str(item["title"]),
                author=str(item.get("creator", "")),
                summary="Publicado pelo autor no Internet Archive",
                cover_url=f"https://archive.org/services/img/{name}",
                feed_url=f"https://archive.org/metadata/{name}",
            )
        )
    entries.sort(key=lambda entry: entry.title.casefold())
    return Feed("Internet Archive", tuple(entries))


def _archive_item(data: bytes, url: str) -> Feed:
    item = json.loads(data)
    about = item["metadata"]
    name = quote(str(about["identifier"]), safe="")
    entries = []
    for file in item["files"]:
        kind = PurePosixPath(file["name"]).suffix.lower().removeprefix(".")
        if kind not in {"pdf", "epub", "cbz"} or file.get("source") != "original":
            continue
        entries.append(
            Entry(
                id=f"{name}/{file['name']}",
                title=str(about["title"]),
                author=str(about.get("creator", "")),
                summary=_plain(str(about.get("description", "")))[:600],
                cover_url=f"https://archive.org/services/img/{name}",
                downloads=(Download(kind, f"https://archive.org/download/{name}/{quote(file['name'])}"),),
                comic=True,
            )
        )
    return Feed(str(about["title"]), tuple(entries))


def _plain(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^<>]*>", " ", html[:20_000])).split())


READERS: tuple[tuple[str, str, Callable[[bytes, str], Feed]], ...] = (
    ("www.peppercarrot.com", "/0_sources/episodes", _pepper_and_carrot),
    ("homemgrilo.com", "/wp-json/wp/v2/comic", _homem_grilo),
    ("densho810.com", "/free/", _black_jack),
    ("archive.org", "/advancedsearch.php", _archive_list),
    ("archive.org", "/metadata/", _archive_item),
)
