"""What other people wrote, made safe to show, speak and hand to an agent."""

from __future__ import annotations

import re
import unicodedata

# Letters that show nothing, or only an empty space. Text can hide in them, and an agent would still read it.
_BLANK = re.compile(
    "[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2065\u2800\u3164\ufe00-\ufe0f\uffa0\ufff0-\ufff8"
    "\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
)


def plain(text: object, limit: int = 200) -> str:
    """One line, without what is invisible or changes the direction of the text."""
    shown = "".join(" " if letter in "\r\n\t" else letter for letter in str(text or ""))
    shown = "".join(letter for letter in shown if unicodedata.category(letter) not in ("Cc", "Cf", "Co", "Cs"))
    shown = " ".join(_BLANK.sub("", shown).split())
    return shown if len(shown) <= limit else shown[:limit].rstrip() + "…"
