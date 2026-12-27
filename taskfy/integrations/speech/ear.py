"""Notices "Irmã Olho" in the sound of the microphone, on this computer, with Vosk (Apache 2.0).

The rules here are repeated in `Chamado.java`, and a test compares both. Change them together.
"""

from __future__ import annotations

import ctypes
import json
import math
import os
import shutil
import tempfile
import zipfile
from array import array
from collections import deque
from collections.abc import Callable
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.one_thread import one_thread
from taskfy.integrations.speech.whisper import Package, fetch

RATE = 16_000
LIBRARY = "libvosk.dll"
MODEL = "modelo"
RUNNER = Package(
    "https://files.pythonhosted.org/packages/c0/4c/deb0861f7da9696f8a255f1731bb73e9412cca29c4b3888a3fcb2a930a59/vosk-0.3.45-py3-none-win_amd64.whl",
    13_997_596,
    "6994ddc68556c7e5730c3b6f6bad13320e3519b13ce3ed2aa25a86724e7c10ac",
)
WEIGHTS = Package(
    "https://alphacephei.com/vosk/models/vosk-model-small-pt-0.3.zip",
    32_453_112,
    "6e1ce909032e1afa7a88e68a3d628ecafff302bdf195befab308826c395e93b7",
)
MEGABYTES = round((RUNNER.size + WEIGHTS.size) / 1e6)
MAX_UNPACKED = 200 * 1024**2
STEP = RATE // 10  # Samples looked at each time.
# The call and what is said near its sound. Without these neighbours, any "irmã" or "olho" would become the call.
WORDS = (
    "irmã olho", "ei irmã olho", "oi irmã olho", "irmã", "olho", "irmão", "irmãos", "olha", "olhou", "olhava", "olhar",
    "olhos", "minha irmã", "minha irmã olhou", "irmã olha", "irmã olhou", "irmã o", "a irmã", "o olho", "meu irmão",
    "hoje", "irmã hoje", "clima", "lima", "firma", "firme", "firma o olho", "forma", "turma", "uma", "manhã", "amanhã", "imã", "molho", "folho", "filho",
    "velho", "de", "da", "do", "que", "a", "o", "e", "no", "ei", "oi", "olá", "[unk]",
)  # fmt: skip
GREETINGS = {"ei", "oi", "olá", "e", "é"}
SURE = 0.6  # Of each of the two words, from 0 to 1.
TOGETHER = 0.25  # The most seconds between the two words.
APART = 0.2  # The least seconds of silence before them: "minha irmã" is not a call.
WAIT = 4  # Steps heard after the two words, because "olho" may still become "olhou".
FLOOR, OVER = 60.0, 1.8  # A step is sound when it is louder than this, and than the noise of the room by this much.
RISE = 1.003  # How the noise of the room is learned, for each step.
HANG = 6  # Steps still heard after the sound ends.
BEFORE = 4  # Steps from before the sound began.
# The call only counts after a pause, so talk or music that goes on needs no detector until the next pause.
FIRST = 20  # Steps heard after a pause without anything like the call.
LONGEST = 40  # And with it.
PAUSE, JUMP = 0.08, 4.0  # A step this much lower than the sound of now is a pause, and one this much louder is somebody else.
NEAR = "irm"  # What the detector hears first when it is the call.
QUIET = 6000  # Steps with nothing to hear before the detector leaves the memory: ten minutes.


def ready(folder: Path) -> bool:
    return (folder / LIBRARY).is_file() and (folder / MODEL / "final.mdl").is_file()


