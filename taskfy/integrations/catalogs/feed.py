"""Read the catalogs that Taskfy understands: OPDS 1.x feeds and a few known sites."""

from __future__ import annotations

import re
from html import unescape
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs import known_sites
from taskfy.integrations.catalogs.model import Download, Entry, Feed

ATOM = "{http://www.w3.org/2005/Atom}"
PSE = "{http://vaemendis.net/opds-pse/ns}"
STREAM_REL = "http://vaemendis.net/opds-pse/stream"
ACQUISITION_REL = "http://opds-spec.org/acquisition"
FREE_ACQUISITION = {ACQUISITION_REL, f"{ACQUISITION_REL}/open-access"}
FEED_TYPE = "application/atom+xml"
SEARCH_DESCRIPTION = "application/opensearchdescription+xml"
# Links of an entry that lead to other books, or back, instead of into the entry.
OTHER_RELS = {"self", "related", "start", "up", "search", "next", "previous", "alternate"}
KINDS = {
    "application/epub+zip": "epub",
    "application/pdf": "pdf",
    "application/vnd.comicbook+zip": "cbz",
    "application/x-cbz": "cbz",
    "application/zip": "cbz",
}
# Gutenberg points at a search description that does not exist.
GUTENBERG_SEARCH = "https://www.gutenberg.org/ebooks/search.opds/?query="
GUTENBERG_PORTUGUESE = f"{GUTENBERG_SEARCH}l.pt"


class ExtensionRepositoryLink(ValidationError):
    """The link is of a repository of Mihon extensions, which the person adds in another way."""

    def __init__(self):
        super().__init__(
            "Este é um repositório de extensões do Mihon. Extensões são programas de outras pessoas, então só você pode "
            "adicionar, em Estante, Repositórios, Adicionar repositório."
        )


def parse(data: bytes, url: str) -> Feed:
    if known := known_sites.read(data, url):
        return known
    if data.lstrip()[:1] in (b"[", b"{"):
        _reject_json(data, url)
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError) as exc:
        raise ValidationError(
            "Este endereço não é um catálogo OPDS. Procure o link OPDS nas configurações do site ou servidor."
        ) from exc
    if root.tag == f"{ATOM}entry":
        return Feed(_text(root, "title"), (_entry(root, url),))
    if root.tag != f"{ATOM}feed":
        raise ValidationError(
            "Este endereço abre uma página comum, não um catálogo OPDS. Use o link OPDS do site ou servidor."
        )
    next_url = search_url = ""
    for link in root.findall(f"{ATOM}link"):
        rel, kind, href = _link(link, url)
        if rel == "next":
            next_url = href
        elif rel == "search" and ("{searchTerms" in href or kind == SEARCH_DESCRIPTION and not search_url):
            search_url = href
    return Feed(
        _text(root, "title"),
        tuple(_entry(element, url) for element in root.findall(f"{ATOM}entry")),
        next_url,
        _search_of(url, search_url),
    )


def _search_of(url: str, offered: str) -> str:
    if urlsplit(url).netloc != "www.gutenberg.org":
        return offered
    # A search started in the Portuguese shelf stays in it.
    return (f"{GUTENBERG_PORTUGUESE}%20" if url.startswith(GUTENBERG_PORTUGUESE) else GUTENBERG_SEARCH) + "{searchTerms}"


def search_template(data: bytes, url: str) -> str:
    """The feed address inside an OpenSearch description."""
    try:
        root = ElementTree.fromstring(data)
    except (ElementTree.ParseError, ValueError):
        return ""
    for element in root.iter():
        if element.tag.rsplit("}", 1)[-1] == "Url" and element.get("type", "").startswith(FEED_TYPE):
            return urljoin(url, element.get("template", ""))
    return ""


def page_url(template: str, index: int) -> str:
    """The address of a page, counting from 0.

    The template is a list with one address per line, or one address with {pageNumber}.
    {pageNumber:2} pads the number with zeros to two digits.
    """
    if "{pageNumber" not in template:
        return template.split("\n")[index]
    url = re.sub(
        r"\{pageNumber(?::(\d))?\}", lambda match: str(index).zfill(int(match.group(1) or 0)), template
    )
    return url.replace("{maxWidth}", "1600")


def _entry(element: ElementTree.Element, base: str) -> Entry:
    images: dict[str, str] = {}
    downloads: dict[str, Download] = {}
    feed_url = pages_url = ""
    page_count = 0
    for link in element.findall(f"{ATOM}link"):
        rel, kind, href = _link(link, base)
        if not href:
            continue
        if rel == STREAM_REL and "{pageNumber}" in href:
            count = link.get(f"{PSE}count", "")
            if count.isdecimal() and int(count):
                pages_url, page_count = href, int(count)
        elif rel in FREE_ACQUISITION:
            book_kind = KINDS.get(kind) or _kind_from_name(href)
            # The version without images is listed first in Gutenberg.
            if book_kind and (book_kind not in downloads or "noimages" in downloads[book_kind].url):
                downloads[book_kind] = Download(book_kind, href)
        elif rel.startswith(("http://opds-spec.org/image", "http://opds-spec.org/thumbnail")):
            images["small" if "thumbnail" in rel else "large"] = href
        elif kind == FEED_TYPE and rel not in OTHER_RELS and not feed_url:
            feed_url = href
    author = ", ".join(
        name for item in element.findall(f"{ATOM}author") if (name := _text(item, "name"))
    )
    title = _text(element, "title") or "Sem título"
    first_link = feed_url or pages_url or next((item.url for item in downloads.values()), "")
    return Entry(
        id=_text(element, "id") or first_link or title,
        title=title,
        author=author,
        summary=_text(element, "summary") or _text(element, "content"),
        cover_url=images.get("small") or images.get("large", ""),
        feed_url=feed_url,
        downloads=tuple(downloads.values()),
        pages_url=pages_url,
        page_count=page_count,
    )


def _link(link: ElementTree.Element, base: str) -> tuple[str, str, str]:
    href = link.get("href", "").strip()
    kind = link.get("type", "").split(";")[0].strip().lower()
    try:
        address = urljoin(base, href) if href else ""
    except ValueError:
        address = ""
    return link.get("rel", ""), kind, address


def _text(element: ElementTree.Element, name: str) -> str:
    found = element.find(f"{ATOM}{name}")
    if found is None:
        return ""
    text = " ".join(found.itertext())
    if found.get("type") == "html":
        text = unescape(re.sub(r"<[^<>]*>", " ", text[:20_000]))
    return " ".join(text.split())[:600]


def _kind_from_name(url: str) -> str:
    suffix = PurePosixPath(urlsplit(url).path).suffix.lower().removeprefix(".")
    return suffix if suffix in {"epub", "pdf", "cbz"} else ""


def _reject_json(data: bytes, url: str) -> None:
    if b'"pkg"' in data and b'"apk"' in data or b'"signingKeyFingerprint"' in data or url.endswith("index.min.json"):
        raise ExtensionRepositoryLink
    raise ValidationError("Este catálogo usa um formato que o Taskfy não lê. Use um endereço OPDS 1.x.")
