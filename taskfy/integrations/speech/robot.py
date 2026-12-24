"""The voice of the eye: a synthesizer made for Taskfy, with no recording of anybody and no voice of the system.

Each pulse of the throat is a click that goes through the resonances of a mouth (the formants of a woman who speaks
Portuguese), and the hiss of `s` or `f` is noise with the color of each sound. On top of that comes what makes it a
robot: one single note, a small cut between words, and metal. The phone has the same recipe in celular/src/voz/robo.js.
"""

from __future__ import annotations

import io
import wave
from collections.abc import Iterator

import numpy as np

from taskfy.integrations.speech.letters import DATA, sounds
from taskfy.integrations.speech.tone import MIDDLE, Tone

RATE = DATA["rate"]
VOWELS, CONSONANTS, LENGTHS, PAUSES = DATA["vowels"], DATA["consonants"], DATA["lengths"], DATA["pauses"]
WINDOW = 1024  # Samples of one pulse, until it dies out.
HISS = 256
RUB = 0.33  # How loud the consonants of air are.
TILT = 800.0  # Hertz from where the voice loses its highs faster.
WORD_ENDS = frozenset(PAUSES) | {" "}
HIGHS = ((4150, 240), (5200, 320), (6600, 450), (7900, 550), (9300, 650))  # Resonances that no sound moves.
LOUD = 26.0  # What the pulses add up to in a strong vowel.
REST = (500, 1500, 2700)


def _whole(value: float) -> int:
    return int(value + 0.5)  # As the phone rounds.


def pieces(text: str) -> list[list[str]]:
    """The sounds, cut at the longer pauses, so that the first sentence is heard while the next ones are made."""
    out: list[list[str]] = [[]]
    for sound in sounds(text):
        out[-1].append(sound)
        if sound in ".!?;" or (sound == "," and len(out[-1]) > 60):
            out.append([])
    return [piece for piece in out if piece]


# What the mouth does, one line for each millisecond


class _Track:
    def __init__(self):
        self.at: list[tuple[float, float, float]] = []  # Resonances.
        self.long: list[int] = []
        self.voice: list[float] = []
        self.breath: list[float] = []
        self.nose: list[float] = []
        self.note: list[float] = []  # In semitones.
        self.hiss: list[tuple[int, int, list]] = []  # From, to and the color of each noise.
        self.clock = 0

    def add(self, long: float, at, voice: float, breath: float = 0.0, nose: float = 0.0, note: float = 0.0, hiss=None) -> None:
        long = max(4, _whole(long))
        if hiss:
            self.hiss.append((self.clock, self.clock + long, hiss))
        for line, value in ((self.at, at), (self.long, long), (self.voice, voice), (self.breath, breath), (self.nose, nose), (self.note, note)):
            line.append(value)
        self.clock += long

    def line(self, values) -> np.ndarray:
        return np.repeat(np.asarray(values, dtype=float), self.long, axis=0)


def _smooth(line: np.ndarray, wide: int) -> np.ndarray:
    """The average of `wide` milliseconds around each one."""
    if wide < 2:
        return line
    half = wide // 2
    padded = np.concatenate([np.repeat(line[:1], half + 1, axis=0), line, np.repeat(line[-1:], wide - half - 1, axis=0)])
    total = np.cumsum(padded, axis=0)
    return (total[wide:] - total[:-wide]) / wide


