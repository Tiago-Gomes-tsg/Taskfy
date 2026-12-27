"""The speech of a whole video or recording as text with its times. Everything happens on this computer."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import threading
import wave
from collections.abc import Callable
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.integrations.speech import whisper

PART = 5 * 60  # Seconds heard at a time. Stopping loses at most one part.
SLOWEST = 20  # Times the length of a part before it is given up.
MOST_HOURS = 12
SUBTITLES = (".srt", ".vtt")
_LINE = re.compile(r"\[(\d+):(\d\d):(\d\d)[.,]\d+ --> [^\]]*\]\s*(.*)")
_CUE = re.compile(r"(?:(\d+):)?(\d\d):(\d\d)[.,]\d{3}\s+-->")
LOW_PRIORITY = 0x00004000 if sys.platform == "win32" else 0  # Below normal: the computer stays usable.

Said = list[tuple[int, str]]  # Second in which it starts, and what is said.


def subtitles(path: Path) -> Said:
    """The subtitles beside the video, such as `Aula 1.srt` or `Aula 1.pt.vtt`. Reading them takes no time."""
    return next((read_subtitles(file) for file in subtitle_files(path)), [])


def subtitle_files(path: Path) -> list[Path]:
    try:
        beside = sorted(path.parent.iterdir())
    except OSError:
        return []
    names = [file for file in beside if file.suffix.lower() in SUBTITLES]
    return [file for file in names if file.stem == path.stem or file.stem.startswith(path.stem + ".")]


def read_subtitles(file: Path) -> Said:
    if file.stat().st_size > 20_000_000:
        raise ValidationError(f"A legenda {file.name} é grande demais.")
    data = file.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    found, second, last = [], None, ""
    for line in text.splitlines():
        if cue := _CUE.search(line):
            second = int(cue[1] or 0) * 3600 + int(cue[2]) * 60 + int(cue[3])
            continue
        line = whisper.clean(re.sub(r"<[^>]*>|\{[^}]*\}", "", line))
        # Some sites repeat the last line in the next one.
        if second is not None and line and not line.isdigit() and line != last:
            found.append((second, line))
            last = line
    return found


def soundtrack(path: Path, target: Path, stop: threading.Event) -> float:
    """Write the sound of the file as 16 kHz mono WAV and tell its length in seconds. Call it from any thread."""
    from PySide6.QtCore import QEventLoop, QTimer, QUrl
    from PySide6.QtMultimedia import QAudioDecoder, QAudioFormat

    wanted = QAudioFormat()
    wanted.setSampleRate(whisper.RATE)
    wanted.setChannelCount(1)
    wanted.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    loop, decoder, problem = QEventLoop(), QAudioDecoder(), []
    written = 0
    with wave.open(str(target), "wb") as file:
        file.setparams((1, 2, whisper.RATE, 0, "NONE", ""))

        def read() -> None:
            nonlocal written
            while decoder.bufferAvailable():
                data = bytes(decoder.read().constData())
                written += len(data)
                file.writeframesraw(data)
            if written > MOST_HOURS * 3600 * whisper.RATE * 2:
                problem.append("long")
                loop.quit()

        def failed(*_about) -> None:
            problem.append("error")
            loop.quit()

        decoder.setAudioFormat(wanted)
        decoder.bufferReady.connect(read)
        decoder.finished.connect(loop.quit)
        decoder.error.connect(failed)
        watch = QTimer()
        watch.timeout.connect(lambda: loop.quit() if stop.is_set() else None)
        watch.start(200)
        decoder.setSource(QUrl.fromLocalFile(str(path)))
        decoder.start()
        loop.exec()
        watch.stop()
        if not problem and not stop.is_set():
            read()
        decoder.stop()
        decoder.deleteLater()
    if "long" in problem:
        raise ValidationError(f"“{path.name}” passa de {MOST_HOURS} horas. Divida o vídeo em partes.")
    if not written and not stop.is_set():
        raise ValidationError(f"“{path.name}” não tem som que o Taskfy consiga ler.")
    return written / 2 / whisper.RATE


def transcribe(
    folder: Path, path: Path, stop: threading.Event, heard: Said, start: int, keep: Callable[[Said, int, float], object]
) -> Said:
    """`heard` and `start` come from an earlier try. `keep` receives what was heard until then, up to which second and the length."""
    if not whisper.ready(folder):
        raise NotFoundError("Para entender vídeos, instale o reconhecimento de voz em Agente, Conexões.")
    said = list(heard)
    with tempfile.TemporaryDirectory(prefix="taskfy-aula-") as temp:
        whole = Path(temp) / "tudo.wav"
        length = soundtrack(path, whole, stop)
        with wave.open(str(whole), "rb") as sound:
            while start < length and not stop.is_set():
                sound.setpos(min(start * whisper.RATE, sound.getnframes()))
                piece = sound.readframes(PART * whisper.RATE)
                if not whisper.quiet(piece):
                    said += [(start + second, text) for second, text in _hear(folder, Path(temp), piece, stop)]
                if stop.is_set():
                    break
                start += PART
                keep(said, start, length)
    return said


def _hear(folder: Path, temp: Path, piece: bytes, stop: threading.Event) -> Said:
    part = temp / "parte.wav"
    with wave.open(str(part), "wb") as file:
        file.setparams((1, 2, whisper.RATE, 0, "NONE", ""))
        file.writeframes(piece)
    # Greedy search takes half the time of the usual one, and a class has context enough. Any language is recognized.
    command = [str(folder / whisper.PROGRAM), "-m", whisper.model_from(folder, temp), "-f", part.name, "-l", "auto", "-np", "-bs", "1", "-bo", "1"]
    command += ["-t", str(max(1, min(8, (os.cpu_count() or 4) // 2)))]
    try:
        process = subprocess.Popen(
            command, cwd=temp, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | LOW_PRIORITY,
        )  # fmt: skip
    except OSError as exc:
        raise ValidationError("O reconhecimento de voz não abriu. Remova e instale de novo em Conexões.") from exc
    for _wait in range(PART * SLOWEST * 2):
        try:
            output, _errors = process.communicate(timeout=0.5)
            break
        except subprocess.TimeoutExpired:
            if stop.is_set():
                process.kill()
                process.communicate()
                return []
    else:
        process.kill()
        process.communicate()
        raise ValidationError("Entender o vídeo demorou demais neste computador.")
    if process.returncode:
        raise ValidationError("O reconhecimento de voz falhou. Tente de novo.")
    found, last = [], ""
    for line in output.decode("utf-8", errors="replace").splitlines():
        if match := _LINE.match(line.strip()):
            text = whisper.clean(match[4])
            # In a long silence or music the model repeats the same line.
            if text and text != last:
                found.append((int(match[1]) * 3600 + int(match[2]) * 60 + int(match[3]), text))
            last = text
    return found
