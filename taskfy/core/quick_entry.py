from __future__ import annotations

import re
from datetime import date, timedelta

from taskfy.core.errors import ValidationError
from taskfy.core.statement import parse_cents
from taskfy.core.text import fold

HOW = "Escreva o que foi e quanto. Ex.: almoço 25,90 ontem"
NUMBER = re.compile(r"[+-]?(r\$)?[0-9][0-9.,]*")
DAY = re.compile(r"([0-9]{1,2})/([0-9]{1,2})(?:/([0-9]{4}|[0-9]{2}))?")
SPENT = {"gastei", "paguei", "comprei"}
GOT = {"recebi", "ganhei", "entrou"}
REAIS = {"reais", "real", "conto", "contos"}
SMALL = {
    "a", "o", "as", "os", "um", "uma", "de", "do", "da", "dos", "das", "no", "na", "nos", "nas", "em", "com", "por",
    "pro", "pra", "para",
}  # fmt: skip
AGO = {"hoje": 0, "ontem": 1, "anteontem": 2}


def parse_entry(text: str, today: date) -> tuple[str, int, str]:
    """Read `almoço 25,90 ontem` as its title, cents and day. An expense has negative cents.

    The same rules are in celular/src/planejar.js.
    """
    words = text.split()
    plain = [fold(word).rstrip(".,;:!") for word in words]
    day, words, plain = _take_day(words, plain, today)
    cents, words, plain = _take_amount(words, plain)
    entered = cents > 0 or bool(GOT & set(plain[:1])) or "salario" in plain
    while plain and plain[0] in SPENT | GOT | SMALL:
        words, plain = words[1:], plain[1:]
    while plain and plain[-1] in SMALL:
        words, plain = words[:-1], plain[:-1]
    title = " ".join(words).strip(" .,;:!")
    if not title:
        raise ValidationError(HOW)
    return title[0].upper() + title[1:], abs(cents) if entered else -abs(cents), day.isoformat()


def _take_day(words: list[str], plain: list[str], today: date) -> tuple[date, list[str], list[str]]:
    for index, word in enumerate(plain):
        last = index + 1
        if word in AGO:
            day = today - timedelta(days=AGO[word])
        elif match := DAY.fullmatch(word):
            day = _written_day(match, today)
        elif word == "dia" and last < len(plain) and re.fullmatch(r"0?[1-9]|[12][0-9]|3[01]", plain[last]):
            day, last = _last_day(int(plain[last]), today), last + 1
        else:
            continue
        first = index - 1 if index and plain[index - 1] in ("em", "no", "de", "do") else index
        return day, words[:first] + words[last:], plain[:first] + plain[last:]
    return today, words, plain


def _written_day(match: re.Match[str], today: date) -> date:
    number, month, year = match.groups()
    try:
        if year:
            return date(int(year) + (2000 if len(year) == 2 else 0), int(month), int(number))
        day = date(today.year, int(month), int(number))
        return day if day <= today else date(today.year - 1, int(month), int(number))
    except ValueError as exc:
        raise ValidationError("Esta data não existe. Escreva como 24/12.") from exc


def _last_day(number: int, today: date) -> date:
    """The last time that the month had this day."""
    day = today
    while day.day != number:
        day -= timedelta(days=1)
    return day


def _take_amount(words: list[str], plain: list[str]) -> tuple[int, list[str], list[str]]:
    """The number written as money. Without one, the last number: `2 pizzas 60` costs 60."""
    best = None
    for index, word in enumerate(plain):
        if not NUMBER.fullmatch(word):
            continue
        first = index - 1 if index and plain[index - 1] == "r$" else index
        last = index + 2 if plain[index + 1 : index + 2] and plain[index + 1] in REAIS else index + 1
        sure = 2 if "r$" in word or first < index or last > index + 1 else int(bool(re.search(r"[.,][0-9]{2}$", word)))
        if best is None or sure >= best[0]:
            best = (sure, first, last, word)
    if best is None:
        raise ValidationError(HOW)
    _sure, first, last, word = best
    cents = abs(parse_cents(word.lstrip("+-")))
    if not cents:
        raise ValidationError("O valor não pode ser zero.")
    return cents if word[0] == "+" else -cents, words[:first] + words[last:], plain[:first] + plain[last:]
