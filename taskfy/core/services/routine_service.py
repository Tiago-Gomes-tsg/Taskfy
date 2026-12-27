"""Routines: one touch prepares the computer and the house for the moment.

They belong to this computer, because the programs do. The other devices see and use them through `routine_remote`.
"""

from __future__ import annotations

import json
import logging
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from threading import Lock
from uuid import uuid4

from taskfy.core.errors import NotFoundError, TaskfyError, ValidationError
from taskfy.core.text import fold
from taskfy.integrations.discord import DiscordClosedError
from taskfy.integrations.obs import ObsClosedError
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
PROGRAM_WAIT = 15.0  # Seconds that OBS and Discord have, together, when this routine opens them.
PROGRAM_PAUSE = 1.0
MOST_DEVICES = 30
MICS = {"mute": "microfone do Discord desligado", "unmute": "microfone do Discord ligado"}
RECORDS = {"start": "começa a gravar no OBS", "stop": "para a gravação do OBS"}


@dataclass(frozen=True, slots=True)
class Routine:
    id: str
    name: str
    icon: str
    programs: tuple[dict, ...]  # Each one with id and name.
    volume: int | None  # None leaves it as it is.
    wallpaper: dict | None  # id and title.
    # Routines written before these existed do not have them.
    scene: str = ""  # Of OBS.
    record: str = ""  # A key of RECORDS.
    mic: str = ""  # A key of MICS.
    home: tuple[dict, ...] = ()  # Each one with id, name and on.

    def is_quiet(self) -> bool:
        """Whether it only touches the screen and the sound of this computer, and nobody is heard or recorded."""
        return not (self.home or self.record or self.mic == "unmute")

    def summary(self) -> str:
        names = [item["name"] for item in self.programs]
        parts = []
        if names:
            parts.append("Abre " + (f"{', '.join(names[:-1])} e {names[-1]}" if len(names) > 1 else names[0]))
        if self.volume is not None:
            parts.append(f"volume em {self.volume}%")
        if self.wallpaper:
            parts.append(f"papel de parede {self.wallpaper['title']}")
        for on, verb in ((True, "liga"), (False, "desliga")):
            if chosen := [item["name"] for item in self.home if item["on"] == on]:
                parts.append(f"{verb} {', '.join(chosen)}")
        if self.mic:
            parts.append(MICS[self.mic])
        if self.scene:
            parts.append(f"cena {self.scene}")
        if self.record:
            parts.append(RECORDS[self.record])
        text = ", ".join(parts)
        return text[:1].upper() + text[1:]


