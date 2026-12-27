from __future__ import annotations

import unicodedata


def fold(value: object) -> str:
    """Lowercase text without accents, so that 'saude' matches 'Saúde'."""
    text = str(value or "")
    if text.isascii():
        return text.lower()
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()
