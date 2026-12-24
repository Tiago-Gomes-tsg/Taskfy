from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, NotFoundError, ValidationError
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.craft import looks, releases, tools
from taskfy.integrations.craft.programs import PROGRAMS, Program

IMAGES = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp", ".gif"}
AUDIO = {".wav", ".aif", ".aiff", ".flac", ".mp3", ".ogg", ".opus", ".m4a", ".aac", ".mp4", ".mkv", ".webm", ".mov"}
VERSION_FILE = "taskfy.json"

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Tool:
    key: str
    title: str
    detail: str
    program: str
    icon: str
    extensions: frozenset[str]
    action: Callable[..., list[Path]]
    minimum: int = 1
    several: bool = True


TOOLS = (
    Tool("pdf_join", "Juntar PDFs", "Une vários arquivos em um só.", "pdfcraft", "plus", frozenset({".pdf"}), tools.pdf_join, 2),
    Tool("pdf_split", "Separar PDF", "Divide em arquivos menores.", "pdfcraft", "copy", frozenset({".pdf"}), tools.pdf_split, several=False),
    Tool("pdf_extract", "Tirar páginas de um PDF", "Cria um PDF só com as páginas que você escolher.", "pdfcraft", "book", frozenset({".pdf"}), tools.pdf_extract, several=False),
    Tool("pdf_shrink", "Diminuir PDF", "Tenta reduzir o tamanho para enviar ou guardar.", "pdfcraft", "download", frozenset({".pdf"}), tools.pdf_shrink),
    Tool("images_to_pdf", "Imagens para PDF", "Cada imagem vira uma página.", "pdfcraft", "image", frozenset(IMAGES), tools.images_to_pdf),
    Tool("images_convert", "Converter imagens", "Troca para JPG, PNG ou WebP e diminui, se quiser.", "photocraft", "image", frozenset(IMAGES | {".psd"}), tools.images_convert),
    Tool("audio_convert", "Converter áudio", "Troca para WAV ou FLAC. Tira também o som de um vídeo.", "soundcraft", "music", frozenset(AUDIO), tools.audio_convert),
)


class InstallCancelled(ValidationError):
    pass


