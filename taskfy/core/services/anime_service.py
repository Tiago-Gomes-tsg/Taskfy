from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4

from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.file_validation import VIDEO_EXTENSIONS
from taskfy.core.models.entities import AnimeEpisode, AnimeSeries
from taskfy.core.repositories.anime_repository import AnimeRepository
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.anime import jellyfin, links, youtube
from taskfy.integrations.catalogs import client

MAX_FILES = 2000
MAX_EPISODES = 2000
WATCHED_AT = 0.9  # the end of an episode is the credits
DEVICE = "anime.device_id"
NOT_ACCEPTED = (
    "O Taskfy não aceita este site. Ele abre playlists e vídeos do YouTube, serviços oficiais como Crunchyroll, "
    "Netflix e Pluto TV, pastas do seu computador e o seu servidor Jellyfin. Se este endereço é o do seu "
    "Jellyfin, preencha também o usuário."
)

# Playlists of Anime Sato, the official channel of Sato Company in Brazil. Free, with Portuguese subtitles.
READY = (
    ("Street Fighter II: Victory", "PLMKnUjPzEtFA", "Legendado e dublado"),
    ("Devil May Cry", "PLawMwIG7C-Hw", "Legendado"),
    ("A Cozinha de Fermat", "PLFTSA9bmjox0W6zW3eIYogLIK5vHFIVng", "Legendado"),
    ("Night Head Genesis", "PLFTSA9bmjox050EqmeGncUcMdyG2jKtTq", "Legendado"),
    ("Vampire Hunter: Darkstalkers", "PLFTSA9bmjox3i96ys9DGO0C4Mku8sbBbh", "Legendado"),
)
# (name, address, what to expect)
OFFICIAL_SITES = (
    ("Anime Sato", "https://www.youtube.com/@AnimeSatoOficial", "Grátis, no YouTube. Canal oficial da Sato Company"),
    ("Pluto TV", "https://pluto.tv/br/live-tv", "Grátis, com anúncios e sem cadastro. Canais de anime ao vivo"),
    ("Mercado Play", "https://play.mercadolivre.com.br/", "Grátis, com anúncios. O catálogo de anime varia"),
    ("Crunchyroll", "https://www.crunchyroll.com/pt-br/", "Por assinatura. O maior catálogo de anime"),
    ("Netflix", "https://www.netflix.com/browse/genre/7424", "Por assinatura"),
    ("Prime Video", "https://www.primevideo.com/", "Por assinatura"),
)


@dataclass(frozen=True, slots=True)
class Target:
    """Where an episode plays: in the player of Taskfy, or in the browser."""

    in_app: bool
    address: str


