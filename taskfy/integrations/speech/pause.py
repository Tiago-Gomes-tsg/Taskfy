"""When a person who was called to talk has finished, told by how loud the microphone is."""

from __future__ import annotations

import re
import unicodedata

QUIET_SECONDS = 1.3  # A pause this long after speech is the end.
PATIENCE = 7.0  # Without any speech, she gives up.
LONGEST = 25.0  # In a noisy room no pause is found, and what was said until here is the question.
ROOM = 8  # The most noise supposed at first: the person may already be talking.
SPOKEN = 0.25  # Shorter noises, such as a click, are not speech.
FLOOR = 4  # Below this level, from 0 to 100, nobody is talking.

_CALL = re.compile(r"^\W*(?:(?:hey|hei|ei|ey|oi|ola|e ai)\W+)?irm(?:a|ao)s?\W+(?:d[eo]\W+)?olhos?\b\W*")


class Pause:
    """Fed with the level and the time in seconds. The noise of the room is learned from the quietest moments."""

    def __init__(self) -> None:
        self._noise: float | None = None
        self._began = self._last = self._loud_since = None
        self._spoke = False

    def feed(self, level: float, now: float) -> str:
        """`end` when the person finished, `nothing` when nobody spoke, or an empty text."""
        if self._began is None:
            self._began = now
        # It goes down at once and up slowly, so speech is not taken for noise.
        self._noise = min(level, ROOM) if self._noise is None else min(level, self._noise + 0.05)
        if level >= max(FLOOR, self._noise * 2.5):
            if self._loud_since is None or now - self._last > 0.4:
                self._loud_since = now
            self._last = now
            if now - self._loud_since >= SPOKEN:
                self._spoke = True
        if self._spoke:
            return "end" if now - self._last >= QUIET_SECONDS or now - self._began >= LONGEST else ""
        return "nothing" if now - self._began >= PATIENCE else ""


def without_call(text: str) -> str:
    """What was asked, without the "Irmã Olho" said to call her."""
    # One letter stays one letter without its accent, so the places are the same.
    plain = "".join(unicodedata.normalize("NFD", letter)[0] for letter in text).lower()
    found = _CALL.match(plain) if len(plain) == len(text) else None
    return text[found.end() :].strip() if found else text.strip()
