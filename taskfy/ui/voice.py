"""The microphone and the voice of the computer. Nothing listens before the person presses to talk."""

from __future__ import annotations

from PySide6.QtCore import QIODevice, QLocale, QObject, QTimer, Signal

from taskfy.core.speakable import speakable
from taskfy.integrations.speech.whisper import RATE

LONGEST = 60  # Seconds of one recording.


class Microphone(QObject):
    """Records while the person talks. The sound stays in memory."""

    level = Signal(int)  # From 0 to 100.
    ended = Signal()  # It reached the longest time, or the microphone was unplugged.

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source = None
        self._stream: QIODevice | None = None
        self._sound = bytearray()
        self._limit = QTimer(self, singleShot=True, interval=LONGEST * 1000)
        self._limit.timeout.connect(self.ended)

    def listening(self) -> bool:
        return self._source is not None

    def start(self) -> str:
        """Returns the reason when it cannot listen, or an empty text."""
        try:
            from PySide6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices
        except ImportError:
            return "Falta a parte de áudio do sistema."
        device = QMediaDevices.defaultAudioInput()
        if device.isNull():
            return "Nenhum microfone encontrado."
        audio = QAudioFormat()
        audio.setSampleRate(RATE)
        audio.setChannelCount(1)
        audio.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        source = QAudioSource(device, audio, self)
        stream = source.start()
        if stream is None:
            source.deleteLater()
            return "O Windows não liberou o microfone. Confira em Privacidade e segurança, Microfone."
        self._sound.clear()
        self._source, self._stream = source, stream
        stream.readyRead.connect(self._read)
        self._limit.start()
        return ""

    def _read(self) -> None:
        if not self._stream:
            return
        data = bytes(self._stream.readAll())
        self._sound += data
        samples = memoryview(data[: len(data) // 2 * 2]).cast("h")
        self.level.emit(min(100, max((abs(sample) for sample in samples), default=0) * 200 // 32768))

    def stop(self) -> bytes:
        """Turn the microphone off and return what it heard."""
        self._limit.stop()
        if self._source:
            self._read()
            self._source.stop()
            self._source.deleteLater()
        self._source = self._stream = None
        sound, self._sound = bytes(self._sound), bytearray()
        return sound


class Speaker(QObject):
    """Reads answers aloud with a Portuguese voice that Windows already has."""

    changed = Signal(bool)  # Whether it is speaking.

    def __init__(self, parent=None):
        super().__init__(parent)
        self._engine = None

    def _open(self):
        if self._engine:
            return self._engine
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech, QVoice
        except ImportError:
            return None
        # The newer voices of Windows, then the old ones.
        for name in ("winrt", "sapi", ""):
            if name and name not in QTextToSpeech.availableEngines():
                continue
            engine = QTextToSpeech(name, self) if name else QTextToSpeech(self)
            voices = [voice for voice in engine.allVoices(None) if voice.locale().language() == QLocale.Language.Portuguese]
            if voices:
                brazil = [voice for voice in voices if voice.locale().territory() == QLocale.Country.Brazil]
                # Who answers is a woman. Without a voice like that, any one that speaks Portuguese.
                chosen = min(brazil or voices, key=lambda voice: voice.gender() != QVoice.Gender.Female)
                engine.setLocale(chosen.locale())
                engine.setVoice(chosen)
                engine.stateChanged.connect(
                    lambda state: self.changed.emit(state in (QTextToSpeech.State.Speaking, QTextToSpeech.State.Synthesizing))
                )
                self._engine = engine
                return engine
            engine.deleteLater()
        return None

    def say(self, text: str) -> bool:
        """False when this computer has no Portuguese voice."""
        words = speakable(text)
        engine = self._open() if words else None
        if engine:
            engine.say(words)
        return bool(engine)

    def wake(self) -> None:
        self._open()

    def growl(self, text: str, volume: float) -> None:
        """The same voice, low and slow. Only for the threat mode, which has its own speaker."""
        if engine := self._open():
            engine.setPitch(-0.9)
            engine.setRate(-0.35)
            engine.setVolume(volume)
            engine.say(text)

    def hush(self) -> None:
        if self._engine:
            self._engine.stop()
