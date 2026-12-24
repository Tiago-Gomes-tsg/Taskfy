"""What makes the noise: the sounds of the game and the low voice of the eye, both with their own volume."""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import QObject, QTemporaryDir, QUrl

from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.voice import Speaker

logger = logging.getLogger(__name__)
VOLUME = "threat.volume"
USUAL_VOLUME = 45


def volume_of(settings) -> int:
    try:
        return max(0, min(100, int(settings.get(VOLUME, ""))))
    except (TypeError, ValueError):
        return USUAL_VOLUME


class Noise(QObject):
    """Silent when there is no sound output, when the volume is zero or before the sounds are ready."""

    def __init__(self, parent=None):
        super().__init__(parent)
        # Only now: the settings page also uses this file, and numpy is slow to load.
        from taskfy.ui.threat import sounds

        self._sounds = sounds
        self.volume = 0.0
        self.quiet = False  # The user pressed the sound button during the game.
        self._folder: QTemporaryDir | None = None
        self._effects: dict[str, object] = {}
        self._speaker: Speaker | None = None

    def prepare(self, volume: int, then) -> None:
        """Make the sounds the first time, away from the window, and then call `then`."""
        self.volume = volume / 100
        if not volume or self._effects:
            self._set_volumes()
            then()
            return
        self._folder = QTemporaryDir()

        def ready(files) -> None:
            self._load(files)
            then()

        def failed(error) -> None:
            logger.warning("Modo ameaça sem som: %s", error)
            then()

        run_in_background(self.parent(), lambda: self._sounds.write_all(Path(self._folder.path())), ready, failed)

    def _load(self, files) -> None:
        try:
            from PySide6.QtMultimedia import QMediaDevices, QSoundEffect
        except ImportError:
            return
        if QMediaDevices.defaultAudioOutput().isNull():
            return
        for name, file in files.items():
            effect = QSoundEffect(self)
            effect.setSource(QUrl.fromLocalFile(str(file)))
            if self._sounds.RECIPES[name].get("loop"):
                effect.setLoopCount(-2)  # QSoundEffect.Infinite
            self._effects[name] = effect
        self._speaker = Speaker(self)
        self._speaker.wake()  # Half a second the first time, before anything moves.
        self._set_volumes()

    def _set_volumes(self) -> None:
        loud = 0.0 if self.quiet else self.volume
        for effect in self._effects.values():
            effect.setVolume(loud)

    def be_quiet(self, quiet: bool) -> None:
        self.quiet = quiet
        self._set_volumes()
        if quiet and self._speaker:
            self._speaker.hush()

    def play(self, name: str) -> None:
        effect = self._effects.get(name)
        if effect and not self.quiet and not (self._sounds.RECIPES[name].get("loop") and effect.isPlaying()):
            effect.play()

    def say(self, text: str) -> None:
        if self._speaker and not self.quiet and self.volume:
            self._speaker.growl(text, self.volume)

    def stop(self) -> None:
        for effect in self._effects.values():
            effect.stop()
        if self._speaker:
            self._speaker.hush()