class AnimeService:
    def __init__(self, anime: AnimeRepository, settings: SettingsService):
        self.anime = anime
        self.settings = settings

    # Adding

    def add(self, address: str, username: str = "", password: str = "") -> list[AnimeSeries]:
        """Add what a pasted link or path leads to. A server adds all of its titles."""
        address = address.strip().strip('"')
        if not address:
            raise ValidationError("Cole um link ou escolha uma pasta.")
        if re.match(r"[a-zA-Z]:[\\/]|\\\\|/", address):
            return [self.add_folder(Path(address))]
        if "://" not in address:
            address = f"https://{address}"
        link = links.classify(address)
        if link.kind == "service":
            series = self._create(link.title, "service", address, "")
            self.anime.save_episodes(series.id, [(1, "Episódio 1", f"{address}#1")], remove_missing=False)
            return [self.get(series.id)]
        if link.kind in {"playlist", "channel", "video"}:
            return [self._add_youtube(link)]
        if link.kind == "youtube":
            raise ValidationError("Cole o link de uma playlist ou de um vídeo do YouTube.")
        if username.strip():
            return self._add_server(address, username.strip(), password)
        raise ValidationError(NOT_ACCEPTED)

    def add_folder(self, path: Path) -> AnimeSeries:
        path = path.expanduser().resolve()
        found = _videos(path)
        series = self._create(path.stem if path.is_file() else path.name or str(path), "folder", str(path), "")
        self.anime.save_episodes(series.id, found, remove_missing=True)
        return self.get(series.id)

    def _add_youtube(self, link: links.Link) -> AnimeSeries:
        self._check_new(_youtube_key(link.kind, link.value))
        title, videos = self._read_youtube(link.kind, link.value)
        if not videos:
            raise ValidationError("Não há vídeos públicos neste link.")
        cover = f"https://i.ytimg.com/vi/{videos[0].id}/mqdefault.jpg"
        series = self._create(title, "youtube", _youtube_key(link.kind, link.value), cover)
        self.anime.save_episodes(series.id, _numbered(videos), remove_missing=False)
        return self.get(series.id)

    def _add_server(self, address: str, username: str, password: str) -> list[AnimeSeries]:
        self._check_online()
        parts = urlsplit(address)
        # The address of the browser ends in /web/ and may have a page after it.
        server = f"{parts.scheme}://{parts.netloc}{parts.path.split('/web')[0].rstrip('/')}"
        session = jellyfin.sign_in(server, username, password, self._device())
        found = jellyfin.titles(session, self._device())
        if not found:
            raise ValidationError("Este servidor não tem séries nem filmes para este usuário.")
        self.keep_session(server, session.user_id, session.token)
        added = []
        for title in found:
            key = f"{server}#{title.id}"
            if self.anime.by_url(key):
                continue
            series = self._create(title.name, "jellyfin", key, jellyfin.cover_url(server, title.id))
            if title.is_movie:
                self.anime.save_episodes(series.id, [(1, title.name, title.id)], remove_missing=False)
            added.append(self.get(series.id))
        if not added:
            raise ValidationError("Tudo deste servidor já está na sua lista.")
        return added

    def _create(self, title: str, kind: str, url: str, cover_url: str) -> AnimeSeries:
        self._check_new(url)
        try:
            return self.anime.create((title.strip() or "Sem título")[:200], kind, url, cover_url)
        except sqlite3.IntegrityError as exc:
            raise ValidationError("Isto já está na sua lista.") from exc

    def _check_new(self, url: str) -> None:
        if self.anime.by_url(url):
            raise ValidationError("Isto já está na sua lista.")

    # Library

    def list_series(self) -> list[AnimeSeries]:
        return self.anime.list_all()

    def missing_ready(self) -> list[tuple[str, str, str]]:
        """Official playlists that are not in the list yet: name, link and description."""
        present = {item.url for item in self.anime.list_all()}
        return [
            (name, f"https://www.youtube.com/playlist?list={value}", text)
            for name, value, text in READY
            if _youtube_key("playlist", value) not in present
        ]

    def get(self, series_id: int) -> AnimeSeries:
        series = self.anime.get(series_id)
        if not series:
            raise NotFoundError("Este anime não está mais na lista.")
        return series

    def rename(self, series_id: int, title: str) -> None:
        if not title.strip():
            raise ValidationError("Informe o título.")
        self.anime.rename(series_id, title.strip()[:200])

    def remove(self, series_id: int) -> None:
        """Take a series off the list. Video files are never touched."""
        series = self.get(series_id)
        self.anime.delete(series_id)
        if series.kind == "jellyfin":
            server = series.url.split("#")[0]
            if server not in self.servers():
                self.settings.delete_secret(_secret_name(server))
                if not any(_old_secret_name(other) == _old_secret_name(server) for other in self.servers()):
                    self.settings.delete_secret(_old_secret_name(server))

    def cover(self, series: AnimeSeries) -> bytes:
        self._check_online()
        return client.get(series.cover_url, limit=client.MAX_IMAGE_BYTES, home=series.url if series.kind == "jellyfin" else "https://")[0]

    # Episodes

    def episodes(self, series_id: int) -> list[AnimeEpisode]:
        return self.anime.episodes(series_id)

    def refresh(self, series_id: int) -> None:
        """Look for new episodes at the source."""
        series = self.get(series_id)
        if series.kind == "folder":
            self.anime.save_episodes(series_id, _videos(Path(series.url)), remove_missing=True)
        elif series.kind == "youtube":
            kind, value = series.url.removeprefix("youtube:").split(":", 1)
            if kind != "video":
                videos = self._read_youtube(kind, value)[1]
                # The feed is only a part of the playlist, so what it no longer has stays.
                self.anime.save_episodes(series_id, _numbered(videos), remove_missing=False)
        elif series.kind == "jellyfin":
            self._check_online()
            server, item_id = series.url.split("#", 1)
            found = jellyfin.episodes(self.session(server), item_id, self._device())
            if found:  # a movie has none
                self.anime.save_episodes(
                    series_id,
                    [(number, item.title, item.id) for number, item in enumerate(found, 1)],
                    remove_missing=True,
                )

    def set_episode_count(self, series_id: int, count: int) -> None:
        """Official services do not tell how many episodes there are, so the user does."""
        series = self.get(series_id)
        if series.kind != "service" or not 1 <= count <= MAX_EPISODES:
            raise ValidationError(f"Informe um número de 1 a {MAX_EPISODES}.")
        self.anime.save_episodes(
            series_id,
            [(number, f"Episódio {number}", f"{series.url}#{number}") for number in range(1, count + 1)],
            remove_missing=True,
        )

    def target(self, episode_id: int) -> Target:
        episode = self._episode(episode_id)
        series = self.get(episode.series_id)
        if series.kind == "folder":
            if not Path(episode.address).is_file():
                raise ValidationError("O arquivo não foi encontrado. Ele pode ter mudado de lugar.")
            return Target(True, episode.address)
        self._check_online()
        if series.kind == "jellyfin":
            return Target(True, jellyfin.stream_url(self.session(series.url.split("#")[0]), episode.address))
        if series.kind == "service":
            return Target(False, series.url)
        kind, value = series.url.removeprefix("youtube:").split(":", 1)
        # Inside the playlist, YouTube goes on to the next episode by itself.
        inside = f"&list={value}" if kind == "playlist" else ""
        return Target(False, f"https://www.youtube.com/watch?v={episode.address}{inside}")

    def source_page(self, series: AnimeSeries) -> str:
        """The page of the series on the internet, if it has one."""
        if series.kind == "service":
            return series.url
        if series.kind != "youtube":
            return ""
        kind, value = series.url.removeprefix("youtube:").split(":", 1)
        path = {"playlist": "playlist?list=", "channel": "channel/", "video": "watch?v="}[kind]
        return f"https://www.youtube.com/{path}{value}"

    def set_watched(self, episode_id: int, watched: bool) -> None:
        self.anime.set_watched(episode_id, watched)

    def save_position(self, episode_id: int, position_ms: int, duration_ms: int) -> bool:
        """Keep where the video stopped. Returns whether it counts as watched."""
        if duration_ms > 0 and position_ms >= duration_ms * WATCHED_AT:
            self.anime.set_watched(episode_id, True)
            return True
        self.anime.set_position(episode_id, max(0, position_ms))
        return False

    def next_episode(self, series_id: int, after: int | None = None) -> AnimeEpisode | None:
        """The first one not watched yet, or the one that follows `after`."""
        found = self.anime.episodes(series_id)
        if after is not None:
            ids = [episode.id for episode in found]
            position = ids.index(after) + 1 if after in ids else len(ids)
            return found[position] if position < len(found) else None
        return next((episode for episode in found if not episode.watched_at), None)

    # Helpers

    def _read_youtube(self, kind: str, value: str) -> tuple[str, list[youtube.Video]]:
        self._check_online()
        return {"playlist": youtube.playlist, "channel": youtube.channel, "video": youtube.video}[kind](value)

    def _episode(self, episode_id: int) -> AnimeEpisode:
        episode = self.anime.episode(episode_id)
        if not episode:
            raise NotFoundError("Este episódio não está mais na lista.")
        return episode

    def session(self, server: str) -> jellyfin.Session:
        saved = json.loads(self.settings.get_secret(_secret_name(server)) or "{}")
        if not saved and not any(
            other != server and _old_secret_name(other) == _old_secret_name(server) for other in self.servers()
        ):
            saved = json.loads(self.settings.get_secret(_old_secret_name(server)) or "{}")
        if not saved or saved.get("server", server) != server:
            raise ValidationError("Entre de novo no servidor: cole o endereço dele com o usuário e a senha.")
        return jellyfin.Session(server, user_id=saved["user_id"], token=saved["token"])

    def keep_session(self, server: str, user_id: str, token: str) -> None:
        self.settings.set_secret(_secret_name(server), json.dumps({"user_id": user_id, "token": token, "server": server}))

    def servers(self) -> set[str]:
        return {item.url.split("#")[0] for item in self.anime.list_all() if item.kind == "jellyfin"}

    def _device(self) -> str:
        """A random name for this installation, which Jellyfin asks for."""
        device = self.settings.get(DEVICE)
        if not device:
            device = uuid4().hex
            self.settings.set(DEVICE, device)
        return device

    def _check_online(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para usar links."
            )


