from __future__ import annotations

import unicodedata


def fold(value: object) -> str:
    """Lowercase text without accents, so that 'saude' matches 'Saúde'."""
    decomposed = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(char for char in decomposed if not unicodedata.combining(char)).lower()
