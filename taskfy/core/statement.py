"""Reads the statement that a bank lets the person download, in OFX or CSV. Nothing here talks to a bank.

The rules are repeated in celular/src/extrato.js, and celular/testes/financas.test.js compares both.
"""

from __future__ import annotations

import csv
import hashlib
import html
import re
from dataclasses import dataclass
from datetime import date

from taskfy.core.errors import ValidationError
from taskfy.core.text import fold

LARGEST_FILE = 5_000_000
MOST_LINES = 20_000
MOST_CENTS = 100_000_000_000
LONGEST_TITLE = 120
REAIS = "R$ "
HOW_TO_WRITE = "Escreva o valor em números, como 25,90."
UNKNOWN = "Não reconheci este arquivo. Baixe o extrato do banco em OFX ou em CSV."
DATES = ("data", "date", "dt")
AMOUNTS = ("valor", "amount", "value", "quantia")
INS, OUTS = ("credito", "entrada"), ("debito", "saida")
TITLES = ("descricao", "description", "title", "titulo", "estabelecimento", "lancamento", "historico", "memo", "detalhe")


@dataclass(frozen=True, slots=True)
class Line:
    mark: str  # The same for the same line in another file, or on another device.
    day: str
    title: str
    cents: int


@dataclass(frozen=True, slots=True)
class Statement:
    lines: list[Line]
    card: bool
    inverted: bool  # What was bought is positive, as some banks write in the invoice of a card.


def parse_cents(text: str, *, exact: bool = False) -> int:
    """`exact` is for files in which the last separator always starts the decimals."""
    text = str(text).strip()
    digits = re.sub(r"[^\d.,]", "", text)
    if not re.search(r"\d", digits) or re.search(r"\d\s*[a-ce-z]\s*\d", text, re.IGNORECASE):
        raise ValidationError(HOW_TO_WRITE)
    negative = bool(re.search(r"[-−(]", text)) or bool(re.search(r"\d\s*d$", text, re.IGNORECASE))
    place = max(digits.rfind(","), digits.rfind("."))
    if place >= 0 and not exact:
        kinds = {char for char in digits if char in ",."}
        same = len(kinds) == 1
        if same and (digits.count(digits[place]) > 1 or len(digits) - place - 1 == 3):
            place = -1  # 1.234 is more than a thousand.
    whole = re.sub(r"\D", "", digits[:place] if place >= 0 else digits)
    part = (re.sub(r"\D", "", digits[place + 1 :]) if place >= 0 else "").ljust(3, "0")
    cents = int(whole or 0) * 100 + int(part[:2]) + (part[2] >= "5")
    if cents > MOST_CENTS:
        raise ValidationError("Este valor é grande demais.")
    return -cents if negative else cents


def typed_amount(text: str, cursor: int, before: str = "") -> tuple[str, int]:
    """How an amount looks while it is typed: 1234,5 shows as R$ 1.234,5. Returns the text and the place of the cursor.

    `before` is what was there before the last key, to tell a dot that was typed from the ones that were put here.
    """
    if len(text) - len(before) > 1 or not text.startswith(REAIS):  # Pasted, or typed over everything.
        try:
            cents = abs(parse_cents(text))
        except ValidationError:
            pass
        else:
            shown = REAIS + f"{cents // 100:,}".replace(",", ".") + (f",{cents % 100:02d}" if cents % 100 else "")
            return shown, len(shown)
    elif cursor and text[cursor - 1] == "." and text[: cursor - 1] + text[cursor:] == before:
        text = f"{text[: cursor - 1]},{text[cursor:]}"
    kept, left, comma = "", 0, False  # `left` counts what stays before the cursor.
    for place, char in enumerate(text):
        if char in "0123456789" or (char == "," and not comma):
            if char == "0" and not kept:
                following = text[place + 1 :].lstrip(".")[:1]
                if following and following in "0123456789":
                    continue
            if char == "," and not kept:
                kept, left = "0", left + (place < cursor)
            comma = comma or char == ","
            kept += char
            left += place < cursor
    if not kept:
        return "", 0
    whole, _comma, part = kept.partition(",")
    whole = whole[:9]
    shown = REAIS + f"{int(whole):,}".replace(",", ".") + ("," + part[:2] if comma else "")
    place = len(REAIS)
    while left and place < len(shown):
        left -= shown[place] != "."
        place += 1
    return shown, place


