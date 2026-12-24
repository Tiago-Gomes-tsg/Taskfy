"""Plays the songs of the music game. The melody is apart from the rest, because it goes quiet when the user misses."""

from __future__ import annotations

import logging

import numpy as np
from PySide6.QtCore import QObject, Qt, QTimer

from taskfy.ui.threat import music
from taskfy.ui.threat.sounds import RATE, render
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.voice import open_output

logger = logging.getLogger(__name__)


def _hertz(song: dict, base: int, degree: int) -> float:
    scale = song["scale"]
    return 440 * 2 ** ((base + 12 * (degree // len(scale)) + scale[degree % len(scale)] - 69) / 12)


def compose(song: dict) -> tuple[np.ndarray, np.ndarray]:
    """The band and the melody of a whole song, that together stay between -1 and 1."""
    step = music.step_of(song)
    size = round((music.length_of(song) + 1.5) * RATE)
    drums, band, lead = (np.zeros(size, np.float32) for _ in range(3))
    known: dict[tuple, np.ndarray] = {}

    def put(line: np.ndarray, name: str, at: float, hertz: float = 0.0, long: float = 0.0) -> None:
        key = name, round(hertz, 2), round(long, 3)
        if key not in known:
            recipe = music.INSTRUMENTS[name]
            if hertz:
                layers = [layer | {"hz": [hertz * layer["times"]] * 2} for layer in recipe["layers"]]
                recipe = recipe | {"long": long, "layers": layers}
            known[key] = render(recipe, len(known)).astype(np.float32)
        start = round(at * step * RATE)
        sound = known[key][: size - start]
        line[start : start + len(sound)] += sound

    for number, part, place in music.bars(song):
        at, chord, beat = number * 16, part["chords"][place], music.BEATS[part["beat"]]
        for name in ("kick", "snare", "hat"):
            for start, mark in enumerate(beat.get(name, "")):
                if mark == "x":
                    put(drums, name, at + start)
        for start, degree, long in music.tones(beat["bass"]):
            put(band, "bass", at + start, _hertz(song, song["bass"], chord + degree), (long + 0.6) * step)
        if beat.get("pad"):
            for degree in (0, 2, 4):
                put(band, "pad", at, _hertz(song, song["bass"] + 24, (chord + degree) % 7), 16 * step)
        for start, degree, _ in music.tones(beat.get("arp", "")):
            put(band, "arp", at + start, _hertz(song, song["bass"] + 24, chord + degree), 2 * step)
        for start, degree, long in music.tones(part["lead"][place]) if "lead" in part else ():
            put(lead, "lead", at + start, _hertz(song, song["lead"], degree), (long + 0.8) * step)
    # The band makes room for each beat of the drum.
    beat = np.arange(size) / RATE % (4 * step)
    band *= 1 - 0.5 * np.exp(-beat / 0.09)
    both = np.tanh((drums * 0.8 + band) * 0.9) * 0.66
    return both.astype(np.float32), (np.tanh(lead) * 0.33).astype(np.float32)


class Band(QObject):
    """Without sound output or volume, there is only the clock of whoever shows the game."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._known: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        self._sink = self._stream = None
        self._lead = 1.0  # How loud the melody is now.
        self._wanted = 1.0
        self._timer = QTimer(self, interval=15)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._feed)

    def prepare(self, song: dict, then) -> None:
        """Make the song, away from the window, and then call `then`."""
        if song["name"] in self._known:
            then()
            return

        def ready(made) -> None:
            self._known = {song["name"]: made}  # Only the last one: each has some megabytes.
            then()

        def failed(error: str) -> None:
            logger.warning("Música do modo ameaça sem som: %s", error)
            then()

        run_in_background(self, lambda: compose(song), ready, failed)

    def start(self, song: dict, at: float, volume: float) -> None:
        """From a moment of the song, which may be before its beginning."""
        self.stop()
        made = self._known.get(song["name"])
        if not made or not volume:
            return
        output = open_output(self, RATE, volume, 140_000)
        if not output:
            return
        self._sink, self._stream, self._rate, self._channels = output
        self._made, self._at, self._sent = made, at, 0
        self._lead = self._wanted = 1.0
        self._feed()
        self._timer.start()

    def stop(self) -> None:
        self._timer.stop()
        if self._sink:
            self._sink.stop()
            self._sink.deleteLater()
        self._sink = self._stream = None

    def set_volume(self, volume: float) -> None:
        if self._sink:
            self._sink.setVolume(volume)

    def melody(self, on: bool) -> None:
        self._wanted = 1.0 if on else 0.0

    def heard(self) -> float | None:
        """The moment of the song that is coming out now."""
        if not self._sink:
            return None
        waiting = (self._sink.bufferSize() - self._sink.bytesFree()) // (2 * self._channels)
        return self._at + max(0, self._sent - waiting) / self._rate

    def _feed(self) -> None:
        if not self._stream:
            return
        count = self._sink.bytesFree() // (2 * self._channels)
        if count <= 0:
            return
        places = (self._at + (self._sent + np.arange(count)) / self._rate) * RATE
        first = max(0, int(places[0]) - 1)
        last = max(first + 2, int(places[-1]) + 3)
        band, lead = (line[first:last] for line in self._made)
        if len(band):
            here = np.arange(first, first + len(band))
            volume = np.linspace(self._lead, self._wanted, count)
            mixed = np.interp(places, here, band, 0, 0) + np.interp(places, here, lead, 0, 0) * volume
        else:
            mixed = np.zeros(count)
        self._lead = self._wanted
        sound = np.repeat((mixed * 32767).astype("<i2"), self._channels).tobytes()
        self._sent += max(0, self._stream.write(sound)) // (2 * self._channels)