def _youtube_key(kind: str, value: str) -> str:
    return f"youtube:{kind}:{value}"


def _secret_name(server: str) -> str:
    return "jellyfin:" + hashlib.sha256(server.encode()).hexdigest()


def _old_secret_name(server: str) -> str:
    """Two servers could have the same one, so it is only read when a single server has it."""
    return "jellyfin:" + re.sub(r"[^a-z0-9]+", "-", server.lower())


def _numbered(videos: list[youtube.Video]) -> list[tuple[int, str, str]]:
    """Use the number in the title when all the videos have one."""
    by_title = bool(videos) and all(video.number for video in videos)
    return [
        (video.number if by_title else index, video.title, video.id) for index, video in enumerate(videos, 1)
    ]


def _videos(path: Path) -> list[tuple[int, str, str]]:
    if path.is_file():
        files = [path] if path.suffix.lower() in VIDEO_EXTENSIONS else []
    elif path.is_dir():
        files = [item for item in path.rglob("*") if item.suffix.lower() in VIDEO_EXTENSIONS and item.is_file()]
    else:
        raise ValidationError("Esta pasta não foi encontrada.")
    if not files:
        raise ValidationError("Não há vídeos nesta pasta.")
    root = path if path.is_dir() else path.parent
    files.sort(key=lambda item: _natural_order(str(item.relative_to(root))))
    return [
        (number, str(item.relative_to(root).with_suffix("")).replace("\\", " / "), str(item))
        for number, item in enumerate(files[:MAX_FILES], 1)
    ]


def _natural_order(name: str) -> list[tuple[int, int, str]]:
    """Sort "2.mkv" before "10.mkv"."""
    parts = re.split(r"(\d+)", name.lower())
    return [(0, int(part), "") if part.isdecimal() else (1, 0, part) for part in parts if part]