def install(folder: Path, progress: Callable[[int], object]) -> None:
    """Download, check and put in place. `progress` receives the percentage and may raise to give up."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".baixando-chamada-", dir=folder.parent) as temp:
        fresh, program, model = Path(temp) / "novo", Path(temp) / "programa.zip", Path(temp) / "modelo.zip"
        fetch(((RUNNER, program), (WEIGHTS, model)), progress)
        _unpack(program, fresh, lambda name: name.name if name.suffix.lower() == ".dll" else None)
        _unpack(model, fresh / MODEL, lambda name: Path(*name.parts[1:]))
        if not ready(fresh):
            raise ValidationError("O pacote não tem o programa esperado.")
        shutil.rmtree(folder, ignore_errors=True)
        fresh.rename(folder)


def _unpack(package: Path, folder: Path, place: Callable[[Path], Path | str | None]) -> None:
    try:
        with zipfile.ZipFile(package) as archive:
            files = [item for item in archive.infolist() if not item.is_dir()]
            if sum(item.file_size for item in files) > MAX_UNPACKED:
                raise ValidationError("O pacote não tem o programa esperado.")
            for item in files:
                if not (name := place(Path(item.filename))):
                    continue
                target = folder / name
                if not target.resolve().is_relative_to(folder.resolve()):
                    raise ValidationError("O pacote não tem o programa esperado.")
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(item) as source, target.open("wb") as output:
                    shutil.copyfileobj(source, output)
    except zipfile.BadZipFile as exc:
        raise ValidationError("O pacote baixado está danificado. Tente de novo.") from exc


def is_call(words: list[dict]) -> bool:
    """From the words with `word`, `start`, `end` and `conf`."""
    for at in range(len(words) - 1):
        first, second = words[at], words[at + 1]
        if (first["word"], second["word"]) != ("irmã", "olho"):
            continue
        if second["start"] - first["end"] > TOGETHER or min(first["conf"], second["conf"]) < SURE:
            continue
        if at and words[at - 1]["word"] in GREETINGS:
            at -= 1
        if at and words[at]["start"] - words[at - 1]["end"] < APART:
            continue
        return True
    return False


class Gate:
    """Lets only the beginning of a sound through, so a silent room, a fan or a long talk cost almost nothing."""

    def __init__(self) -> None:
        self.noise: float | None = None
        self._usual = 0.0  # How loud the sound of now is.
        self._left = 0
        self._heard = 0
        self._paused = True
        self._enough = False
        self._before: deque[bytes] = deque(maxlen=BEFORE)

    def feed(self, step: bytes, near: bool = False) -> list[bytes] | None:
        """The steps to listen to now. An empty list is nothing to hear, and None is the moment to conclude.

        `near` tells that what was heard until now may become the call.
        """
        samples = array("h", step)[::4]
        loud = math.sqrt(sum(value * value for value in samples) / max(1, len(samples)))
        self.noise = loud if self.noise is None else min(loud, max(1.0, self.noise) * RISE)
        if loud < max(FLOOR, self.noise * OVER):
            self._paused, self._enough = True, False
            if self._left:
                self._left -= 1
                return [step] if self._left else None
            self._before.append(step)
            return []
        if loud < self._usual * PAUSE:
            self._paused = True
        elif self._paused or loud > self._usual * JUMP:
            self._paused, self._enough = False, False
            self._heard, self._usual = 0, loud
        self._usual += (loud - self._usual) * 0.1
        if self._enough:
            self._before.append(step)
            return []
        self._heard += 1
        if self._heard > (LONGEST if near else FIRST):
            self._enough, self._left = True, 0
            return None
        steps = [step] if self._left else [*self._before, step]
        self._left = HANG
        self._before.clear()
        return steps


class Ear:
    """Used in one thread. `feed` takes 16-bit mono sound at `RATE`, of any size."""

    def __init__(self, folder: Path):
        if not ready(folder):
            raise NotFoundError("O detector da chamada não está instalado.")
        self._folder = folder
        self._vosk = self._recognizer = self._model = None
        self._gate = Gate()
        self._rest = b""
        self._waiting = 0
        self._near = False
        self._quiet = 0

    def _open(self) -> None:
        """Only when there is something to hear: the detector takes about 140 MB."""
        self._vosk = _library(self._folder)
        self._model = self._vosk.vosk_model_new(_plain(self._folder / MODEL))
        if not self._model:
            raise NotFoundError("O detector da chamada não abriu. Desligue e ligue de novo para baixar outra vez.")
        self._recognizer = self._vosk.vosk_recognizer_new_grm(self._model, float(RATE), json.dumps(WORDS, ensure_ascii=False).encode())
        if not self._recognizer:
            self.close()
            raise NotFoundError("O detector da chamada não abriu.")
        self._vosk.vosk_recognizer_set_words(self._recognizer, 1)

    def feed(self, sound: bytes) -> bool:
        called = False
        self._rest += sound
        while len(self._rest) >= STEP * 2:
            step, self._rest = self._rest[: STEP * 2], self._rest[STEP * 2 :]
            called = self._step(step) or called
        return called

    def _step(self, step: bytes) -> bool:
        steps = self._gate.feed(step, self._near)
        if steps is None:
            return self._ended()
        if not steps:
            self._quiet += 1
            if self._quiet == QUIET:
                self.close()
            return False
        self._quiet = 0
        if not self._recognizer:
            self._open()
        for part in steps:
            if self._vosk.vosk_recognizer_accept_waveform(self._recognizer, part, len(part)):
                self._waiting, self._near = 0, False
                if is_call(_words(self._vosk.vosk_recognizer_result(self._recognizer))):
                    return True
            elif self._waiting:
                self._waiting -= 1
                if not self._waiting and self._ended():
                    return True
            else:
                partial = json.loads(self._vosk.vosk_recognizer_partial_result(self._recognizer))["partial"]
                self._near = NEAR in partial
                if "irmã olho" in partial:
                    self._waiting = WAIT
        return False

    def _ended(self) -> bool:
        self._waiting, self._near = 0, False
        return is_call(_words(self._vosk.vosk_recognizer_final_result(self._recognizer)))

    def close(self) -> None:
        if self._recognizer:
            self._vosk.vosk_recognizer_free(self._recognizer)
        if self._model:
            self._vosk.vosk_model_free(self._model)
        self._recognizer = self._model = None


def _words(answer: bytes) -> list[dict]:
    return json.loads(answer).get("result", [])


def _plain(path: Path) -> bytes:
    """The library reads paths in the old code page of Windows. What does not fit there may still have a short name."""
    try:
        return str(path).encode("mbcs" if os.name == "nt" else "utf-8", "strict")
    except UnicodeEncodeError:
        short = ctypes.create_unicode_buffer(1024)
        ctypes.windll.kernel32.GetShortPathNameW(str(path), short, len(short))
        return short.value.encode("mbcs", "replace")


_loaded: dict[Path, ctypes.CDLL] = {}


def _library(folder: Path) -> ctypes.CDLL:
    if folder in _loaded:
        return _loaded[folder]
    if not (folder / LIBRARY).is_file():
        raise NotFoundError("O detector da chamada não está instalado.")
    pointer, text, whole = ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int
    with os.add_dll_directory(str(folder)), one_thread():
        vosk = ctypes.CDLL(str(folder / LIBRARY))
    for name, result, arguments in (
        ("vosk_set_log_level", None, [whole]),
        ("vosk_model_new", pointer, [text]),
        ("vosk_model_free", None, [pointer]),
        ("vosk_recognizer_new_grm", pointer, [pointer, ctypes.c_float, text]),
        ("vosk_recognizer_free", None, [pointer]),
        ("vosk_recognizer_set_words", None, [pointer, whole]),
        ("vosk_recognizer_accept_waveform", whole, [pointer, text, whole]),
        ("vosk_recognizer_partial_result", text, [pointer]),
        ("vosk_recognizer_result", text, [pointer]),
        ("vosk_recognizer_final_result", text, [pointer]),
    ):
        function = getattr(vosk, name)
        function.restype, function.argtypes = result, arguments
    vosk.vosk_set_log_level(-1)
    _loaded[folder] = vosk
    return vosk
