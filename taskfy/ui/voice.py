"""The microphone and the voice of the computer. Nothing listens before the person presses to talk or turns the call on."""

from __future__ import annotations

import logging
from dataclasses import replace

from PySide6.QtCore import QIODevice, QObject, QTimer, Signal

from taskfy.core.speakable import speakable
from taskfy.integrations.speech.letters import DATA
from taskfy.integrations.speech.tone import Tone
from taskfy.integrations.speech.whisper import RATE
from taskfy.ui.utils.worker import run_in_background

logger = logging.getLogger(__name__)

NO_SOUND = "Este computador está sem saída de som. Ligue uma caixa ou um fone."
LONGEST = 60  # Seconds of one recording.


def open_input(parent: QObject):
    """The usual microphone, at `RATE`, or the reason why it cannot be heard."""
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
    source = QAudioSource(device, audio, parent)
    stream = source.start()
    if stream is None:
        source.deleteLater()
        return "O Windows não liberou o microfone. Confira em Privacidade e segurança, Microfone."
    return source, stream


class OpenMicrophone(QObject):
    """Stays on and hands over the sound as it comes. Nothing is kept here."""

    sound = Signal(bytes)
    lost = Signal()  # It was unplugged, or another one became the usual.

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source = self._stream = self._devices = None

    def start(self) -> str:
        self.stop()
        opened = open_input(self)
        if isinstance(opened, str):
            return opened
        from PySide6.QtMultimedia import QMediaDevices

        self._source, self._stream = opened
        self._stream.readyRead.connect(self._read)
        if not self._devices:
            self._devices = QMediaDevices(self)
            self._devices.audioInputsChanged.connect(self._changed)
        return ""

    def _read(self) -> None:
        if self._stream and (data := bytes(self._stream.readAll())):
            self.sound.emit(data)

    def _changed(self) -> None:
        if self._source:
            self.lost.emit()

    def stop(self) -> None:
        if self._source:
            self._source.stop()
            self._source.deleteLater()
        self._source = self._stream = None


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

    def start(self, before: bytes = b"") -> str:
        """Returns the reason when it cannot listen, or an empty text. `before` is what was already said."""
        opened = open_input(self)
        if isinstance(opened, str):
            return opened
        self._sound[:] = before
        self._source, self._stream = opened
        self._stream.readyRead.connect(self._read)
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


def open_output(parent: QObject, rate: int, volume: float, buffer: int):
    """A place to write sound of 16 bits, with the rate and the channels it takes. `buffer` is in microseconds."""
    try:
        from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices
    except ImportError:
        return None
    device = QMediaDevices.defaultAudioOutput()
    if device.isNull():
        return None
    audio = QAudioFormat()
    audio.setSampleRate(rate)
    audio.setChannelCount(1)
    audio.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    if not device.isFormatSupported(audio):
        audio = device.preferredFormat()
        audio.setSampleFormat(QAudioFormat.SampleFormat.Int16)
    sink = QAudioSink(device, audio, parent)
    sink.setBufferSize(audio.bytesForDuration(buffer))
    sink.setVolume(volume)
    stream = sink.start()
    if stream is None:
        sink.deleteLater()
        return None
    return sink, stream, audio.sampleRate(), audio.channelCount()


class Speaker(QObject):
    """Reads aloud with the voice of the eye, which is made here. The first sentence starts while the others are made."""

    changed = Signal(bool)  # Whether it is speaking.
    level = Signal(float)  # How loud the voice is now, from 0 to 1.

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service  # Knows how the voice is.
        self.speaking = False
        self._turn = 0  # What is still being made for a silenced speech is thrown away.
        self._sink = None
        self._stream: QIODevice | None = None
        self._sound = bytearray()
        self._sent = 0
        self._whole = False
        self._timer = QTimer(self, interval=25)
        self._timer.timeout.connect(self._feed)

    def say(self, text: str) -> bool:
        """False when this computer has no sound output."""
        return self.start(speakable(text), self.service.tone())

    def growl(self, text: str, volume: float) -> bool:
        """The voice of the threat mode, which has its own speaker and volume."""
        return self.start(text, replace(self.service.tone(), threat=True), volume)

    def start(self, words: str, tone: Tone, volume: float = 1.0) -> bool:
        self.hush()
        if not words or not self._open(volume):
            return False
        turn = self._turn
        made = []

        def make() -> bytes | None:
            # Here, away from the window, because numpy is slow to load.
            from taskfy.integrations.speech import robot

            if not made:
                made.append(robot.say(words, tone))
            sound = next(made[0], None)
            return sound and self._fit(sound, robot.RATE)

        def done(sound: bytes | None) -> None:
            if turn != self._turn:
                return
            if sound:
                self._sound += sound
                run_in_background(self, make, done, failed)
            else:
                self._whole = True

        def failed(error: str) -> None:
            logger.warning("A voz parou: %s", error)
            if turn == self._turn:
                self._whole = True

        self.speaking = True
        self._timer.start()
        run_in_background(self, make, done, failed)
        self.changed.emit(True)
        return True

    def _open(self, volume: float) -> bool:
        if not (output := open_output(self, DATA["rate"], volume, 300_000)):
            return False
        self._sink, self._stream, self._rate, self._channels = output
        return True

    def _fit(self, sound: bytes, rate: int) -> bytes:
        """In the rate and the channels of an output that only takes its own."""
        if (rate, 1) == (self._rate, self._channels):
            return sound
        import numpy as np

        samples = np.frombuffer(sound, "<i2")
        places = np.arange(len(samples) * self._rate // rate) * rate / self._rate
        fitted = np.interp(places, np.arange(len(samples)), samples).astype("<i2")
        return np.repeat(fitted, self._channels).tobytes()

    def _feed(self) -> None:
        if not self._stream:
            return
        free = min(self._sink.bytesFree(), len(self._sound) - self._sent)
        free -= free % (2 * self._channels)
        if free > 0:
            self._sent += max(0, self._stream.write(bytes(self._sound[self._sent : self._sent + free])))
        second = 2 * self._channels * self._rate
        waiting = self._sink.bufferSize() - self._sink.bytesFree()
        heard = max(0, self._sent - waiting)
        if self._whole and self._sent == len(self._sound) and waiting <= 0:
            self.hush()
            return
        now = memoryview(self._sound[heard - heard % 2 : heard - heard % 2 + second // 20 // 2 * 2]).cast("h")
        self.level.emit(min(1.0, max((abs(value) for value in now[::7]), default=0) / 24000))

    def _close(self) -> None:
        if self._sink:
            self._sink.stop()
            self._sink.deleteLater()
        self._sink = self._stream = None
        self._sound, self._sent, self._whole = bytearray(), 0, False

    def hush(self) -> None:
        self._turn += 1
        self._timer.stop()
        self._close()
        if self.speaking:
            self.speaking = False
            self.changed.emit(False)
