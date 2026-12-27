"""Study rounds and card files, without any interface."""

from __future__ import annotations

import csv
import html
import random
import re
from pathlib import Path

from taskfy.core.errors import ValidationError
from taskfy.core.models.entities import Flashcard
from taskfy.core.text import fold

MAX_IMPORT_BYTES = 10 * 1024 * 1024
SEPARATORS = {"tab": "\t", "comma": ",", "semicolon": ";", "pipe": "|", "space": " ", "colon": ":"}


class StudyRound:
    """Goes through the cards once. A missed card comes back at the end until it is answered right."""

    def __init__(self, cards: list[Flashcard]):
        self.queue = list(cards)
        self.total = len(cards)
        self.missed: list[Flashcard] = []
        self.done = 0

    @property
    def card(self) -> Flashcard | None:
        return self.queue[0] if self.queue else None

    @property
    def right_first_time(self) -> int:
        return self.total - len(self.missed)

    def answer(self, remembered: bool) -> None:
        card = self.queue.pop(0)
        if remembered:
            self.done += 1
            return
        if card.id not in {item.id for item in self.missed}:
            self.missed.append(card)
        self.queue.append(card)


def choices_for(card: Flashcard, cards: list[Flashcard], count: int = 4) -> list[str]:
    """The right answer among answers of other cards, first from the same deck."""
    seen = {normalized(card.back)}
    others: list[str] = []
    pool = random.sample(cards, len(cards))
    pool.sort(key=lambda item: item.deck_id != card.deck_id)
    for item in pool:
        key = normalized(item.back)
        # Two cards with the same question can both be right.
        if key not in seen and normalized(item.front) != normalized(card.front):
            seen.add(key)
            others.append(item.back)
        if len(others) == count - 1:
            break
    return random.sample([card.back, *others], len(others) + 1)


def normalized(text: str) -> str:
    """Text without accents, case, punctuation or extra spaces. Symbols alone are kept as they are."""
    folded = fold(text)
    return " ".join(re.sub(r"[^\w\s+\-*/=<>%]", " ", folded).split()) or folded.strip()


def same_answer(typed: str, expected: str) -> bool:
    return bool(typed.strip()) and normalized(typed) == normalized(expected)


MOST_HEADERS = 50


def read_cards(path: Path) -> list[tuple[str, str]]:
    """Read question and answer pairs from a CSV or TXT file, including the text exported by Anki."""
    try:
        if path.stat().st_size > MAX_IMPORT_BYTES:
            raise ValidationError("Este arquivo é grande demais. O limite é 10 MB.")
        raw = path.read_bytes()
    except OSError as exc:
        raise ValidationError("Não foi possível abrir este arquivo.") from exc
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")  # What Excel writes in Windows.

    lines = text.splitlines(keepends=True)
    options: dict[str, str] = {}
    start = 0
    while start < min(len(lines), MOST_HEADERS) and (header := re.match(r"#([\w ]{1,60}):(.*)", lines[start])):
        options[header[1].strip().lower()] = header[2].strip()
        start += 1
    lines = lines[start:]
    skipped = {int(value) - 1 for key, value in options.items() if key.endswith(" column") and value.isdigit()}
    named = options.get("separator", "")
    separator = SEPARATORS.get(named.lower(), named[:1]) or _guess_separator(lines)
    is_html = options.get("html", "").lower() == "true"

    cards = []
    try:
        for values in csv.reader(lines, delimiter=separator):
            fields = [_clean(v, is_html) for index, v in enumerate(values) if index not in skipped]
            if len(fields) >= 2 and fields[0] and fields[1]:
                cards.append((fields[0], fields[1]))
    except csv.Error as exc:
        raise ValidationError("Não foi possível ler este arquivo.") from exc
    if cards and tuple(map(normalized, cards[0])) in {("pergunta", "resposta"), ("frente", "verso"), ("front", "back")}:
        cards.pop(0)
    if not cards:
        raise ValidationError("Nenhum cartão encontrado. Use uma linha por cartão, com pergunta;resposta.")
    return cards


def _guess_separator(lines: list[str]) -> str:
    sample = [line for line in lines if line.strip()][:50]
    return max("\t;,", key=lambda mark: sum(mark in line for line in sample))


def _clean(value: str, is_html: bool) -> str:
    if is_html:
        value = re.sub(r"(?i)<br\s*/?>|</(div|p|li)>", "\n", value)
        value = html.unescape(re.sub(r"<[^<>]+>", "", value))
    return value.replace("\xa0", " ").strip()
