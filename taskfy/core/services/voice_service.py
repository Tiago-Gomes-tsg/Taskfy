from __future__ import annotations

import threading
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.repositories.voice_repository import VoiceRepository
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.speech import ear, whisper
from taskfy.integrations.speech.tone import Tone

# The usual level in the first version of the voice. It was saved along with any other control, so it is not a choice and
# becomes the usual level of today. Who chooses exactly this one now has it saved as 61. The phone does the same.
FIRST_ROBOT = 60


class VoiceService:
    """Understands what the person says to the agent, on this computer, and keeps how the agent speaks."""

    megabytes = whisper.MEGABYTES
    ANSWER = "agent.voice_answer"  # Whether what was asked by voice is answered by voice.
    WAKE = "agent.wake"  # Whether the microphone stays on, waiting for "Irmã Olho".

    def __init__(self, folder: Path, settings: SettingsService, voices: VoiceRepository):
        self.voices = voices
        self.folder = folder
        self.ear_folder = folder.with_name("chamada")
        self.settings = settings
        self.progress: int | None = None  # In percent, while it is installed.
        self._cancelled = False
        self._lock = threading.Lock()

    def ready(self) -> bool:
        return whisper.ready(self.folder)

    def tone(self) -> Tone:
        try:
            speed, pitch, robot = (int(value) for value in self.voices.get() or ())
        except (TypeError, ValueError):
            return Tone()
        return Tone(speed, pitch, Tone().robot if robot == FIRST_ROBOT else robot).within()

    def set_tone(self, tone: Tone) -> None:
        tone = tone.within()
        self.voices.save(tone.speed, tone.pitch, tone.robot + (tone.robot == FIRST_ROBOT))

    def answers(self) -> bool:
        return self.settings.get_bool(self.ANSWER, True)

    def missing(self) -> list[tuple[object, Path]]:
        """What the call by voice still needs: the detector, and what understands the question."""
        parts = ((ear, self.ear_folder), (whisper, self.folder))
        return [(part, folder) for part, folder in parts if not part.ready(folder)]

    def install(self) -> bool:
        """Returns whether it was installed. False when the person gave up."""
        return self._install([(whisper, self.folder)])

    def install_call(self) -> bool:
        return self._install(self.missing())

    def _install(self, parts: list[tuple[object, Path]]) -> bool:
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para baixar o reconhecimento de voz."
            )
        with self._lock:
            if self.progress is not None:
                raise ValidationError("O reconhecimento de voz já está sendo instalado.")
            self.progress, self._cancelled = 0, False
        try:
            for part, folder in parts:
                part.install(folder, self._advance)
            return True
        except _Cancelled:
            return False
        except OSError as exc:
            raise ValidationError("Não foi possível gravar os arquivos. Confira o espaço em disco.") from exc
        finally:
            self.progress = None

    def _advance(self, percent: int) -> None:
        if self._cancelled:
            raise _Cancelled
        self.progress = percent

    def cancel_install(self) -> None:
        self._cancelled = True

    def remove(self) -> None:
        whisper.remove(self.folder)
        whisper.remove(self.ear_folder)

    def ear(self):
        """What notices the call. It has `feed(sound) -> bool` and `close()`, and is used in one thread."""
        return ear.Ear(self.ear_folder)

    def understand(self, sound: bytes) -> str:
        return whisper.transcribe(self.folder, sound)


class _Cancelled(Exception):
    pass