def parse_day(text: str) -> str:
    """The day as 2026-12-24, or nothing."""
    text = text.strip()
    if found := re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)", text):
        year, month, day = map(int, found.groups())
    elif found := re.match(r"(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)", text):
        day, month, year = map(int, found.groups())
        year += 2000 if year < 100 else 0
    elif found := re.match(r"(\d{4})(\d{2})(\d{2})", text):
        year, month, day = map(int, found.groups())
    else:
        return ""
    try:
        return date(year, month, day).isoformat() if 1990 <= year <= 2100 else ""
    except ValueError:
        return ""


def clean_title(text: str) -> str:
    return " ".join(html.unescape(text).split())[:LONGEST_TITLE].strip()


def decode(data: bytes) -> str:
    if len(data) > LARGEST_FILE:
        raise ValidationError("Este arquivo é grande demais para um extrato.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", "replace")


def read_statement(data: bytes) -> Statement:
    text = decode(data)
    if re.search(r"<STMTTRN>", text, re.IGNORECASE):
        found, account, card = _ofx(text)
        inverted = card and sum(1 if cents > 0 else -1 for _day, _title, cents in found) > 0
    elif re.search(r"<OFX>", text, re.IGNORECASE):
        raise ValidationError("Este extrato não tem nenhum lançamento.")
    else:
        found, account, card = _csv(text)
        inverted = card
    if not found:
        raise ValidationError(UNKNOWN)
    if len(found) > MOST_LINES:
        raise ValidationError("Este extrato tem lançamentos demais. Baixe um período menor.")
    seen: dict[str, int] = {}
    lines = []
    for day, title, cents in found:
        key = f"{account}|{day}|{cents}|{fold(title)}"
        seen[key] = seen.get(key, 0) + 1  # Two equal purchases in one day are two lines.
        lines.append(Line(hashlib.sha1(f"{key}|{seen[key]}".encode()).hexdigest()[:32], day, title, cents))
    return Statement(lines, card, inverted)


def _ofx(text: str) -> tuple[list[tuple[str, str, int]], str, bool]:
    def tag(name: str, part: str) -> str:
        found = re.search(rf"<{name}>([^<\r\n]*)", part, re.IGNORECASE)
        return found[1].strip() if found else ""

    found = []
    for part in re.split(r"<STMTTRN>", text, flags=re.IGNORECASE)[1:]:
        part = re.split(r"</STMTTRN>|</BANKTRANLIST>", part, maxsplit=1, flags=re.IGNORECASE)[0]
        day, amount = parse_day(tag("DTPOSTED", part)), tag("TRNAMT", part)
        if not day or not amount:
            continue
        cents = parse_cents(amount, exact=True)
        title = clean_title(tag("MEMO", part)) or clean_title(tag("NAME", part)) or "Sem descrição"
        if cents:
            found.append((day, title, cents))
    return found, tag("ACCTID", text), bool(re.search(r"<CREDITCARDMSGSRSV1>", text, re.IGNORECASE))


def _csv(text: str) -> tuple[list[tuple[str, str, int]], str, bool]:
    first = text[:20_000]
    mark = max(";,\t", key=first.count)
    rows = [[cell.strip() for cell in row] for row in csv.reader(text.splitlines(), delimiter=mark)]
    for index, row in enumerate(rows[:40]):
        names = [fold(cell) for cell in row]
        day = _column(names, DATES)
        amount, enters, leaves = _column(names, AMOUNTS), _column(names, INS), _column(names, OUTS)
        titles = [place for word in TITLES if (place := _column(names, (word,))) not in (None, day)]
        if day is None or not titles or (amount is None and enters is None and leaves is None):
            continue
        found = []
        for cells in rows[index + 1 :]:
            cell = lambda place, cells=cells: cells[place] if place is not None and place < len(cells) else ""  # noqa: E731
            when = parse_day(cell(day))
            title = clean_title(next((cell(place) for place in titles if cell(place)), "")) or "Sem descrição"
            if not when or fold(title).startswith("saldo"):
                continue
            try:
                if amount is not None:
                    cents = parse_cents(cell(amount))
                elif cell(enters):
                    cents = abs(parse_cents(cell(enters)))
                else:
                    cents = 0
                if amount is None and not cents and cell(leaves):
                    cents = -abs(parse_cents(cell(leaves)))
            except ValidationError:
                continue
            if cents:
                found.append((when, title, cents))
        # The card of Nubank comes with these names, and with what was bought as a positive amount.
        return found, "", "title" in names and "amount" in names
    return [], "", False


def _column(names: list[str], words: tuple[str, ...]) -> int | None:
    """The first column that is, or starts with, one of the words."""
    for word in words:
        for index, name in enumerate(names):
            if name == word or name.startswith((word + " ", word + "(")):
                return index
    return None
