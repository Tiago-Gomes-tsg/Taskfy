from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import replace
from pathlib import Path
from threading import Event

from taskfy.core.cyber import defenses, lessons, protection, reading, rooms, targets
from taskfy.core.cyber.defenses import Defense
from taskfy.core.cyber.protection import Check
from taskfy.core.cyber.targets import Authorization, Target
from taskfy.core.errors import ValidationError
from taskfy.core.repositories.security_repository import SecurityRepository
from taskfy.core.services.flashcard_service import FlashcardService
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.cyber import defenses as defense_tools
from taskfy.integrations.cyber import network, programs, windows
from taskfy.integrations.cyber.practice import PracticeSite, query_problem

LEARNED_KEY = "security.lessons"
PRACTICE_KEY = "security.practice"
OPENHACK_KEY = "security.openhack_path"
SCRIPT_KINDS = {".py", ".ps1"}
BUNDLED_SCRIPTS = Path(__file__).resolve().parents[2] / "resources" / "scripts"
KINDS = {
    "discover": "Descobrir aparelhos",
    "ports": "Verificar portas",
    "site": "Analisar site",
    **{key: f"Nmap: {name.lower()}" for key, (name, _options, _lesson) in lessons.SCANS.items()},
}


class SecurityService:
    """Protection of this computer and study tools. Every scan needs a declared, permitted target."""

    def __init__(
        self,
        scans: SecurityRepository,
        settings: SettingsService,
        flashcards: FlashcardService,
        scripts_dir: Path,
    ):
        self.scans = scans
        self.settings = settings
        self.flashcards = flashcards
        self.scripts_dir = scripts_dir
        self.stop = Event()
        self.stop_defense = Event()
        self.practice = PracticeSite()
        for kind in ("lesson", "challenge"):
            self._steps(kind)  # So that the other devices see them before this page is opened.

    def protection(self) -> list[Check]:
        return protection.evaluate(windows.collect())

    # Scans

    def target(self, text: str) -> Target:
        target = targets.parse(text)
        if target.place == targets.INTERNET:
            self._need_internet()
        return target

    def network(self) -> str:
        return network.local_network()

    def scan(
        self, kind: str, target: Target, authorization: Authorization | None, progress=lambda _done, _total: None
    ) -> list[Check]:
        """Scan one device. The address was resolved before the person confirmed, and it does not change here."""
        targets.require(authorization, target.address, target.place)
        internet = target.place == targets.INTERNET
        if internet:
            self._need_internet()
        self.stop.clear()
        if kind == "ports":
            ports = reading.COMMON_PORTS
            if not internet:
                ports = sorted({*ports, *reading.FIRST_PORTS})
            result = network.scan_ports(target.address, ports, self.stop, progress, gentle=internet)
        elif kind == "site":
            result = network.check_site(target.url or f"https://{_link_host(target.host)}", target.address, self.stop)
        elif kind in lessons.SCANS:
            result = {"text": self._nmap(kind, target)}
        else:
            raise ValidationError("Ferramenta desconhecida.")
        previous = self.scans.latest(kind, target.host)
        self._remember(kind, target.host, authorization, result)
        checks = self.read(kind, result)
        if kind == "ports" and previous:
            checks.insert(0, _difference(previous["result"], result))
        return checks

    def discover(
        self, text: str, authorization: Authorization | None, progress=lambda _done, _total: None
    ) -> list[Check]:
        found_network = targets.parse_network(text)
        targets.require(authorization, str(found_network), targets.LOCAL)
        self.stop.clear()
        result = network.discover(found_network, self.stop, progress)
        self._remember("discover", str(found_network), authorization, result)
        return self.read("discover", result)

    def read(self, kind: str, result) -> list[Check]:
        if kind == "ports":
            return reading.ports(result)
        if kind == "site":
            return reading.site(result)
        if kind == "discover":
            return reading.devices(result)
        name, options, lesson = lessons.SCANS[kind]
        return [Check("nmap", f"nmap {' '.join(options)}", "unknown", result["text"], lesson)]

    def _nmap(self, kind: str, target: Target) -> str:
        path = programs.find(next(item for item in lessons.PROGRAMS if item.key == "nmap"))
        if not path:
            raise ValidationError("O Nmap não está instalado. O link do site oficial está em Cibersegurança, Guia das ferramentas.")
        return programs.nmap(path, lessons.SCANS[kind][1], target.address, self.stop)

    def _remember(self, kind: str, target: str, authorization: Authorization | None, result) -> None:
        basis, note = (authorization.basis, authorization.note.strip()) if authorization else ("", "")
        self.scans.add(kind, target, basis, note, result)

    def _need_internet(self) -> None:
        if self.settings.get_bool("privacy.offline_mode"):
            raise ValidationError("O modo offline está ligado. Desligue em Configurações para usar a internet.")

    def history(self) -> list[dict]:
        return self.scans.recent()

    def clear_history(self) -> None:
        self.scans.clear()

    # Tools that only look at this computer

    def connections(self) -> list[Check]:
        return reading.connections(windows.connections())

    def password(self, text: str, *, check_leaks: bool) -> list[Check]:
        if not text:
            raise ValidationError("Digite uma senha.")
        checks = reading.password(text)
        if check_leaks:
            self._need_internet()
            checks.append(reading.leaked(network.times_leaked(reading.sha1(text))))
        return checks

    def file(self, path: Path) -> list[Check]:
        try:
            with path.open("rb") as source:
                digest = hashlib.file_digest(source, "sha256").hexdigest()
        except OSError as exc:
            raise ValidationError("Não consegui ler esse arquivo.") from exc
        return reading.file(path.name, digest, windows.signature(path))

    # Study

    def _steps(self, kind: str) -> set[str]:
        # Until 2.19.0 the steps were a setting, which the other devices do not see.
        old = {"lesson": LEARNED_KEY, "challenge": PRACTICE_KEY}[kind]
        if text := self.settings.get(old, ""):
            try:
                found = json.loads(text)
            except json.JSONDecodeError:
                found = []
            if isinstance(found, list):
                self.scans.set_steps(kind, {str(key) for key in found})
            self.settings.set(old, "")
        return self.scans.steps(kind)

    def learned(self) -> set[str]:
        return self._steps("lesson")

    def solved(self) -> set[str]:
        """The challenges of the training site, kept after it is turned off."""
        saved = self._steps("challenge")
        if new := set(self.practice.solved) - saved:
            self.scans.set_steps("challenge", new)
        return saved | new

    def start_practice(self) -> str:
        self.practice.solved |= self.solved()
        return self.practice.start()

    def room_steps(self, room: rooms.Room) -> set[int]:
        """The goals of a room that were reached. The training site tells about its own flaws."""
        kept, solved = self.scans.steps("room"), self.solved()
        return {
            index for index, task in enumerate(room.tasks)
            if (task.challenge in solved if task.challenge else room.step(index) in kept)
        }

    def answer(self, room: rooms.Room, index: int, text: str) -> str:
        """What is wrong with an answer, or nothing when it is right and was kept."""
        task = room.tasks[index]
        if not text.strip():
            return "Escreva a sua resposta."
        if task.check == rooms.QUERY:
            problem = query_problem(text)
        else:
            problem = "" if rooms.right(task, text) else "Ainda não é isso. Tente de novo ou peça uma dica."
        if not problem:
            self.scans.set_steps("room", {room.step(index)})
        return problem

    def set_learned(self, key: str, done: bool) -> None:
        self._steps("lesson")
        self.scans.set_steps("lesson", {key}, done)

    def add_cards(self) -> int:
        return self.flashcards.import_cards(lessons.DECK, list(lessons.CARDS))[1]

    def scripts(self) -> list[Path]:
        """The study scripts, copied once to a folder where they can be changed, and the person's own."""
        self.scripts_dir.mkdir(parents=True, exist_ok=True)
        for source in BUNDLED_SCRIPTS.iterdir():
            copy = self.scripts_dir / source.name
            if source.suffix in SCRIPT_KINDS and not copy.exists():
                shutil.copyfile(source, copy)
        return sorted(path for path in self.scripts_dir.iterdir() if path.suffix.lower() in SCRIPT_KINDS)

    # Protection tools

    def defense_ready(self, defense: Defense) -> bool:
        return bool(defense_tools.find(defense))

    def install_defense(self, defense: Defense) -> None:
        self._need_internet()
        defense_tools.install(defense)

    def remove_defense(self, defense: Defense) -> None:
        defense_tools.remove(defense)

    def exercise(self, defense: Defense) -> Path:
        return defense_tools.prepare(defense, self.scripts_dir.parent / "treino-protecao" / defense.key)

    def exercise_file(self, defense: Defense) -> Path:
        """The file of the exercise that the person changes."""
        return self.exercise(defense) / next(iter(defense.files))

    def defend(self, defense: Defense, folder: Path | None = None) -> list[Check]:
        """Run a tool on a folder, or on its exercise when no folder is given."""
        path = defense_tools.find(defense)
        if not path:
            raise ValidationError(f"{defense.name} não está neste PC.")
        if defense.internet:
            self._need_internet()
        rule = None
        if defense.key == "yara":
            rule = self.exercise_file(defense)
            folder = folder or rule.parent / "arquivos"
        elif defense.files:
            folder = folder or self.exercise(defense)
        if defense.folder and (folder is None or not folder.is_dir()):
            raise ValidationError("Escolha uma pasta que exista.")
        self.stop_defense.clear()
        code, text = defense_tools.run(defense_tools.command(defense, path, folder, rule), self.stop_defense)
        checks = defenses.READERS[defense.key](code, text)
        if defense.key == "secrets" and (folder / ".gitleaksignore").exists():
            checks.append(defenses.IGNORES)
        return [replace(check, value=defenses.shown_inside(check.value, folder)) for check in checks] if folder else checks

    # OpenHack

    def openhack_command(self) -> list[str]:
        return programs.openhack_command(self.settings.get(OPENHACK_KEY, "") or "")

    def choose_openhack(self, path: str) -> None:
        if not programs.openhack_command(path):
            raise ValidationError(
                "Não achei o OpenHack pronto aí. Escolha o programa ou a pasta do código já montada, com o Bun instalado."
            )
        self.settings.set(OPENHACK_KEY, path)

    def start_openhack(self) -> None:
        if not programs.openhack_running():
            programs.start_openhack(self.openhack_command())

    def stop_openhack(self) -> None:
        if programs.openhack_running():
            programs.stop_openhack(self.openhack_command())


def _link_host(host: str) -> str:
    return f"[{host}]" if ":" in host else host


def script_about(path: Path) -> str:
    """The first comment line of a script says what it does."""
    try:
        with path.open(encoding="utf-8-sig", errors="replace") as source:
            first = source.readline()
    except OSError:
        return ""
    return first.lstrip("# ").strip() if first.startswith("#") else ""


def _difference(before: dict, now: dict) -> Check:
    old, new = ({item["port"] for item in result["ports"]} for result in (before, now))
    parts = []
    if opened := sorted(new - old):
        parts.append(f"abriu {', '.join(map(str, opened))}")
    if closed := sorted(old - new):
        parts.append(f"fechou {', '.join(map(str, closed))}")
    why = "Comparar com a última vez mostra o que mudou. Uma porta nova que ninguém abriu de propósito merece investigação."
    return Check("difference", "Desde a última vez", "warn" if opened else "ok", " e ".join(parts) or "nada mudou", why)
