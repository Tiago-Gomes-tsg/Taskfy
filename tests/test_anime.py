from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication
from test_reading_ui import buttons, wait, window  # noqa: F401

from taskfy.app.bootstrap import build_services
from taskfy.app.config import AppConfig
from taskfy.core.database.connection import close_connections
from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.services.anime_service import _secret_name
from taskfy.integrations.anime import links, youtube
from taskfy.integrations.catalogs import client


@pytest.fixture()
def anime(tmp_path):
    return build_services(AppConfig.for_testing(tmp_path / "data")).anime_service


@pytest.fixture()
def folder(tmp_path):
    path = tmp_path / "Meu anime"
    (path / "Temporada 2").mkdir(parents=True)
    for name in ("Ep 10.mkv", "Ep 2.mkv", "Ep 1.mp4", "capa.jpg", "Temporada 2/Ep 1.mkv"):
        (path / name).write_bytes(b"x")
    return path


@pytest.fixture()
def feeds(monkeypatch):
    """Answers of YouTube, by a part of the address."""
    answers: dict[str, str] = {}

    def get(url, *_args, **_kwargs):
        for part, text in answers.items():
            if part in url:
                return text.encode(), url
        raise ValidationError("O repositório não encontrou esta página.")

    monkeypatch.setattr(client, "get", get)
    return answers


def videos_feed(title: str, videos: list[tuple[str, str]], channel: str = "Nuu0GzEy4I1vyyRqnzmWg") -> str:
    entries = "".join(
        f"<entry><yt:videoId>{video}</yt:videoId><title>{name}</title></entry>" for video, name in videos
    )
    return (
        '<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">'
        f"<yt:channelId>{channel}</yt:channelId><title>{title}</title>{entries}</feed>"
    )


@pytest.mark.parametrize(
    ("url", "kind", "value"),
    [
        ("https://www.youtube.com/playlist?list=PLMKnUjPzEtFA", "playlist", "PLMKnUjPzEtFA"),
        ("https://www.youtube.com/watch?v=7Y3qv_4XRGg&list=PLMKnUjPzEtFA", "playlist", "PLMKnUjPzEtFA"),
        ("https://www.youtube.com/watch?v=7Y3qv_4XRGg&list=RD7Y3qv_4XRGg", "video", "7Y3qv_4XRGg"),
        ("https://youtu.be/7Y3qv_4XRGg?t=3", "video", "7Y3qv_4XRGg"),
        ("https://m.youtube.com/@canal", "youtube", ""),
        ("https://www.crunchyroll.com/pt-br/series/GG5/one-piece", "service", "Crunchyroll"),
        ("https://www.netflix.com/title/80107103", "service", "Netflix"),
        ("https://crunchyroll.com.sitepirata.tv/one-piece", "other", ""),
        ("https://notyoutube.com/watch?v=7Y3qv_4XRGg", "other", ""),
        ("ftp://youtube.com/x", "other", ""),
    ],
)
def test_links_are_recognized(url, kind, value):
    link = links.classify(url)
    assert (link.kind, link.value) == (kind, value)


def test_service_title_comes_from_the_address():
    assert links.classify("https://www.crunchyroll.com/pt-br/series/GG5/one-piece").title == "One piece"
    assert links.classify("https://www.netflix.com/title/80107103").title == "Netflix"


def test_unknown_sites_are_refused_without_a_request(anime, feeds):
    with pytest.raises(ValidationError, match="não aceita este site"):
        anime.add("https://animes-gratis.example/naruto")
    with pytest.raises(ValidationError, match="playlist"):
        anime.add("youtube.com/@canal")
    assert not anime.list_series()


def test_folder_keeps_the_order_and_what_was_watched(anime, folder):
    (series,) = anime.add(f'"{folder}"')
    episodes = anime.episodes(series.id)
    assert series.title == "Meu anime"
    assert [item.title for item in episodes] == ["Ep 1", "Ep 2", "Ep 10", "Temporada 2 / Ep 1"]
    assert anime.target(episodes[0].id).in_app

    assert not anime.save_position(episodes[0].id, 5_000, 100_000)
    assert anime.episodes(series.id)[0].position_ms == 5_000
    assert anime.save_position(episodes[0].id, 95_000, 100_000)
    assert anime.get(series.id).watched_count == 1
    assert anime.next_episode(series.id).id == episodes[1].id
    assert anime.next_episode(series.id, episodes[-1].id) is None

    (folder / "Ep 2.mkv").unlink()
    (folder / "Ep 3.mkv").write_bytes(b"x")
    anime.refresh(series.id)
    found = anime.episodes(series.id)
    assert [item.title for item in found] == ["Ep 1", "Ep 3", "Ep 10", "Temporada 2 / Ep 1"]
    assert found[0].watched_at

    with pytest.raises(ValidationError, match="já está"):
        anime.add(str(folder))
    folder.rename(folder.with_name("outra"))
    with pytest.raises(ValidationError):
        anime.refresh(series.id)
    assert len(anime.episodes(series.id)) == 4  # an unplugged disk loses nothing
    with pytest.raises(ValidationError):
        anime.target(found[0].id)


