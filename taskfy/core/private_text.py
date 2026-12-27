"""Finds what should not travel between the devices by itself: codes, passwords, cards and keys.

The phone has the same rules in celular/android/.../Segredos.java, and celular/testes/segredos.json tests both.
"""

from __future__ import annotations

import re

_WORDS = re.compile(
    r"c[oó]digo|\bcode\b|verifica|\btoken\b|\botp\b|\bsenha\b|password|passcode|\bpin\b|\b2fa\b|autentica|authentic|one[- ]time|uso [uú]nico|\bclave\b",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"(?<![\d,.])(?:\d{4,8}|\d{3}[ -]\d{3})(?![\d,]|\.\d)")
_MIXED = re.compile(r"(?i:c[oó]digo|\bcode\b|\btoken\b|\botp\b)[^\n]{0,25}?\b(?=[A-Z]*\d)(?=\d*[A-Z])[A-Z0-9]{5,10}\b")
_TOLD = re.compile(r"(?:\bsenha\b|password|passcode)[^\n]{0,30}?(?:\sé\s|\sis\s|[:=])\s*\S{4,}", re.IGNORECASE)
_KEYS = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY|\bsk-[\w-]{16,}|\bgh[pousr]_\w{20,}|\bgithub_pat_\w{20,}|\bAKIA[0-9A-Z]{16}\b|\bxox[a-z]-[\w-]{10,}"
    r"|\bAIza[\w-]{30,}|\beyJ[\w-]{10,400}\.[\w-]{10,4000}\.[\w-]"
)
_CARD = re.compile(r"(?<!\d)\d(?:[ -]?\d){12,18}(?!\d)")
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?:[\w-]+\.)+[A-Za-z]{2,}(?:[/:?#]\S*)?|[a-z][\w+.-]*:\S+|[A-Za-z]:\\.*|~?(?:/[\w.@+-]*)+|\.{1,2}(?:/[\w.@+-]*)+|\.\w[\w.-]*")
# An address with a password inside, such as the one of a database.
_LOGIN = re.compile(r"://[^/\s@]{0,500}:[^/\s@]{1,500}@")
MOST_TEXT = 100_000  # What passes from here is not looked at.


def has_code(text: str) -> bool:
    """A message that seems to bring a verification code or a password."""
    if _TOLD.search(text) or _MIXED.search(text):
        return True
    return bool(_WORDS.search(text) and _NUMBER.search(text))


def is_private(text: str) -> bool:
    """A copied text that seems to be a password, a code, a card or a key."""
    text = text[:MOST_TEXT].strip()
    if _LOGIN.search(text) or _KEYS.search(text) or any(_is_card(found.group()) for found in _CARD.finditer(text)):
        return True
    if len(text) <= 600 and has_code(text):
        return True
    if re.fullmatch(r"\d{4,8}|\d{3}[ -]\d{3}", text):
        return True
    if not 8 <= len(text) <= 64 or re.search(r"\s", text) or _ADDRESS.fullmatch(text):
        return False
    kinds = (r"[a-z]", r"[A-Z]", r"\d", r"[^A-Za-z0-9]")
    return sum(bool(re.search(kind, text)) for kind in kinds) >= 3


def _is_card(text: str) -> bool:
    digits = [int(item) for item in text if item.isdigit()]
    total = 0
    for index, digit in enumerate(reversed(digits)):
        double = digit * 2 if index % 2 else digit
        total += double - 9 if double > 9 else double
    return total % 10 == 0 and any(digits)
