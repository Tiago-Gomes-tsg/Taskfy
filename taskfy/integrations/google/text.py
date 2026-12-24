"""What other people wrote, made safe to show, speak and hand to an agent."""

from __future__ import annotations

import unicodedata


def plain(text: object, limit: int = 200) -> str:
    """One line, without what is invisible or changes the direction of the text."""
    shown = "".join(" " if letter in "\r\n\t" else letter for letter in str(text or ""))
    shown = "".join(letter for letter in shown if unicodedata.category(letter) not in ("Cc", "Cf", "Co", "Cs"))
    shown = " ".join(shown.split())
    return shown if len(shown) <= limit else shown[:limit].rstrip() + "…"