def test_long_playlist_grows_with_the_channel(anime, feeds):
    first = [(f"video{number:06}", f"Luta | EP {number} | Nome") for number in range(1, 16)]
    feeds["playlist_id=PLabc"] = videos_feed("Luta", first)
    feeds["channel_id=UCNuu"] = videos_feed(
        "Canal", [("video000017", "Luta | EP 17 | Fim"), ("outro000001", "Outra | EP 1"), ("video000015", "Luta | EP 15")]
    )
    (series,) = anime.add("https://www.youtube.com/playlist?list=PLabc")
    assert [item.number for item in anime.episodes(series.id)] == [*range(1, 16), 17]
    anime.set_watched(anime.episodes(series.id)[-1].id, True)

    feeds["channel_id=UCNuu"] = videos_feed("Canal", [("video000018", "Luta | EP 18 | Extra")])
    anime.refresh(series.id)
    found = anime.episodes(series.id)
    assert [item.number for item in found][-2:] == [17, 18]
    assert found[-2].watched_at
    target = anime.target(found[0].id)
    assert not target.in_app and target.address.endswith("watch?v=video000001&list=PLabc")


def test_episode_numbers_in_titles():
    video = youtube.Video("x", "Street Fighter II: Victory | EP 23 | O Brilho (Legendado)")
    assert (video.series, video.number) == ("street fighter ii: victory", 23)
    assert youtube.Video("x", "Trailer").number == 0


def test_official_service_is_tracked_by_the_user(anime):
    (series,) = anime.add("crunchyroll.com/series/GG5/one-piece")
    anime.set_episode_count(series.id, 3)
    episodes = anime.episodes(series.id)
    anime.set_watched(episodes[0].id, True)
    anime.set_episode_count(series.id, 5)
    assert (anime.get(series.id).watched_count, anime.get(series.id).episode_count) == (1, 5)
    assert anime.target(episodes[0].id).address == "https://crunchyroll.com/series/GG5/one-piece"
    with pytest.raises(ValidationError):
        anime.set_episode_count(series.id, 0)


def test_offline_mode_blocks_links_but_not_files(anime, folder):
    anime.settings.set_bool("privacy.offline_mode", True)
    with pytest.raises(TaskfyError, match="offline"):
        anime.add("https://www.youtube.com/playlist?list=PLabc")
    (series,) = anime.add(str(folder))
    assert anime.target(anime.episodes(series.id)[0].id).in_app


class Jellyfin(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        sent = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        ok = sent == {"Username": "ana", "Pw": "segredo"}
        self._answer({"User": {"Id": "u1"}, "AccessToken": "chave-de-teste"} if ok else None)

    def do_GET(self):  # noqa: N802
        if 'Token="chave-de-teste"' not in self.headers.get("Authorization", ""):
            self._answer(None)
        elif self.path.startswith("/jf/Items?"):
            self._answer(
                {"Items": [{"Id": "s1", "Name": "Série", "Type": "Series"}, {"Id": "m1", "Name": "Filme", "Type": "Movie"}]}
            )
        else:
            self._answer({"Items": [{"Id": "e1", "Name": "Começo", "ParentIndexNumber": 1, "IndexNumber": 1}]})

    def _answer(self, content: dict | None) -> None:
        body = json.dumps(content or {}).encode()
        self.send_response(200 if content else 401)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


@pytest.fixture()
def server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Jellyfin)
    threading.Thread(target=lambda: server.serve_forever(poll_interval=0.02), daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/jf"
    server.shutdown()
    server.server_close()


def test_own_server(anime, server):
    with pytest.raises(ValidationError):
        anime.add(f"{server}/web/#/home", "ana", "errada")
    movie, series = sorted(anime.add(f"{server}/web/#/home", "ana", "segredo"), key=lambda item: item.title)
    assert (movie.title, movie.episode_count, series.episode_count) == ("Filme", 1, 0)
    anime.refresh(movie.id)
    anime.refresh(series.id)
    (episode,) = anime.episodes(series.id)
    assert episode.title == "T1 E1 · Começo"
    target = anime.target(episode.id)
    assert target.in_app and target.address == f"{server}/Videos/e1/stream?static=true&ApiKey=chave-de-teste"
    close_connections(anime.anime.db_path)  # Everything goes to the file.
    assert b"chave-de-teste" not in anime.anime.db_path.read_bytes()

    anime.remove(series.id)
    assert anime.episodes(movie.id)
    anime.target(anime.episodes(movie.id)[0].id)
    anime.remove(movie.id)
    assert anime.settings.get_secret(_secret_name(server)) is None


def test_page_opens_a_folder_and_marks_episodes(window, folder):  # noqa: F811
    window.show_page("anime")
    page = window.pages["anime"]
    assert buttons(page, "Ver onde assistir")
    page._added([page.service.add_folder(folder)])
    wait(lambda: len(buttons(page, "Assistir")) >= 4)
    page._set_watched(page.service.episodes(page.series.id)[0].id, True)
    wait(lambda: page.series_status.text() == "1 de 4 vistos")

    page.continue_series()
    assert page.current_view() == "player"
    second = page.episode
    assert second.title == "Ep 2"
    page.player.position_saved.emit(5_000, 100_000)
    page.player.finished.emit()  # goes on to the next one
    assert page.episode.title == "Ep 10"
    page.player.back_requested.emit()
    assert page.current_view() == "series"
    assert page.service.get(page.series.id).watched_count == 2

    page.show_view("official")
    QApplication.processEvents()
    assert len(buttons(page, "Adicionar")) == len(page.service.missing_ready())
    page.service.remove(page.series.id)
    page.show_view("library")
    assert not page.service.list_series()
