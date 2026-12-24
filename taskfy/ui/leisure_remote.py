"""Steam, Wallpaper Engine and Spotify of this computer, used from the other devices of the person.

Only screens with buttons may call the Spotify addresses: its policy forbids control by an AI or by voice.
"""

from __future__ import annotations

import base64
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from threading import Lock
from time import sleep

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QGuiApplication, QImageReader

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.services.spotify_service import LIKED
from taskfy.ui.control_remote import ALLOWED, ControlDoor
from taskfy.ui.door import Door, number

PICTURE = QSize(240, 360)
PICTURES_AT_ONCE = 24
KEPT_PICTURES = 300
SPOTIFY_DELAY = 0.4  # Spotify takes a moment to tell the new state.


def small_picture(path: Path) -> str:
    """JPEG in base64, or an empty text. Of an animated picture, the first frame."""
    reader = QImageReader(str(path))
    reader.setDecideFormatFromContent(True)
    size = reader.size()
    if size.isValid() and (size.width() > PICTURE.width() or size.height() > PICTURE.height()):
        reader.setScaledSize(size.scaled(PICTURE, Qt.AspectRatioMode.KeepAspectRatio))
    image = reader.read()
    if image.isNull():
        return ""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPG", 78)
    return base64.b64encode(bytes(buffer.data())).decode("ascii")


def _text(data: dict, name: str, limit: int = 300) -> str:
    return str(data.get(name) or "")[:limit]


def _spotify_uri(data: dict, name: str) -> str:
    uri = _text(data, name)
    if not uri.startswith("spotify:"):
        raise ValidationError("Pedido inválido: música.")
    return uri