def _track(marks: list[str], tone: Tone) -> _Track:
    track, pace, metal = _Track(), 1 / tone.pace, tone.metal
    ending = marks[-1] if marks[-1] in PAUSES else "."
    strongs = [index for index, mark in enumerate(marks) if mark[0] == "'"]
    last_strong = strongs[-1] if strongs else -1
    count = max(1, len(marks))

    def near(index: int, step: int) -> list[float]:
        """The vowel beside a consonant."""
        where = index + step
        while 0 <= where < len(marks) and marks[where] not in PAUSES:
            if found := VOWELS.get(marks[where].lstrip("'")):
                return found
            where += step
        return []

    for index, mark in enumerate(marks):
        name = mark.lstrip("'")
        # A person falls along the sentence and leans on the strong vowels. A robot keeps the note, and only the end moves.
        note = (1 - metal) * (2.5 - 4.5 * index / count + (1.8 if mark[0] == "'" else 0))
        if index >= last_strong >= 0:
            note += {"?": 4.0, ",": 1.0, "!": 1.0}.get(ending, -2.0)
        if tone.threat and index >= last_strong >= 0:
            note -= 2.0
        if mark in PAUSES:
            track.add(PAUSES[mark] * pace, track.at[-1] if track.at else REST, 0, note=note)
        elif mark == " ":
            if metal > 0.15:
                track.add(20 * metal * pace, track.at[-1] if track.at else REST, 0, note=note)
        elif name in VOWELS:
            long = LENGTHS.get(name) or LENGTHS["stressed" if mark[0] == "'" else "vowel"]
            if index + 1 >= len(marks) or marks[index + 1] in PAUSES:
                long += 35
            nose = 1.0 if name.endswith("~") else 0.0
            if nose and name not in LENGTHS:
                long += LENGTHS["nasal"]
            if metal > 0.15 and name not in LENGTHS:
                long += (100 - long) * 0.35 * metal  # Every syllable takes about the same time.
            # The weak vowel at the end of a word almost fades away.
            faint = mark[0] != "'" and name not in LENGTHS and (index + 1 >= len(marks) or marks[index + 1] in WORD_ENDS)
            track.add(long * pace, VOWELS[name], 0.6 if name == "I" else 0.72 if faint else 1.0, 0.035, nose=nose, note=note)
        else:
            shape = CONSONANTS[name]
            beside = near(index, 1) or near(index, -1) or REST
            back = beside[1] < 1200
            place = 1150 if back else min(beside[1] + 250, 2650)  # The tongue of k and g goes where the vowel is.
            if name == "R":
                place = beside[1]
            at = tuple(value or place for value in shape["at"])
            long = shape["long"] * pace
            if shape["way"] == "stop":
                track.add(long, at, shape.get("hum", 0) * 0.5, note=note)
                burst = [(center or place, wide, loud) for center, wide, loud in shape["burst"]]
                puff = shape["puff"] * (pace if shape["puff"] > 40 else 1)
                track.add(puff, at, 0.25 if shape.get("hum") else 0, 0.12 if shape["puff"] < 40 else 0, note=note, hiss=burst)
            elif shape["way"] == "rub":
                track.add(long, at, shape["voice"], shape.get("breath", 0), note=note, hiss=shape["noise"])
            else:
                track.add(long, at, shape["voice"], nose=1.0 if shape["way"] == "hum" else 0.0, note=note)
                if shape["way"] == "hum":
                    track.nose[-1] = 2.0
    track.add(30, track.at[-1], 0)
    return track


def _noise(count: int, seed: int = 0) -> np.ndarray:
    """The same noise every time, also on the phone."""
    at = np.arange(seed, seed + count, dtype=float)
    value = np.sin(at * 12.9898 + 78.233) * 43758.5453
    return 2 * (value - np.floor(value)) - 1


def _resonance(s: np.ndarray, center: np.ndarray, band: np.ndarray) -> np.ndarray:
    strong = (np.pi * band) ** 2 + (2 * np.pi * center) ** 2
    return strong[:, None] / (s * s + 2 * np.pi * band[:, None] * s + strong[:, None])


