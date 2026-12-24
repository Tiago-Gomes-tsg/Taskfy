from __future__ import annotations

import threading
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, ValidationError
from taskfy.core.repositories.voice_repository import VoiceRepository
from taskfy.core.services.settings_service import SettingsService
from taskfy.integrations.speech import whisper
from taskfy.integrations.speech.tone import Tone


class VoiceService:
    """Understands what the person says to the agent, on this computer, and keeps how the agent speaks."""

    megabytes = whisper.MEGABYTES
    ANSWER = "agent.voice_answer"  # Whether what was asked by voice is answered by voice.

    def __init__(self, folder: Path, settings: SettingsService, voices: VoiceRepository):
        self.voices = voices
        self.folder = folder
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
        return Tone(speed, pitch, robot).within()

    def set_tone(self, tone: Tone) -> None:
        tone = tone.within()
        self.voices.save(tone.speed, tone.pitch, tone.robot)

    def answers(self) -> bool:
        return self.settings.get_bool(self.ANSWER, True)

    def install(self) -> bool:
        """Returns whether it was installed. False when the person gave up."""
        if self.settings.get_bool("privacy.offline_mode") or self.settings.get_bool("privacy.block_external"):
            raise IntegrationUnavailableError(
                "O modo offline está ligado. Desligue em Configurações, Privacidade, para baixar o reconhecimento de voz."
            )
        with self._lock:
            if self.progress is not None:
                raise ValidationError("O reconhecimento de voz já está sendo instalado.")
            self.progress, self._cancelled = 0, False
        try:
            whisper.install(self.folder, self._advance)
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

    def understand(self, sound: bytes) -> str:
        return whisper.transcribe(self.folder, sound)


class _Cancelled(Exception):
    pass