class RoutineService:
    def __init__(self, *, settings, wallpapers, obs, discord, home):
        self.settings, self.papers = settings, wallpapers
        self.obs, self.discord, self.house = obs, discord, home
        self._changing = Lock()
        self._running = Lock()

    def routines(self) -> list[Routine]:
        try:
            kept = json.loads(self.settings.get(KEPT) or "[]")
            return [
                Routine(
                    **item
                    | {"programs": tuple(item["programs"]), "home": tuple(item.get("home") or ())}
                    | ({} if item.get("icon") in ICONS else {"icon": next(iter(ICONS))})
                )
                for item in kept
            ]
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

    def extras(self) -> dict:
        """What the connected programs and the house offer to a routine. Nothing when they are not connected."""
        try:
            devices = self.house.devices() if self.house.configured() else []
        except TaskfyError:
            devices = []
        return {
            "obs": self.obs.configured(),
            "scenes": (self.obs.state()["scenes"] or self.obs.scenes()) if self.obs.configured() else [],
            "discord": self.discord.configured(),
            "home": [{key: item[key] for key in ("id", "name", "kind")} for item in devices],
        }

    def save(
        self,
        *,
        name: str,
        icon: str = "routine",
        programs: list[str] | tuple[str, ...] = (),
        volume: int | None = None,
        wallpaper: str = "",
        scene: str | None = None,
        record: str | None = None,
        mic: str | None = None,
        home: list[dict] | tuple[dict, ...] | None = None,
        routine_id: str = "",
    ) -> Routine:
        """`programs`, `wallpaper` and `home` are ids of what this computer offered, never a path or a command.

        The last four stay as they were when they are None: an older phone does not know them.
        """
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
        before = self.routine(routine_id) if routine_id else None
        start = before or Routine("", "", "", (), None, None)
        scene, record, mic = (
            old if new is None else new for new, old in ((scene, start.scene), (record, start.record), (mic, start.mic))
        )
        if (record and record not in RECORDS) or (mic and mic not in MICS):
            raise ValidationError("Este passo não existe.")
        if scene and scene != start.scene and scene not in self.obs.scenes():
            raise NotFoundError("Esta cena não está mais no OBS.")
        devices = start.home if home is None else self._devices(home, start.home)
        if not (wanted or volume is not None or wallpaper or scene or record or mic or devices):
            raise ValidationError("Escolha pelo menos uma coisa para a rotina fazer.")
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
            made = Routine(routine_id or uuid4().hex, name, icon, chosen, volume, paper, scene, record, mic, devices)
            if before:
                kept = [made if item.id == routine_id else item for item in kept]
            elif len(kept) >= MOST_ROUTINES:
                raise ValidationError(f"São até {MOST_ROUTINES} rotinas. Apague uma antes.")
            else:
                kept.append(made)
            self._keep(kept)
        return made

    def _devices(self, wanted: list[dict] | tuple[dict, ...], before: tuple[dict, ...]) -> tuple[dict, ...]:
        chosen = {str(item["id"]): bool(item["on"]) for item in wanted}
        if len(chosen) > MOST_DEVICES:
            raise ValidationError(f"Uma rotina muda até {MOST_DEVICES} aparelhos da casa.")
        known = {item["id"]: item["name"] for item in before}
        if any(key not in known for key in chosen):
            known |= {item["id"]: item["name"] for item in self.house.devices()}
        if any(key not in known for key in chosen):
            raise NotFoundError("Um destes aparelhos não está mais no Home Assistant. Escolha de novo.")
        # A scene has nothing to turn off.
        return tuple({"id": key, "name": known[key], "on": on or key.startswith("scene.")} for key, on in chosen.items())

    def remove(self, routine_id: str) -> None:
        with self._changing:
            self._keep([item for item in self.routines() if item.id != routine_id])

    def _keep(self, routines: list[Routine]) -> None:
        self.settings.set(KEPT, json.dumps([asdict(item) for item in routines], ensure_ascii=False))

    def run(self, routine_id: str, screens: int = 1) -> list[str]:
        """Do every step, even when one fails, and answer what did not work. It may take about 45 seconds."""
        routine = self.routine(routine_id)
        if not self._running.acquire(blocking=False):
            raise ValidationError("Outra rotina ainda está preparando o computador. Espere um pouco.")
        try:
            problems = [*self._sound(routine), *self._open(routine)]
            end = time.monotonic() + PROGRAM_WAIT
            problems += [*self._house(routine), *self._wallpaper(routine, max(1, screens))]
            # Recording comes last, so that it starts with everything in place.
            return [*problems, *self._mic(routine, end), *self._obs(routine, end)]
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

    def _house(self, routine: Routine) -> list[str]:
        if not routine.home:
            return []
        try:
            return self.house.turn(list(routine.home))
        except TaskfyError as exc:
            return [f"Casa: {exc}"]

    def _mic(self, routine: Routine, end: float) -> list[str]:
        if not routine.mic:
            return []
        try:
            self._when_open(routine, "discord", end, lambda: self.discord.mute(routine.mic == "mute"))
        except TaskfyError as exc:
            return [f"Microfone do Discord: {exc}"]
        return []

    def _obs(self, routine: Routine, end: float) -> list[str]:
        if routine.scene:
            try:
                self._when_open(routine, "obs", end, lambda: self.obs.use_scene(routine.scene))
            except TaskfyError as exc:
                if routine.record == "start":
                    # Recording another scene could show what the person did not want to.
                    return [f"Cena do OBS: {exc}", "Gravação: não começou, porque a cena não foi trocada."]
                return [f"Cena do OBS: {exc}", *self._record(routine, end)]
        return self._record(routine, end)

    def _record(self, routine: Routine, end: float) -> list[str]:
        if not routine.record:
            return []
        try:
            self._when_open(routine, "obs", end, lambda: self.obs.record(routine.record == "start"))
        except TaskfyError as exc:
            return [f"Gravação: {exc}"]
        return []

    @staticmethod
    def _when_open(routine: Routine, name: str, end: float, act: Callable[[], None]) -> None:
        """A program that this same routine opened needs some seconds before it answers."""
        opened = any(name in fold(item["name"]).split() for item in routine.programs)
        while True:
            try:
                return act()
            except (ObsClosedError, DiscordClosedError):
                if not opened or time.monotonic() > end:
                    raise
            time.sleep(PROGRAM_PAUSE)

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
