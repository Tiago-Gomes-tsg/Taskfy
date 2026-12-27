"""Speech to text on this computer, with whisper.cpp (MIT). The voice never leaves it."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import wave
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.integrations.catalogs import client

RATE = 16_000  # Samples per second that the model takes, mono and 16 bits.
PROGRAM, MODEL = "whisper-cli.exe", "modelo.bin"
MAX_UNPACKED = 200 * 1024**2
# Words it should expect. Plain letters, because the program reads its options in the old code page of Windows.
HINT = "Conversa com a Irmã Olho, do Taskfy: tarefas, foco, Cadernos, Estante, janelas, programas."
SECONDS = 120  # The longest wait for an answer.
QUIET = 330  # Below this peak (about -40 dB) there was no voice, and the model makes up words.


@dataclass(frozen=True, slots=True)
class Package:
    url: str
    size: int
    sha256: str


# Fixed versions, so the file is always the one that was checked.
RUNNER = Package(
    "https://github.com/ggml-org/whisper.cpp/releases/download/b5907/whisper-bin-x64.zip",
    9_168_428,
    "ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b",
)
WEIGHTS = Package(
    "https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q5_1.bin",
    190_085_487,
    "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb",
)
MEGABYTES = round((RUNNER.size + WEIGHTS.size) / 1e6)


def ready(folder: Path) -> bool:
    return (folder / PROGRAM).is_file() and (folder / MODEL).is_file()


def install(folder: Path, progress: Callable[[int], object]) -> None:
    """Download, check and put in place. `progress` receives the percentage and may raise to give up."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".baixando-voz-", dir=folder.parent) as temp:
        fresh, package = Path(temp) / "novo", Path(temp) / "programa.zip"
        fresh.mkdir()
        fetch(((RUNNER, package), (WEIGHTS, fresh / MODEL)), progress)
        _unpack(package, fresh)
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)


def fetch(items: tuple[tuple[Package, Path], ...], progress: Callable[[int], object]) -> None:
    """Download each package to its place and check it."""
    total, done = sum(item.size for item, _target in items), 0
    for item, target in items:
        before = done
        client.download(
            item.url, target, progress=lambda part, item=item, before=before: progress(
                int((before + item.size * part / 100) * 100 / total)
            )
        )  # fmt: skip
        with target.open("rb") as file:
            if hashlib.file_digest(file, "sha256").hexdigest() != item.sha256:
                raise ValidationError("O arquivo baixado não confere com o original. Nada foi instalado.")
        done += item.size


def _unpack(package: Path, folder: Path) -> None:
    """Only the program and its libraries, which are side by side in the package."""
    try:
        with zipfile.ZipFile(package) as archive:
            names = {Path(item.filename).name: item for item in archive.infolist() if not item.is_dir()}
            if PROGRAM not in names or sum(item.file_size for item in names.values()) > MAX_UNPACKED:
                raise ValidationError("O pacote não tem o programa esperado.")
            for name, item in names.items():
                if name == PROGRAM or name.lower().endswith(".dll"):
                    with archive.open(item) as source, (folder / name).open("wb") as target:
                        shutil.copyfileobj(source, target)
    except zipfile.BadZipFile as exc:
        raise ValidationError("O pacote baixado está danificado. Tente de novo.") from exc


def remove(folder: Path) -> None:
    shutil.rmtree(folder, ignore_errors=True)


def quiet(sound: bytes) -> bool:
    samples = memoryview(sound[: len(sound) // 2 * 2]).cast("h")
    return max((abs(sample) for sample in samples), default=0) < QUIET


def transcribe(folder: Path, sound: bytes, language: str = "pt") -> str:
    """`sound` is 16-bit mono at `RATE`. It is written to a temporary file, erased right after."""
    if not ready(folder):
        raise NotFoundError("O reconhecimento de voz não está instalado.")
    if quiet(sound):
        raise ValidationError("Não ouvi nada. Confira o microfone e tente de novo.")
    with tempfile.TemporaryDirectory(prefix="taskfy-voz-") as temp:
        spoken = Path(temp) / "fala.wav"
        with wave.open(str(spoken), "wb") as file:
            file.setparams((1, 2, RATE, 0, "NONE", ""))
            file.writeframes(sound)
        command = [str(folder / PROGRAM), "-m", model_from(folder, Path(temp)), "-f", spoken.name, "-l", language, "-nt", "-np"]
        command += ["--prompt", HINT, "-ac", str(_context(len(sound) / 2 / RATE))]
        command += ["-t", str(max(1, min(8, (os.cpu_count() or 4) // 2)))]
        try:
            result = subprocess.run(
                command,
                cwd=temp,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=SECONDS,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise ValidationError("Entender a fala demorou demais. Tente uma frase mais curta.") from None
        except OSError as exc:
            raise ValidationError("O reconhecimento de voz não abriu. Remova e instale de novo em Conexões.") from exc
    if result.returncode:
        raise ValidationError("O reconhecimento de voz falhou. Tente de novo.")
    text = clean(result.stdout.decode("utf-8", errors="replace"))
    if not text:
        raise ValidationError("Não entendi a fala. Tente de novo, mais perto do microfone.")
    return text


def _context(seconds: float) -> int:
    """How much the model looks at: 50 steps a second, up to 30 seconds. Short speech takes half the time this way."""
    steps = max(512, int(seconds * 50) + 128)
    return steps + -steps % 64 if steps <= 1408 else 1500


def model_from(folder: Path, place: Path) -> str:
    """The path may have accents, so the program runs beside the recording and gets short names."""
    return os.path.relpath(folder / MODEL, place) if _same_drive(folder, place) else str(folder / MODEL)


def _same_drive(first: Path, second: Path) -> bool:
    return first.drive.casefold() == second.drive.casefold()


def clean(text: str) -> str:
    """Without the notes the model writes about noises, such as [Música] or (risos)."""
    return " ".join(re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|♪", " ", text).split())
