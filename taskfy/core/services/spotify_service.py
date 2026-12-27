from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import quote

from taskfy.core.errors import (
    IntegrationUnavailableError,
    SecretStorageError,
    TaskfyError,
    ValidationError,
)
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations import spotify
from taskfy.integrations.spotify import NoDeviceError, SignedOutError

logger = logging.getLogger(__name__)
CLIENT_ID = "spotify.client_id"
# To bring a Client ID already filled in, put it here. Each person registers their own app at Spotify.
OWN_CLIENT_ID = ""
TOKENS = "spotify.tokens"
LIKED = "liked"
PERIODS = {"short_term": "4 semanas", "medium_term": "6 meses", "long_term": "1 ano"}
OPENING_SECONDS = 20


@dataclass(frozen=True, slots=True)
class Item:
    """A track, an episode, a playlist or an artist, as Spotify describes it."""

    uri: str
    title: str
    detail: str = ""
    cover: str = ""
    link: str = ""
    duration: int = 0
    played_at: str = ""


@dataclass(frozen=True, slots=True)
class Playing:
    item: Item | None
    playing: bool
    position: int
    device: str
    device_id: str
    volume: int | None
    shuffle: bool
    repeat: str


class SpotifyService:
    """Plays through the person's own Spotify program, so everything counts in their account.

    Spotify's policy does not let an AI agent control it: do not offer these actions to the agent.
    """

    def __init__(self, settings: SettingsService):
        self.settings = settings
        self._client: spotify.Client | None = None
        self._lock = threading.RLock()

    # Account

    def connected(self) -> bool:
        return self._load() is not None

    def client_id(self) -> str:
        return self.settings.get(CLIENT_ID) or OWN_CLIENT_ID

    def connect(self, client_id: str, stopped: Callable[[], bool] = lambda: False) -> None:
        """Opens the browser and waits, so it must run outside the interface."""
        client_id = client_id.strip()
        if not re.fullmatch(r"[0-9a-fA-F]{32}", client_id):
            raise ValidationError("O Client ID tem 32 letras e números. Ele aparece na página do seu app no Spotify.")
        self._check_online()
        tokens = spotify.sign_in(client_id, stopped)
        with self._lock:
            self.settings.set(CLIENT_ID, client_id)
            self._client = self._new_client(client_id, tokens)
            self.settings.set_secret(TOKENS, json.dumps(tokens))

    def disconnect(self) -> None:
        """Forget the access. The Client ID stays, because it is not a secret and connecting again needs it."""
        with self._lock:
            self._client = None
            self.settings.delete_secret(TOKENS)

    def _new_client(self, client_id: str, tokens: dict) -> spotify.Client:
        def keep(fresh: dict) -> None:
            with self._lock:
                # An access renewed while the person disconnected must not come back.
                if self._client is client:
                    self.settings.set_secret(TOKENS, json.dumps(fresh))

        client = spotify.Client(client_id, tokens, keep)
        return client

    def _load(self) -> spotify.Client | None:
        with self._lock:
            if self._client is None and self.client_id():
                try:
                    saved = json.loads(self.settings.get_secret(TOKENS) or "null")
                except (ValueError, SecretStorageError):
                    saved = None
                if saved:
                    self._client = self._new_client(self.client_id(), saved)
            return self._client

    def _check_online(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para usar o Spotify."
            )

    def _call(self, method: str, path: str, body: dict | None = None, **query) -> dict:
        self._check_online()
        client = self._load()
        if not client:
            raise SignedOutError("Conecte a sua conta do Spotify primeiro.")
        try:
            return client.call(method, path, query, body)
        except SignedOutError:
            self.disconnect()
            raise

    # Player

    def playing(self) -> Playing | None:
        """What plays now, on whichever device. None when nothing is open."""
        data = self._call("GET", "/me/player", additional_types="track,episode")
        device = data.get("device")
        if not device:
            return None
        return Playing(
            _item(data.get("item")),
            bool(data.get("is_playing")),
            int(data.get("progress_ms") or 0),
            str(device.get("name") or ""),
            str(device.get("id") or ""),
            device.get("volume_percent") if device.get("supports_volume", True) else None,
            bool(data.get("shuffle_state")),
            str(data.get("repeat_state") or "off"),
        )

    def devices(self) -> list[tuple[str, str]]:
        found = self._call("GET", "/me/player/devices").get("devices") or []
        return [(str(item["id"]), str(item["name"])) for item in found if item.get("id") and not item.get("is_restricted")]

    def play(self, uris: list[str] | None = None, *, context: str = "", start: str = "") -> None:
        """Without anything, goes on from where it stopped. Opens the Spotify program when none is open."""
        body: dict = {}
        if context:
            body["context_uri"] = context
        elif uris:
            body["uris"] = uris[:100]
        if start and body:
            body["offset"] = {"uri": start}
        try:
            self._call("PUT", "/me/player/play", body)
        except NoDeviceError:
            self._call("PUT", "/me/player/play", body, device_id=self._open_device())

    def _open_device(self) -> str:
        if not (found := self._find_device()):
            open_program()
            limit = time.monotonic() + OPENING_SECONDS
            while not (found := self._find_device()):
                if time.monotonic() > limit:
                    raise NoDeviceError("Abra o Spotify neste computador e tente de novo.")
                time.sleep(1.5)
        return found

    def _find_device(self) -> str:
        """This computer first. A speaker or a phone should not start playing by surprise."""
        found = self._call("GET", "/me/player/devices").get("devices") or []
        name = (os.environ.get("COMPUTERNAME") or "").casefold()
        usable = [item for item in found if item.get("id") and not item.get("is_restricted") and item.get("type") == "Computer"]
        usable.sort(key=lambda item: str(item.get("name", "")).casefold() != name)
        return str(usable[0]["id"]) if usable else ""

    def pause(self) -> None:
        self._call("PUT", "/me/player/pause")

    def next(self) -> None:
        self._call("POST", "/me/player/next")

    def previous(self) -> None:
        self._call("POST", "/me/player/previous")

    def seek(self, position_ms: int) -> None:
        self._call("PUT", "/me/player/seek", position_ms=max(0, int(position_ms)))

    def set_volume(self, percent: int) -> None:
        self._call("PUT", "/me/player/volume", volume_percent=max(0, min(100, int(percent))))

    def set_shuffle(self, on: bool) -> None:
        self._call("PUT", "/me/player/shuffle", state="true" if on else "false")

    def move_to(self, device_id: str) -> None:
        self._call("PUT", "/me/player", {"device_ids": [device_id]})

    def add_to_queue(self, uri: str) -> None:
        self._call("POST", "/me/player/queue", uri=uri)

    # Library

    def is_liked(self, uri: str) -> bool:
        return (self._call("GET", "/me/library/contains", uris=uri).get("items") or [False])[0] is True

    def set_liked(self, uri: str, liked: bool) -> None:
        self._call("PUT" if liked else "DELETE", "/me/library", uris=uri)

    def playlists(self) -> list[Item]:
        return self._pages("/me/playlists", 200, _item)

    def tracks(self, playlist: str) -> list[Item]:
        """Tracks of a playlist, by its address, or the liked ones."""
        if playlist == LIKED:
            return self._pages("/me/tracks", 200, lambda row: _item(row.get("track")))
        identity = quote(playlist.rsplit(":", 1)[-1], safe="")
        return self._pages(f"/playlists/{identity}/items", 200, lambda row: _item(row.get("item") or row.get("track")))

    def _pages(self, path: str, limit: int, read: Callable[[dict], Item | None]) -> list[Item]:
        found: list[Item] = []
        for offset in range(0, limit, 50):
            data = self._call("GET", path, limit=50, offset=offset)
            found += [item for row in data.get("items") or [] if row and (item := read(row))]
            if not data.get("next"):
                break
        return found

    def search(self, text: str) -> list[Item]:
        if not text.strip():
            return []
        data = self._call("GET", "/search", q=text.strip()[:200], type="track", limit=10)
        return _items((data.get("tracks") or {}).get("items"))

    # As Spotify sends them. Its policy does not allow other statistics to be computed from them.

    def top(self, kind: str, period: str) -> list[Item]:
        if kind not in ("tracks", "artists") or period not in PERIODS:
            raise ValidationError("O Spotify não tem este ranking.")
        return _items(self._call("GET", f"/me/top/{kind}", time_range=period, limit=50).get("items"))

    def recent(self) -> list[Item]:
        rows = self._call("GET", "/me/player/recently-played", limit=50).get("items") or []
        return [item for row in rows if (item := _item(row.get("track"), str(row.get("played_at") or "")))]


def open_program() -> None:
    try:
        os.startfile("spotify:")  # type: ignore[attr-defined]
    except (OSError, AttributeError) as exc:
        raise TaskfyError("O programa do Spotify não está instalado neste computador.") from exc


def _items(rows: list | None) -> list[Item]:
    return [item for row in rows or [] if (item := _item(row))]


def _item(data: dict | None, played_at: str = "") -> Item | None:
    if not isinstance(data, dict) or not data.get("uri") or not data.get("name"):
        return None
    artists = ", ".join(str(artist["name"]) for artist in data.get("artists") or [] if artist.get("name"))
    owner = data.get("show") or data.get("owner") or {}
    images = data.get("images") or (data.get("album") or data.get("show") or {}).get("images") or []
    # From the largest to the smallest. The middle one is enough for a list.
    cover = images[len(images) // 2].get("url") if images else ""
    return Item(
        str(data["uri"]),
        str(data["name"]),
        artists or str(owner.get("name") or owner.get("display_name") or ""),
        str(cover or ""),
        str((data.get("external_urls") or {}).get("spotify") or ""),
        int(data.get("duration_ms") or 0),
        played_at,
    )
