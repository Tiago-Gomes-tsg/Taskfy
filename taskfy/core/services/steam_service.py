from __future__ import annotations

import json
import re
from dataclasses import asdict, replace
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.steam import library
from taskfy.integrations.steam.library import Game

KEY = "steam.api_key"
HIDDEN = "steam.hidden"


class SteamService:
    """The games of the person. The installed ones need no internet; the whole library needs their key."""

    def __init__(self, settings: SettingsService, saved: Path):
        self.settings = settings
        self.saved = saved  # The library as the site last told it.

    def folder(self) -> Path:
        if found := library.find_steam():
            return found
        raise NotFoundError("A Steam não está instalada neste computador.")

    def games(self) -> list[Game]:
        """Installed first, then the ones played last."""
        installed = {game.id: game for game in library.installed_games(self.folder())}
        found = dict(installed)
        for game in self._saved_library():
            here = installed.get(game.id)
            found[game.id] = replace(here, minutes=max(here.minutes, game.minutes)) if here else game
        return sorted(found.values(), key=lambda game: (not game.installed, -game.last_played, game.name.casefold()))

    def _saved_library(self) -> list[Game]:
        try:
            return [Game(**item) for item in json.loads(self.saved.read_text("utf-8"))]
        except (OSError, ValueError, TypeError):
            return []

    def cover(self, game_id: int) -> Path | None:
        return library.cover(self.folder(), game_id)

    # Actions. Steam itself shows what it is doing and asks where to install.

    def play(self, game_id: int) -> None:
        if game_id not in {game.id for game in library.installed_games(self.folder())}:
            raise NotFoundError("Este jogo não está instalado neste computador.")
        library.ask_steam("rungameid", game_id)

    def install(self, game_id: int) -> None:
        library.ask_steam("install", game_id)

    def open_store(self, game_id: int) -> None:
        library.ask_steam("store", game_id)

    def hidden(self) -> set[int]:
        return {int(number) for number in re.findall(r"\d+", self.settings.get(HIDDEN) or "")}

    def set_hidden(self, game_id: int, hidden: bool) -> None:
        numbers = self.hidden() | {game_id} if hidden else self.hidden() - {game_id}
        self.settings.set(HIDDEN, ",".join(map(str, sorted(numbers))))

    # The whole library

    def has_key(self) -> bool:
        return bool(self.settings.get_secret(KEY))

    def connect(self, key: str) -> int:
        """Keep the key when Steam accepts it. Returns how many games came."""
        key = key.strip()
        if not re.fullmatch(r"[0-9A-Fa-f]{32}", key):
            raise ValidationError("A chave da Steam tem 32 letras e números.")
        count = self._fetch(key)
        self.settings.set_secret(KEY, key)
        return count

    def update_library(self) -> int:
        if not (key := self.settings.get_secret(KEY)):
            raise ValidationError("Informe a sua chave da Steam primeiro.")
        return self._fetch(key)

    def disconnect(self) -> None:
        self.settings.delete_secret(KEY)
        self.saved.unlink(missing_ok=True)

    def _fetch(self, key: str) -> int:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para buscar a biblioteca."
            )
        if not (account := library.account(self.folder())):
            raise ValidationError("Entre na sua conta pelo programa da Steam primeiro.")
        games = library.owned_games(key, account)
        if not games:
            raise ValidationError("A Steam não devolveu jogos. Confira se esta chave é da mesma conta.")
        self.saved.write_text(json.dumps([asdict(game) for game in games], ensure_ascii=False), "utf-8")
        return len(games)
