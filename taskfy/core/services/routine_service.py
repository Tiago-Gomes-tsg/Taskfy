"""Routines: one touch prepares the computer with the programs, the volume and the wallpaper of the moment.

They belong to this computer, because the programs do. The other devices see and use them through `routine_remote`.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass
from threading import Lock
from uuid import uuid4

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.text import fold
from taskfy.integrations.system import control

logger = logging.getLogger(__name__)
KEPT = "routines"
ICONS = {
    "gamepad": "Jogo",
    "notebook": "Estudo",
    "routine": "Raio",
    "timer": "Foco",
    "music": "Música",
    "tv": "Filme",
    "home": "Casa",
}
# What the first routines suggest. The programs are only marked when this computer has them.
MODELS = (
    {"name": "Modo jogo", "icon": "gamepad", "volume": 70, "programs": ("Steam", "Discord")},
    {"name": "Modo estudo", "icon": "notebook", "volume": 20, "programs": ("Bloco de Notas", "Notepad")},
)
MOST_ROUTINES = 30
MOST_PROGRAMS = 12
WALLPAPER_WAIT = 9.0  # Seconds that Wallpaper Engine has to open.
WALLPAPER_REST = 2.0  # Just opened, it does not take commands yet.


@dataclass(frozen=True, slots=True)
class Routine:
    id: str
    name: str
    icon: str
    programs: tuple[dict, ...]  # Each one with id and name.
    volume: int | None  # None leaves it as it is.
    wallpaper: dict | None  # id and title.

    def summary(self) -> str:
        names = [item["name"] for item in self.programs]
        parts = []
        if names:
            parts.append("Abre " + (f"{', '.join(names[:-1])} e {names[-1]}" if len(names) > 1 else names[0]))
        if self.volume is not None:
            parts.append(f"volume em {self.volume}%")
        if self.wallpaper:
            parts.append(f"papel de parede {self.wallpaper['title']}")
        text = ", ".join(parts)
        return text[:1].upper() + text[1:]


class RoutineService:
    def __init__(self, *, settings, wallpapers):
        self.settings, self.papers = settings, wallpapers
        self._changing = Lock()
        self._running = Lock()

    def routines(self) -> list[Routine]:
        try:
            kept = json.loads(self.settings.get(KEPT) or "[]")
            return [Routine(**item | {"programs": tuple(item["programs"])}) for item in kept]
        except (ValueError, TypeError, KeyError):
            logger.warning("As rotinas guardadas não puderam ser lidas.", exc_info=True)
            return []

    def routine(self, routine_id: str) -> Routine:
        found = next((item for item in self.routines() if item.id == routine_id), None)
        if not found:
            raise NotFoundError("Esta rotina não existe mais.")
        return found

    def programs(self) -> list[dict]:
        """What the Start menu has. It takes about a second."""
        return control.programs()

    def wallpapers(self) -> list[dict]:
        """Empty without Wallpaper Engine."""
        try:
            return [{"id": item.id, "title": item.title} for item in self.papers.wallpapers()]
        except (TaskfyError, OSError):
            return []

    def save(
        self,
        *,
        name: str,
        icon: str = "routine",
        programs: list[str] | tuple[str, ...] = (),
        volume: int | None = None,
        wallpaper: str = "",
        routine_id: str = "",
    ) -> Routine:
        """`programs` and `wallpaper` are ids of what this computer offered, never a path or a command."""
        name = " ".join(name.split())
        if not name or len(name) > 40:
            raise ValidationError("Escreva um nome de até 40 letras.")
        if icon not in ICONS:
            raise ValidationError("Este desenho não existe.")
        if volume is not None and not 0 <= volume <= 100:
            raise ValidationError("O volume vai de 0 a 100.")
        wanted = list(dict.fromkeys(programs))
        if len(wanted) > MOST_PROGRAMS:
            raise ValidationError(f"Uma rotina abre até {MOST_PROGRAMS} programas.")
        if not wanted and volume is None and not wallpaper:
            raise ValidationError("Escolha pelo menos um programa, o volume ou um papel de parede.")
        before = self.routine(routine_id) if routine_id else None
        # What was already in the routine stays, even when the computer does not list it now.
        known = {item["id"]: item for item in (before.programs if before else ())}
        if any(key not in known for key in wanted):
            known |= {item["id"]: item for item in self.programs()}
        if any(key not in known for key in wanted):
            raise NotFoundError("Um destes programas não está mais no menu Iniciar. Escolha de novo.")
        paper = None
        if wallpaper:
            papers = {item["id"]: item for item in self.wallpapers()}
            if before and before.wallpaper:
                papers.setdefault(before.wallpaper["id"], before.wallpaper)
            if not (paper := papers.get(wallpaper)):
                raise NotFoundError("Este papel de parede não está mais no computador.")
        chosen = tuple({"id": key, "name": known[key]["name"]} for key in wanted)
        with self._changing:
            kept = self.routines()
            if any(fold(item.name) == fold(name) and item.id != routine_id for item in kept):
                raise ValidationError("Já existe uma rotina com esse nome.")
            made = Routine(routine_id or uuid4().hex, name, icon, chosen, volume, paper)
            if before:
                kept = [made if item.id == routine_id else item for item in kept]
            elif len(kept) >= MOST_ROUTINES:
                raise ValidationError(f"São até {MOST_ROUTINES} rotinas. Apague uma antes.")
            else:
                kept.append(made)
            self._keep(kept)
        return made

    def remove(self, routine_id: str) -> None:
        with self._changing:
            self._keep([item for item in self.routines() if item.id != routine_id])

    def _keep(self, routines: list[Routine]) -> None:
        self.settings.set(KEPT, json.dumps([asdict(item) for item in routines], ensure_ascii=False))

    def run(self, routine_id: str, screens: int = 1) -> list[str]:
        """Do every step, even when one fails, and answer what did not work. It may take about 12 seconds."""
        routine = self.routine(routine_id)
        if not self._running.acquire(blocking=False):
            raise ValidationError("Outra rotina ainda está preparando o computador. Espere um pouco.")
        try:
            return [*self._sound(routine), *self._open(routine), *self._wallpaper(routine, max(1, screens))]
        finally:
            self._running.release()

    @staticmethod
    def _sound(routine: Routine) -> list[str]:
        if routine.volume is None:
            return []
        try:
            control.set_volume(routine.volume)
            if routine.volume:
                control.set_muted(False)
        except TaskfyError as exc:
            return [f"Volume: {exc}"]
        return []

    def _open(self, routine: Routine) -> list[str]:
        if not routine.programs:
            return []
        problems = []
        # Windows opens a folder, without an error, when the program was removed.
        listed = {item["id"] for item in self.programs()}
        for item in routine.programs:
            if listed and item["id"] not in listed:
                problems.append(f"{item['name']}: não está mais instalado.")
                continue
            try:
                control.open_program(item["id"])
            except TaskfyError as exc:
                problems.append(f"{item['name']}: {exc}")
        return problems

    def _wallpaper(self, routine: Routine, screens: int) -> list[str]:
        if not routine.wallpaper:
            return []
        try:
            if not self.papers.is_open():
                self.papers.open_program()
                end = time.monotonic() + WALLPAPER_WAIT
                while not self.papers.is_open():
                    if time.monotonic() > end:
                        raise TaskfyError("O Wallpaper Engine não abriu a tempo.")
                    time.sleep(0.25)
                time.sleep(WALLPAPER_REST)
            for monitor in range(screens):
                self.papers.use(routine.wallpaper["id"], monitor)
        except (TaskfyError, OSError) as exc:
            return [f"Papel de parede: {exc}"]
        return []