def _throat(track: _Track, tone: Tone) -> np.ndarray:
    size = _whole((track.clock / 1000) * RATE)
    out = np.zeros(size + WINDOW)
    wide = _whole(46 / max(0.7, tone.pace))
    at = _smooth(track.line(track.at), wide) * tone.mouth
    voice = _smooth(track.line(track.voice), 11)
    breath = _smooth(track.line(track.breath), 11)
    nose = _smooth(track.line(track.nose), 25)
    note = _smooth(track.line(track.note), 60)
    hertz = tone.hertz * 2 ** (note / 12)
    # When each pulse happens: every time the turns of the note complete one more.
    turns = np.concatenate([[0.0], np.cumsum(hertz / 1000)])
    beats = np.arange(1, int(turns[-1]))
    when = np.interp(beats, turns, np.arange(len(turns)))  # In milliseconds.
    line = np.minimum(when.astype(int), track.clock - 1)
    keep = (voice[line] + breath[line]) > 0.004
    when, line = when[keep], line[keep]
    s = 2j * np.pi * np.fft.rfftfreq(WINDOW, 1 / RATE)
    tight = 1 - 0.35 * tone.metal  # Narrow resonances ring like metal.
    # What is the same in every pulse: the click of the throat, the resonances that never move, and the one of the nose.
    always = (s / 600) / ((1 + s / (2 * np.pi * 180)) * (1 + s / (2 * np.pi * (TILT + 1800 * tone.metal))))
    always = always * (1 + (np.abs(s) / (2 * np.pi * 6000 * tone.mouth)) ** 2)
    for center, band in HIGHS:
        always = always * _resonance(s, np.array([center * tone.mouth]), np.array([float(band)]))[0]
    always = always * _resonance(s, np.array([270.0]), np.array([110.0]))[0]
    for start in range(0, len(line), 256):
        some = line[start : start + 256]
        nasal, closed = np.minimum(nose[some], 1), np.clip(nose[some] - 1, 0, 1)
        spectrum = always * _resonance(s, at[some, 0], 75 * tight + 90 * nasal)
        spectrum *= _resonance(s, at[some, 1], 95 * tight + 60 * nasal + 50 * closed)
        spectrum *= _resonance(s, at[some, 2], 140 * tight + 60 * nasal + 50 * closed)
        # The hollow of the nose. Without a nose, it falls on its resonance and the two vanish.
        spectrum /= _resonance(s, 270 + 70 * nasal + 90 * closed, np.full(len(some), 110.0) + 30 * nasal)
        moment = when[start : start + 256] * RATE / 1000
        whole = moment.astype(int)
        spectrum *= np.exp(-s * ((moment - whole) / RATE)[:, None])
        grains = np.fft.irfft(spectrum, WINDOW) * RATE / 1000
        # `i` and `u` are weak in a real mouth. Here they come halfway up to `a`, to be understood in a noisy room.
        loud = voice[some] * (MIDDLE / tone.hertz) ** 0.5
        grains *= (loud * (LOUD * 0.13 / np.sqrt((grains[:, :256] ** 2).mean(axis=1))) ** 0.6)[:, None]
        for place, grain in zip(whole, grains, strict=True):
            if place < size:
                out[place : place + WINDOW] += grain
    out = out[:size] / LOUD
    if breath.max() > 0.01:
        out += _hiss_of(size, lambda at_ms: _breath_color(at[at_ms], breath[at_ms]), seed=5)
    return out


def _breath_color(at: np.ndarray, loud: np.ndarray) -> np.ndarray:
    hertz = np.fft.rfftfreq(HISS * 2, 1 / RATE)
    color = np.zeros((len(loud), len(hertz)))
    for index, gain in ((0, 0.5), (1, 1.0), (2, 0.6)):
        color += gain * np.exp(-(((hertz - at[:, index : index + 1]) / 260) ** 2) / 2)
    return color * loud[:, None] * 0.55


