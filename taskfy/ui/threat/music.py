"""The rules of the music game, without any drawing or sound. The phone repeats them in `celular/src/ameaca/musica.js`.

The notes to play are the melody of the song, so whoever plays well hears it whole. The game has no clock of its own:
it is told what moment of the song is being heard. When the song ends, the eye is defeated.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import taskfy

BOOK = json.loads((Path(taskfy.__file__).parent / "resources" / "threat" / "songs.json").read_text(encoding="utf-8"))
SONGS, BEATS, INSTRUMENTS = BOOK["songs"], BOOK["beats"], BOOK["instruments"]
LANES = 4
PERFECT, GOOD = 0.06, 0.14  # How far from the right moment a note still counts, in seconds.
LEAD_IN = 2.2  # Seconds of silence before the song.
AHEAD = 1.7  # How long a note takes to come down.
HOLD = 6  # From this many sixteenths, the note is held.
ENERGY = 100.0
MISSED, STRAY = 7.0, 3.0  # What an error takes.


@dataclass
class Note:
    time: float
    lane: int
    long: float = 0.0  # Seconds to hold, or zero.
    state: str = ""  # hit, held, missed or let go.


def step_of(song: dict) -> float:
    """Seconds of a sixteenth."""
    return 15 / song["bpm"]


def bars(song: dict):
    """Each bar of the song: its number, its part and its place in the part."""
    number = 0
    for name in song["order"]:
        part = song["parts"][name]
        for place in range(len(part["chords"])):
            yield number, part, place
            number += 1


def tones(line: str):
    """The sounds of a line: where each one starts, its degree and how many sixteenths it lasts."""
    at = 0
    while at < len(line):
        start, mark = at, line[at]
        at += 1
        if mark in ".-":
            continue
        while at < len(line) and line[at] == "-":
            at += 1
        yield start, int(mark, 36), at - start


def length_of(song: dict) -> float:
    return (sum(1 for _ in bars(song)) * 16) * step_of(song)


def chart(song: dict) -> list[Note]:
    """Higher sounds go to the right, and a different sound is always in a different column."""
    step, notes = step_of(song), []
    degrees = [degree for _, part, place in bars(song) if "lead" in part for _, degree, _ in tones(part["lead"][place])]
    low, wide = min(degrees), max(degrees) - min(degrees)
    before, lane = -1, 0
    for number, part, place in bars(song):
        for start, degree, long in tones(part["lead"][place]) if "lead" in part else ():
            if degree != before:
                wanted = (2 * (degree - low) * (LANES - 1) + wide) // (2 * wide)
                if before >= 0 and wanted == lane:
                    wanted += 1 if degree > before else -1
                    if not 0 <= wanted < LANES:
                        wanted = 1 if wanted < 0 else LANES - 2
                before, lane = degree, wanted
            notes.append(Note((number * 16 + start) * step, lane, (long - 1) * step if long >= HOLD else 0.0))
    return notes


class MusicGame:
    def __init__(self, song: dict):
        self.song = song
        self.notes = chart(song)
        self.length = length_of(song)
        self.now = -LEAD_IN
        self.energy = ENERGY * 0.7
        self.score = self.combo = self.longest = self.right = 0
        self.over = ""  # won or lost
        self.said: list[str] = []  # What happened, for whoever shows the game, which empties it.
        self.held: dict[int, Note] = {}

    def progress(self) -> float:
        return max(0.0, min(1.0, self.now / self.length))

    def times(self) -> int:
        """What the points are worth after many right notes."""
        return min(4, 1 + self.combo // 10)

    def advance(self, now: float) -> None:
        """The song is at `now`. It may go back a little, after a pause."""
        if self.over:
            return
        self.now = now
        for lane, note in list(self.held.items()):
            if now >= note.time + note.long:
                self._finish(lane, note)
        for note in self.notes:
            if note.time > now:
                break
            if not note.state and now - note.time > GOOD:
                note.state = "missed"
                self._error("miss", MISSED)
                if self.over:
                    return
        if now >= self.length:
            self.over = "won"
            self.score += 1000
            self.said.append("won")

    def press(self, lane: int, now: float) -> Note | None:
        if self.over:
            return None
        note = next((one for one in self.notes if one.lane == lane and not one.state and abs(one.time - now) <= GOOD), None)
        if note is None:
            if now >= 0:
                self._error("stray", STRAY)
            return None
        perfect = abs(note.time - now) <= PERFECT
        self.combo += 1
        self.right += 1
        self.longest = max(self.longest, self.combo)
        self.score += (100 if perfect else 60) * self.times()
        self.energy = min(ENERGY, self.energy + (3.0 if perfect else 1.5))
        note.state = "held" if note.long else "hit"
        if note.long:
            self.held[lane] = note
        self.said.append("perfect" if perfect else "good")
        return note

    def release(self, lane: int, now: float) -> None:
        note = self.held.get(lane)
        if note is None or self.over:
            return
        if now >= note.time + note.long - 2 * GOOD:
            self._finish(lane, note)
        else:  # Only the rest of the note is lost.
            del self.held[lane]
            note.state = "let go"
            self.said.append("let go")

    def _finish(self, lane: int, note: Note) -> None:
        del self.held[lane]
        note.state = "hit"
        self.score += 50 * self.times()
        self.said.append("kept")

    def _error(self, name: str, cost: float) -> None:
        self.combo = 0
        self.energy -= cost
        self.said.append(name)
        if self.energy <= 0:
            self.energy = 0.0
            self.over = "lost"
            self.said.append("lost")