class LeisureDoor(Door):
    """Nothing here touches the interface, so it all runs in the threads of the connection."""

    allowed_key = ALLOWED
    refusal = ControlDoor.refusal

    def __init__(self, services, parent=None):
        super().__init__(services.settings_service, parent)
        self.steam = services.steam_service
        self.papers = services.wallpaper_service
        self.spotify = services.spotify_service
        self._pictures: OrderedDict[tuple, str] = OrderedDict()
        self._pictures_lock = Lock()
        self._liked = ("", False)
        for method, path, handler in (
            ("GET", "/controle/jogos", self._games),
            ("POST", "/controle/jogos", self._game),
            ("GET", "/controle/papeis", self._papers),
            ("POST", "/controle/papeis", self._paper),
            ("POST", "/controle/figuras", self._show_pictures),
            ("GET", "/controle/spotify", self._player),
            ("POST", "/controle/spotify", self._play),
            ("POST", "/controle/spotify/lista", self._list),
        ):
            services.link.routes.add(method, path, self._away(handler))

    # Steam

    def _games(self, _request) -> dict:
        hidden = self.steam.hidden()
        return {"games": [asdict(game) for game in self.steam.games() if game.id not in hidden]}

    def _game(self, request) -> dict:
        data = request.json()
        action, game_id = _text(data, "action"), number(data.get("id"), "jogo")
        run = {"play": self.steam.play, "install": self.steam.install, "store": self.steam.open_store}.get(action)
        if not run:
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        if game_id not in {game.id for game in self.steam.games()}:
            raise NotFoundError("Este jogo não está mais na lista. Atualize e tente de novo.")
        run(game_id)
        return {}

    # Wallpaper Engine

    def _papers(self, request) -> dict:
        return self._paper_state(number(request.query.get("monitor", 0), "tela"))

    def _paper_state(self, monitor: int) -> dict:
        return {
            "wallpapers": [
                {"id": item.id, "title": item.title, "kind": item.kind} for item in self.papers.wallpapers()
            ],
            "used": self.papers.current(monitor),
            "open": self.papers.is_open(),
            "screens": len(QGuiApplication.screens()),
        }

    def _paper(self, request) -> dict:
        data = request.json()
        action, monitor = _text(data, "action"), number(data.get("monitor", 0), "tela")
        if action == "use":
            self.papers.use(_text(data, "id"), monitor)
        elif action == "random":
            self.papers.use_random(monitor)
        elif action == "start":
            self.papers.open_program()
        else:
            self.papers.command(action)
        return self._paper_state(monitor)

    # Pictures of both

    def _show_pictures(self, request) -> dict:
        data = request.json()
        kind, wanted = _text(data, "kind"), data.get("ids")
        if not isinstance(wanted, list):
            raise ValidationError("Pedido inválido: figuras.")
        wanted = [str(item) for item in wanted[:PICTURES_AT_ONCE]]
        if kind == "game":
            paths = {item: self.steam.cover(number(item, "jogo")) for item in wanted}
        elif kind == "wallpaper":
            known = {item.id: item.preview for item in self.papers.wallpapers()}
            paths = {item: known.get(item) for item in wanted}
        else:
            raise ValidationError("Pedido inválido: figuras.")
        return {"pictures": {item: self._picture(path) if path else "" for item, path in paths.items()}}

    def _picture(self, path: Path) -> str:
        try:
            key = (path, path.stat().st_mtime_ns)
        except OSError:
            return ""
        with self._pictures_lock:
            if key in self._pictures:
                self._pictures.move_to_end(key)
                return self._pictures[key]
        made = small_picture(path)
        with self._pictures_lock:
            self._pictures[key] = made
            while len(self._pictures) > KEPT_PICTURES:
                self._pictures.popitem(last=False)
        return made

    # Spotify

    def _player(self, _request=None) -> dict:
        if not self.spotify.connected():
            return {"connected": False, "playing": None}
        now = self.spotify.playing()
        if not now:
            return {"connected": True, "playing": None}
        liked = False
        if now.item:
            if self._liked[0] != now.item.uri:
                self._liked = (now.item.uri, self.spotify.is_liked(now.item.uri))
            liked = self._liked[1]
        return {"connected": True, "playing": {**asdict(now), "liked": liked}}

    def _play(self, request) -> dict:
        data = request.json()
        action, value = _text(data, "action"), data.get("value")
        simple: dict[str, Callable[[], None]] = {
            "pause": self.spotify.pause,
            "next": self.spotify.next,
            "previous": self.spotify.previous,
        }
        if action in simple:
            simple[action]()
        elif action == "play":
            self._start(data)
        elif action == "seek":
            self.spotify.seek(number(value, "posição"))
        elif action == "volume":
            self.spotify.set_volume(number(value, "volume"))
        elif action == "shuffle":
            self.spotify.set_shuffle(bool(value))
        elif action == "like":
            uri = _spotify_uri(data, "uri")
            self.spotify.set_liked(uri, bool(value))
            self._liked = (uri, bool(value))
        elif action == "queue":
            self.spotify.add_to_queue(_spotify_uri(data, "uri"))
        elif action == "move":
            self.spotify.move_to(_text(data, "value"))
        else:
            raise ValidationError("Este computador não conhece esta ação. Atualize o Taskfy dele.")
        sleep(SPOTIFY_DELAY)
        return self._player()

    def _start(self, data: dict) -> None:
        start = _spotify_uri(data, "start") if data.get("start") else ""
        if data.get("context"):
            self.spotify.play(context=_spotify_uri(data, "context"), start=start)
            return
        uris = data.get("uris")
        if uris is not None and not (
            isinstance(uris, list) and all(isinstance(uri, str) and uri.startswith("spotify:") for uri in uris)
        ):
            raise ValidationError("Pedido inválido: música.")
        self.spotify.play(uris or None, start=start)

    def _list(self, request) -> dict:
        data = request.json()
        kind, value = _text(data, "list"), _text(data, "value")
        if kind == "devices":
            return {"devices": [{"id": key, "name": name} for key, name in self.spotify.devices()]}
        if kind == "playlists":
            found = self.spotify.playlists()
        elif kind == "tracks":
            found = self.spotify.tracks(value if value == LIKED else _spotify_uri(data, "value"))
        elif kind == "search":
            found = self.spotify.search(value)
        elif kind == "recent":
            found = self.spotify.recent()
        elif kind == "top":
            found = self.spotify.top("tracks", value or "short_term")
        else:
            raise ValidationError("Este computador não conhece esta lista. Atualize o Taskfy dele.")
        return {"items": [asdict(item) for item in found]}
