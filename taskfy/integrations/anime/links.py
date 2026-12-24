"""Recognize a pasted link. Only official sites are accepted."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, unquote, urlsplit

# Official services in Brazil. They open on their own sites, with the user's account.
SERVICES = {
    "crunchyroll.com": "Crunchyroll",
    "netflix.com": "Netflix",
    "primevideo.com": "Prime Video",
    "disneyplus.com": "Disney+",
    "hbomax.com": "HBO Max",
    "max.com": "HBO Max",
    "globoplay.globo.com": "Globoplay",
    "pluto.tv": "Pluto TV",
    "play.mercadolivre.com.br": "Mercado Play",
}
YOUTUBE = ("youtube.com", "youtu.be")
NAME = re.compile(r"[a-z]{2,}(?:-[a-z0-9]+)*|[a-z0-9]+(?:-[a-z0-9]+)+", re.IGNORECASE)
NOT_NAMES = {"series", "watch", "title", "detail", "browse", "video", "videos", "on-demand", "movies", "live-tv"}


@dataclass(frozen=True, slots=True)
class Link:
    kind: str  # playlist, channel, video, service or other
    value: str = ""
    title: str = ""


def classify(url: str) -> Link:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
        query = parse_qs(parts.query)
    except ValueError:
        return Link("other")
    if parts.scheme not in {"http", "https"}:
        return Link("other")
    if any(_belongs(host, site) for site in YOUTUBE):
        return _youtube(host, parts.path, query)
    for site, name in SERVICES.items():
        if _belongs(host, site):
            return Link("service", name, _title(parts.path) or name)
    return Link("other")


def _belongs(host: str, site: str) -> bool:
    return host == site or host.endswith(f".{site}")


def _youtube(host: str, path: str, query: dict[str, list[str]]) -> Link:
    playlist = query.get("list", [""])[0]
    # RD and similar lists are made up by YouTube for each person and cannot be read.
    if re.fullmatch(r"(?:PL|UU|OL|FL)[\w-]+", playlist):
        return Link("playlist", playlist)
    if channel := re.match(r"/channel/(UC[\w-]{22})", path):
        return Link("channel", channel.group(1))
    video = query.get("v", [""])[0]
    if host == "youtu.be":
        video = path.strip("/")
    elif found := re.match(r"/(?:embed|shorts|live)/([\w-]{11})", path):
        video = found.group(1)
    return Link("video", video) if re.fullmatch(r"[\w-]{11}", video) else Link("youtube")


def _title(path: str) -> str:
    """The name of the series, when the address ends with it: /series/G1/one-piece."""
    last = unquote(path.rstrip("/").rsplit("/", 1)[-1])
    if last.lower() in NOT_NAMES or len(last) < 4 or not NAME.fullmatch(last) or "-" not in last:
        return ""
    return last.replace("-", " ").capitalize()