def _hiss_of(size: int, color, seed: int = 0) -> np.ndarray:
    """Noise with a color that changes: windows that overlap by half, each with its own."""
    step = HISS // 2
    count = size // step + 1
    noise = _noise(size + HISS * 3, seed * 100_003)
    window = np.sin(np.pi * (np.arange(HISS) + 0.5) / HISS) ** 2
    places = np.arange(count) * step
    at_ms = np.minimum((places + step) * 1000 // RATE, (size - 1) * 1000 // RATE)
    colors = color(at_ms)
    out = np.zeros(size + HISS * 3)
    busy = np.flatnonzero(colors.max(axis=1) > 1e-4)
    if len(busy):
        frames = noise[places[busy][:, None] + np.arange(HISS)] * window
        frames = np.fft.irfft(np.fft.rfft(frames, HISS * 2) * colors[busy], HISS * 2)
        for place, frame in zip(places[busy], frames, strict=True):
            out[place : place + HISS * 2] += frame
    return out[:size]


def _rub(track: _Track, tone: Tone) -> np.ndarray:
    """The hiss of the consonants. The edges are quick, because the ear tells `t` from `s` by them."""
    size = _whole((track.clock / 1000) * RATE)
    out = np.zeros(size)
    hertz = np.fft.rfftfreq(HISS * 2, 1 / RATE)
    time = np.arange(size) * 1000 / RATE
    for index, (first, last, shape) in enumerate(track.hiss):
        start, end = _whole(first * RATE / 1000), min(size, _whole(last * RATE / 1000))
        color = sum(loud * np.exp(-(((hertz - center * tone.mouth**0.5) / wide) ** 2) / 2) for center, wide, loud in shape)
        some = _hiss_of(end - start, lambda at_ms, color=color: np.repeat(color[None], len(at_ms), axis=0), seed=index % 7)
        long = last - first
        grow, fall = (min(12, long / 4), min(16, long / 3)) if long > 40 else (0.5, long * 0.8)
        here = time[start:end] - first
        out[start:end] += some * np.clip(here / grow, 0, 1) * np.clip((long - here) / fall, 0, 1)
    return out


# What makes it a robot


def _metal(sound: np.ndarray, tone: Tone) -> np.ndarray:
    level = tone.metal
    time = np.arange(len(sound)) / RATE
    wet = sound
    # Short copies of itself, like a voice inside a tube.
    for delay, gain in ((0.0043, 0.5), (0.0071, -0.35)):
        late = _whole(delay * RATE)
        wet = wet + gain * level * np.concatenate([np.zeros(late), sound[: len(sound) - late]])
    # The flutter of the old science fiction robots. It roughens the voice, so it is mild until the level is high.
    deep = 0.42 * level if tone.threat else 0.35 * level**2
    wet = wet * (1 - deep + deep * np.sin(2 * np.pi * (31 if tone.threat else 52) * time))
    if tone.threat:
        half = 0.5 + 0.5 * np.sin(2 * np.pi * 5.5 * time)
        wet = wet * (1 - 0.22 * half)
        wet = np.tanh(wet / (np.abs(wet).max() + 1e-9) * 3.2)
        room = np.concatenate([wet, np.zeros(_whole(0.5 * RATE))])
        for delay, gain in ((0.09, 0.3), (0.19, 0.2), (0.31, 0.12)):
            late = _whole(delay * RATE)
            room[late : late + len(wet)] += gain * wet
        return room
    top = np.abs(wet).max() + 1e-9
    return np.tanh(wet / top * 0.9)  # Louder without getting past the top.


def speak(marks: list[str], tone: Tone) -> np.ndarray:
    """One piece, from -1 to 1."""
    track = _track(marks, tone)
    sound = _throat(track, tone) + _rub(track, tone) * RUB
    if tone.threat:
        # Something else speaks with her, one octave below.
        sound = sound + 0.7 * _throat(track, _Below(tone))
    sound = _metal(sound, tone)
    peak = np.abs(sound).max()
    return sound / peak * 0.85 if peak > 1e-6 else sound


class _Below:
    """The same tone, one octave lower."""

    def __init__(self, tone: Tone):
        self.metal, self.pace = tone.metal, tone.pace
        self.mouth, self.hertz = tone.mouth * 0.92, tone.hertz * 0.505


def say(text: str, tone: Tone | None = None) -> Iterator[bytes]:
    """The sound of each piece of the text, in 16 bits."""
    for marks in pieces(text):
        yield (speak(marks, tone or Tone()) * 32767).astype("<i2").tobytes()


def wav(text: str, tone: Tone | None = None) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(b"".join(say(text, tone)))
    return file.getvalue()
