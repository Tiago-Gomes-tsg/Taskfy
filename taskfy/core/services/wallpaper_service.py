from __future__ import annotations

import random
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.integrations import wallpaper_engine as engine
from taskfy.integrations.steam import library
from taskfy.integrations.wallpaper_engine import Wallpaper


class WallpaperService:
    """The person's Wallpaper Engine: what is installed, and the commands it takes."""

    def _places(self) -> tuple[Path, Path]:
        steam = library.find_steam()
        folder = engine.find_folder(steam)
        if not steam or not folder:
            raise NotFoundError("O Wallpaper Engine não está instalado neste computador.")
        return steam, folder

    def wallpapers(self) -> list[Wallpaper]:
        return engine.wallpapers(*self._places())

    def current(self, monitor: int = 0) -> str:
        """The id of the wallpaper in use, or an empty text when it is not in the list."""
        steam, folder = self._places()
        path = engine.current(folder, monitor)
        if not path:
            return ""
        here = path.resolve().parent
        return next((item.id for item in engine.wallpapers(steam, folder) if item.project.parent.resolve() == here), "")

    def is_open(self) -> bool:
        return engine.running(self._places()[1]) is not None

    def open_program(self) -> None:
        engine.start(self._places()[1])

    def use(self, wallpaper_id: str, monitor: int = 0) -> None:
        steam, folder = self._places()
        found = next((item for item in engine.wallpapers(steam, folder) if item.id == wallpaper_id), None)
        if not found:
            raise NotFoundError("Este papel de parede não está mais no computador.")
        engine.open_wallpaper(folder, found.project, monitor)

    def use_random(self, monitor: int = 0) -> Wallpaper:
        now = self.current(monitor)
        others = [item for item in self.wallpapers() if item.id != now]
        if not others:
            raise ValidationError("Não há outro papel de parede para sortear.")
        chosen = random.choice(others)
        self.use(chosen.id, monitor)
        return chosen

    def command(self, name: str) -> None:
        """play, pause, stop, mute or unmute. The program does not tell which of them is on."""
        if name not in engine.SIMPLE:
            raise ValidationError("O Wallpaper Engine não conhece esta ação.")
        engine.command(self._places()[1], name)