class WorkshopService:
    """Installs and opens the ArtCraft programs, and uses them for quick work on files."""

    def __init__(self, folder: Path, settings: SettingsService):
        self.folder = folder
        self.settings = settings
        self.progress: dict[str, int] = {}  # programs being installed, in percent
        self._cancelled: set[str] = set()
        self._lock = threading.Lock()

    # Programs

    def version(self, key: str) -> str:
        """The installed version, or an empty text."""
        try:
            found = json.loads((self.folder / key / VERSION_FILE).read_text(encoding="utf-8"))
            return str(found["version"]) if self._exe(key).is_file() else ""
        except (OSError, ValueError, LookupError, TypeError):
            return ""

    def newer_versions(self) -> dict[str, str]:
        """Newer versions of the installed programs."""
        self._check_online()
        found = {}
        for key in PROGRAMS:
            if installed := self.version(key):
                newest = releases.latest(key)
                if _number(newest) > _number(installed):
                    found[key] = newest
        return found

    def named_updates(self) -> dict[str, tuple[str, str]]:
        """The same as `newer_versions`, with the name of each program."""
        return {key: (PROGRAMS[key].name, version) for key, version in self.newer_versions().items()}

    def install(self, key: str) -> str:
        self.begin_install(key)
        return self.finish_install(key)

    def begin_install(self, key: str) -> None:
        """Mark the program as being installed. `finish_install` does the slow part."""
        self._program(key)
        self._check_online()
        with self._lock:
            if key in self.progress:
                raise ValidationError("Este programa já está sendo instalado.")
            if not self.progress:
                self._clear_leftovers()
            self.progress[key] = 0
            self._cancelled.discard(key)

    def finish_install(self, key: str) -> str:
        """Download and install, or update. Returns the version."""
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            version = releases.latest(key)
            with tempfile.TemporaryDirectory(prefix=".baixando-", dir=self.folder) as temp:
                package, fresh = Path(temp) / "pacote.zip", Path(temp) / "novo"
                releases.download(key, version, package, lambda percent: self._advance(key, percent))
                releases.unpack(package, fresh, key)
                self._advance(key, 100)
                (fresh / VERSION_FILE).write_text(json.dumps({"version": version}), encoding="utf-8")
                self._replace(key, fresh, Path(temp) / "antigo")
            return version
        except OSError as exc:
            raise ValidationError("Não foi possível gravar o programa. Confira o espaço em disco.") from exc
        finally:
            self.progress.pop(key, None)

    def _check_online(self) -> None:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para baixar programas."
            )

    def cancel_install(self, key: str) -> None:
        self._cancelled.add(key)

    def cancel_all(self) -> None:
        self._cancelled.update(self.progress)

    def _clear_leftovers(self) -> None:
        # Left behind when the computer was turned off during a download.
        for folder in self.folder.glob(".baixando-*"):
            shutil.rmtree(folder, ignore_errors=True)

    def _advance(self, key: str, percent: int) -> None:
        if key in self._cancelled:
            raise InstallCancelled("Instalação cancelada.")
        self.progress[key] = percent

    def _replace(self, key: str, fresh: Path, old: Path) -> None:
        target = self.folder / key
        if target.exists():
            self._move_away(key, old)
        try:
            fresh.rename(target)
        except OSError:
            if old.exists():
                old.rename(target)
            raise

    def _move_away(self, key: str, destination: Path) -> None:
        # Windows refuses to move the folder of a program that is open.
        try:
            (self.folder / key).rename(destination)
        except OSError as exc:
            raise ValidationError(f"Feche o {PROGRAMS[key].name} e tente de novo.") from exc

    def remove(self, key: str) -> None:
        """Erase the program. The user's documents and its settings are elsewhere and stay."""
        self._program(key)
        if not (self.folder / key).exists():
            return
        with tempfile.TemporaryDirectory(prefix=".removendo-", dir=self.folder) as temp:
            self._move_away(key, Path(temp) / key)

    def open(self, key: str, colors: dict[str, str], wanted: Callable[[], bool] = lambda: True) -> subprocess.Popen | None:
        """Start the program with the colours of the theme. The page puts its window inside Taskfy.

        The first time takes some seconds, to find the colours. Nothing starts if it is no longer `wanted`.
        """
        program = self._program(key)
        if not self.version(key):
            raise NotFoundError(f"O {program.name} não está instalado.")
        arguments, variables = [], {}
        try:
            arguments, variables = looks.dress(self.folder, key, colors)
        except (OSError, ValueError):
            logger.warning("O %s vai abrir com as cores dele.", program.name, exc_info=True)
        if not wanted():
            return None
        try:
            return subprocess.Popen(
                [str(self._exe(key)), *arguments], cwd=Path.home(), env={**os.environ, **variables}, close_fds=True
            )
        except OSError as exc:
            raise ValidationError(f"Não foi possível abrir o {program.name}.") from exc

    def change_colors(self, colors: dict[str, str]) -> None:
        """The theme changed. The open programs that can change with it do so."""
        try:
            looks.dress_open(self.folder, colors)
        except OSError:
            logger.warning("Não foi possível passar as cores aos programas.", exc_info=True)

    def follows_live(self, key: str) -> bool:
        return looks.follows_live(self.folder, key)

    # Quick tools

    def run_tool(self, key: str, files: Sequence[Path], **options) -> list[Path]:
        """Run a tool and put the results beside the first file. Originals are never changed."""
        tool = next(item for item in TOOLS if item.key == key)
        if not self.version(tool.program):
            raise NotFoundError(f"Instale o {PROGRAMS[tool.program].name} para usar esta ferramenta.")
        if len(files) < tool.minimum:
            raise ValidationError(f"Escolha pelo menos {tool.minimum} arquivos.")
        for file in files:
            if not file.is_file():
                raise NotFoundError(f"Não encontrei {file.name}.")
        cli = self._exe(tool.program, "-cli")
        with tempfile.TemporaryDirectory(prefix="taskfy-oficina-") as temp:
            made = tool.action(cli, [file.resolve() for file in files], Path(temp), **options)
            try:
                return [_keep(item, files[0].resolve().parent) for item in made]
            except OSError as exc:
                raise ValidationError("Não foi possível gravar na pasta do arquivo original.") from exc

    # Paths

    def _program(self, key: str) -> Program:
        if key not in PROGRAMS:
            raise NotFoundError("Programa desconhecido.")
        return PROGRAMS[key]

    def _exe(self, key: str, suffix: str = "") -> Path:
        return self.folder / key / f"{key}{suffix}.exe"


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdecimal())


def _keep(item: Path, folder: Path) -> Path:
    """Move a result to `folder` under a name that is still free."""
    stem, suffix = (item.name, "") if item.is_dir() else (item.stem, item.suffix)
    target, count = folder / item.name, 2
    while target.exists():
        target = folder / f"{stem} ({count}){suffix}"
        count += 1
    return Path(shutil.move(item, target))
