"""The expressions of an Obsidian Base, used in its filters and formulas: `status == "feito" && file.hasTag("casa")`.

celular/src/expressoes.js reads the same language, and a test compares both. What is unknown here is an error with a
clear message, never a guess.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from functools import cmp_to_key

from taskfy.core.errors import ValidationError
from taskfy.core.text import fold

LONGEST, DEEPEST, STEPS, LONGEST_TEXT = 5000, 60, 50_000, 100_000
TOKEN = re.compile(
    r"\s*(?:(?P<number>\d+(?:\.\d+)?)|(?P<text>\"(?:[^\"\\]|\\.)*\"|'(?:[^'\\]|\\.)*')|(?P<name>[^\W\d][\w]*)"
    r"|(?P<mark>&&|\|\||==|!=|>=|<=|[-+*/%()<>!.,\[\]]))",
    re.DOTALL,
)
BINARY = {"||": 1, "&&": 2, "==": 3, "!=": 3, "<": 4, ">": 4, "<=": 4, ">=": 4, "+": 5, "-": 5, "*": 6, "/": 6, "%": 6}
ISO = re.compile(r"(\d{4})-(\d\d)-(\d\d)(?:[T ](\d\d):(\d\d)(?::(\d\d)(?:\.\d+)?)?)?")
WIKI = re.compile(r"!?\[\[([^\[\]|\n]+)(?:\|([^\[\]\n]*))?\]\]")
PERIOD = re.compile(r"\s*([+-]?\d+(?:\.\d+)?)\s*([A-Za-z]+)")
UNITS = {
    **dict.fromkeys(("s", "second", "seconds"), 1000), **dict.fromkeys(("m", "minute", "minutes"), 60_000),
    **dict.fromkeys(("h", "hour", "hours"), 3_600_000), **dict.fromkeys(("d", "day", "days"), 86_400_000),
    **dict.fromkeys(("w", "week", "weeks"), 604_800_000),
}  # fmt: skip
MONTHS = {**dict.fromkeys(("M", "month", "months"), 1), **dict.fromkeys(("y", "year", "years"), 12)}
MONTH_NAMES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
DAY_NAMES = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado", "domingo"]


class Problem(ValidationError):
    """An expression that cannot be read or calculated."""


@dataclass(frozen=True)
class Period:
    milliseconds: float
    months: float = 0


@dataclass(frozen=True)
class Link:
    target: str
    shown: str = ""

    def name(self) -> str:
        return self.shown or re.sub(r"\.md$", "", self.target.split("#")[0].split("/")[-1], flags=re.IGNORECASE)


class File:
    """What the expressions may ask of a file. `bases.py` gives the answers."""

    path = ""

    def field(self, name: str) -> object:
        raise NotImplementedError

    def has_tag(self, tag: str) -> bool:
        raise NotImplementedError

    def has_link(self, target: str) -> bool:
        raise NotImplementedError

    def properties(self) -> dict[str, object]:
        raise NotImplementedError


# Reading


def read(text: str) -> list:
    """The tree of an expression: lists that begin with the kind of the node."""
    if len(text) > LONGEST:
        raise Problem("A expressão é longa demais.")
    tokens, at = [], 0
    while text[at:].strip():
        if not (found := TOKEN.match(text, at)):
            sign = text[at:].strip()[0]
            raise Problem(f"Não entendi “{sign}” em “{text.strip()[:80]}”.")
        tokens.append((found.lastgroup, found.group(found.lastgroup)))
        at = found.end()
    if not tokens:
        raise Problem("Escreva a expressão.")
    return _Reader(tokens, text.strip()[:80]).all()


class _Reader:
    def __init__(self, tokens: list[tuple[str, str]], text: str):
        self.tokens, self.text, self.at, self.depth = tokens, text, 0, 0

    def all(self) -> list:
        tree = self.binary(1)
        if self.at < len(self.tokens):
            raise Problem(f"Não entendi “{self.tokens[self.at][1]}” em “{self.text}”.")
        return tree

    def next_is(self, *marks: str) -> bool:
        return self.at < len(self.tokens) and self.tokens[self.at][0] == "mark" and self.tokens[self.at][1] in marks

    def take(self, mark: str) -> None:
        if not self.next_is(mark):
            raise Problem(f"Falta “{mark}” em “{self.text}”.")
        self.at += 1

    def binary(self, level: int) -> list:
        self.depth += 1
        if self.depth > DEEPEST:
            raise Problem("A expressão tem parênteses demais.")
        left = self.unary()
        while self.at < len(self.tokens) and self.tokens[self.at][0] == "mark" and BINARY.get(self.tokens[self.at][1], 0) >= level:
            mark = self.tokens[self.at][1]
            self.at += 1
            left = ["binary", mark, left, self.binary(BINARY[mark] + 1)]
        self.depth -= 1
        return left

    def unary(self) -> list:
        if self.next_is("!", "-"):
            mark = self.tokens[self.at][1]
            self.at += 1
            self.depth += 1
            if self.depth > DEEPEST:
                raise Problem("A expressão tem sinais demais.")
            inside = self.unary()
            self.depth -= 1
            return ["unary", mark, inside]
        return self.after(self.first())

    def first(self) -> list:
        if self.at >= len(self.tokens):
            raise Problem(f"Falta alguma coisa no fim de “{self.text}”.")
        kind, text = self.tokens[self.at]
        self.at += 1
        if kind == "number":
            return ["value", _tidy(float(text))]
        if kind == "text":
            return ["value", _unquoted(text)]
        if kind == "name":
            if text in ("true", "false", "null"):
                return ["value", {"true": True, "false": False, "null": None}[text]]
            if self.next_is("("):
                return ["call", text, self.inside(")")]
            return ["name", text]
        if text == "(":
            tree = self.binary(1)
            self.take(")")
            return tree
        if text == "[":
            self.at -= 1
            return ["list", self.inside("]")]
        if text == "/":
            raise Problem("Expressões regulares (entre barras) ainda não funcionam no Taskfy.")
        raise Problem(f"Não entendi “{text}” em “{self.text}”.")

    def inside(self, end: str) -> list:
        """What is between brackets, after the one that opens."""
        self.at += 1
        items = []
        while not self.next_is(end):
            items.append(self.binary(1))
            if not self.next_is(end):
                self.take(",")
        self.at += 1
        return items

    def after(self, tree: list) -> list:
        while self.next_is(".", "["):
            if self.next_is("["):
                self.at += 1
                tree = ["item", tree, self.binary(1)]
                self.take("]")
                continue
            self.at += 1
            if self.at >= len(self.tokens) or self.tokens[self.at][0] != "name":
                raise Problem(f"Falta um nome depois do ponto em “{self.text}”.")
            name = self.tokens[self.at][1]
            self.at += 1
            tree = ["method", tree, name, self.inside(")")] if self.next_is("(") else ["field", tree, name]
        return tree


def _unquoted(text: str) -> str:
    return re.sub(r"\\(.)", lambda found: {"n": "\n", "t": "\t"}.get(found.group(1), found.group(1)), text[1:-1], flags=re.DOTALL)


# Values


def _tidy(number: float) -> int | float:
    return int(number) if isinstance(number, float) and number.is_integer() and abs(number) < 1e15 else number


def is_number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def read_date(text: str) -> datetime | None:
    if found := ISO.match(text.strip()):
        try:
            return datetime(*(int(part or 0) for part in found.groups()))
        except ValueError:
            return None
    return None


def typed(value: object) -> object:
    """A property as the expressions see it: dates and links are more than text."""
    if isinstance(value, str):
        if ISO.fullmatch(re.sub(r"(?:Z|[+-]\d\d:?\d\d)$", "", value.strip())) and (moment := read_date(value)):
            return moment
        if found := WIKI.fullmatch(value.strip()):
            return Link(found.group(1).strip(), (found.group(2) or "").strip())
        return value
    if isinstance(value, list):
        return [typed(item) for item in value]
    if isinstance(value, dict):
        return {str(name): typed(item) for name, item in value.items()}
    return _tidy(value) if isinstance(value, float) else value


def read_period(text: str) -> Period | None:
    at, milliseconds, months, text = 0, 0.0, 0.0, text.strip()
    while at < len(text):
        found = PERIOD.match(text, at)
        unit = found and (found.group(2) if len(found.group(2)) == 1 else found.group(2).lower())
        if not found or (unit not in UNITS and unit not in MONTHS):
            return None
        amount = float(found.group(1))
        milliseconds += amount * UNITS.get(unit, 0)
        months += amount * MONTHS.get(unit, 0)
        at = found.end()
    return Period(_tidy(milliseconds), _tidy(months)) if text else None


def _moved(moment: datetime, period: Period, sign: int) -> datetime:
    try:
        if period.months:
            months = moment.year * 12 + moment.month - 1 + sign * int(period.months)
            year, month = months // 12, months % 12 + 1
            last = (datetime(year + month // 12, month % 12 + 1, 1) - timedelta(days=1)).day
            moment = moment.replace(year=year, month=month, day=min(moment.day, last))
        return moment + timedelta(milliseconds=sign * period.milliseconds)
    except (OverflowError, ValueError):
        raise Problem("A data passa do que o calendário alcança.") from None


def truthy(value: object) -> bool:
    return not (value is None or value is False or value == "" or (is_number(value) and (value == 0 or value != value)) or value in ([], {}))


def _number_text(value: float) -> str:
    if isinstance(value, float) and not math.isfinite(value):
        return "NaN" if value != value else ("Infinity" if value > 0 else "-Infinity")
    return str(int(value)) if float(value).is_integer() and abs(value) < 1e21 else str(value)


def date_text(value: datetime) -> str:
    return f"{value:%Y-%m-%d}" + (f" {value:%H:%M}" if (value.hour, value.minute, value.second) != (0, 0, 0) else "")


def to_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if is_number(value):
        return _number_text(value)
    if isinstance(value, datetime):
        return date_text(value)
    if isinstance(value, Period):
        return _period_text(value)
    if isinstance(value, Link):
        return value.name()
    if isinstance(value, File):
        return value.path
    if isinstance(value, list):
        return ", ".join(to_text(item) for item in value)
    if isinstance(value, dict):
        return ", ".join(f"{name}: {to_text(item)}" for name, item in value.items())
    return str(value)


def _period_text(value: Period) -> str:
    parts = [(value.months, "mês", "meses")] if value.months else []
    rest = abs(value.milliseconds) / 1000
    for size, one, many in ((86_400, "dia", "dias"), (3600, "hora", "horas"), (60, "minuto", "minutos")):
        amount, rest = divmod(rest, size)
        if amount:
            parts.append((amount, one, many))
    text = " ".join(f"{_number_text(amount)} {one if amount == 1 else many}" for amount, one, many in parts[:2])
    return ("-" if value.milliseconds < 0 and text else "") + (text or "0 minutos")


def shown(value: object) -> str:
    """The text of a cell."""
    return {True: "sim", False: "não"}[value] if isinstance(value, bool) else to_text(value)


def _pair(one: object, other: object) -> tuple[object, object]:
    """A date and a text, or a link and a text, as two things of the same kind."""
    if isinstance(one, datetime) and isinstance(other, str):
        return one, read_date(other)
    if isinstance(other, datetime) and isinstance(one, str):
        return read_date(one), other
    if isinstance(one, Link) or isinstance(other, Link):
        return _place(one), _place(other)
    return one, other


def _place(value: object) -> object:
    if isinstance(value, Link):
        value = value.target
    elif isinstance(value, File):
        value = value.path
    if not isinstance(value, str):
        return value
    if found := WIKI.fullmatch(value.strip()):
        value = found.group(1)
    return re.sub(r"\.md$", "", value.strip(), flags=re.IGNORECASE).split("/")[-1].lower()


def same(one: object, other: object) -> bool:
    one, other = _pair(one, other)
    if isinstance(one, list) and isinstance(other, list):
        return len(one) == len(other) and all(same(a, b) for a, b in zip(one, other, strict=True))
    if isinstance(one, File) and isinstance(other, File):
        return one.path == other.path
    if isinstance(one, bool) or isinstance(other, bool):
        return one is other
    return type(one) is type(other) and one == other if not (is_number(one) and is_number(other)) else one == other


def _kind(value: object) -> int:
    return 0 if is_number(value) else 1 if isinstance(value, datetime) else 2 if isinstance(value, bool) else 3


def order(one: object, other: object) -> int:
    """For sorting. Numbers, dates, yes or no, and then the texts."""
    if _kind(one) != _kind(other):
        return _kind(one) - _kind(other)
    if _kind(one) == 3:
        one, other = to_text(one), to_text(other)
        one, other = (fold(one), one), (fold(other), other)
    return (one > other) - (one < other)


# Calculating


class Scope:
    """What the names of an expression mean: one note, its formulas, and where the base is shown."""

    def __init__(self, file: File, formulas: dict[str, str], now: datetime, here: File | None = None, open_file: Callable[[str], File | None] = lambda _path: None):
        self.file, self.formulas, self.now, self.here, self.open_file = file, formulas, now, here, open_file
        self.steps, self._done, self._doing, self.extra = 0, {}, set(), {}

    def prop(self, name: str) -> object:
        return _find(self.file.properties(), name)

    def formula(self, name: str) -> object:
        if name not in self.formulas:
            raise Problem(f"A fórmula “{name}” não existe nesta base.")
        if name in self._doing:
            raise Problem(f"A fórmula “{name}” depende dela mesma.")
        if name not in self._done:
            self._doing.add(name)
            try:
                self._done[name] = self.calculate(cached(str(self.formulas[name])))
            finally:
                self._doing.discard(name)
        return self._done[name]

    def calculate(self, tree: list) -> object:
        self.steps += 1
        if self.steps > STEPS:
            raise Problem("A conta é longa demais.")
        kind = tree[0]
        if kind == "value":
            return tree[1]
        if kind == "list":
            return [self.calculate(item) for item in tree[1]]
        if kind == "name":
            return self._name(tree[1])
        if kind == "unary":
            value = self.calculate(tree[2])
            if tree[1] == "!":
                return not truthy(value)
            if is_number(value):
                return -value
            return None
        if kind == "binary":
            return self._binary(tree[1], tree[2], tree[3])
        if kind == "call":
            return self._call(tree[1], tree[2])
        if kind == "field" and tree[1][0] == "name" and tree[1][1] in ("note", "formula") and tree[1][1] not in self.extra:
            return self.prop(tree[2]) if tree[1][1] == "note" else self.formula(tree[2])
        if kind == "item":
            name = self.calculate(tree[2])
            if tree[1] in (["name", "note"], ["name", "formula"]):
                return self.prop(to_text(name)) if tree[1][1] == "note" else self.formula(to_text(name))
            return _item(self.calculate(tree[1]), name)
        owner = self.calculate(tree[1])
        return _field(owner, tree[2]) if kind == "field" else self._method(owner, tree[2], tree[3])

    def _name(self, name: str) -> object:
        if name in self.extra:
            return self.extra[name]
        if name == "file":
            return self.file
        if name == "this":
            return self.here
        if name == "note":
            return self.file.properties()
        return self.prop(name)

    def _binary(self, mark: str, left: list, right: list) -> object:
        if mark in ("&&", "||"):
            first = truthy(self.calculate(left))
            return truthy(self.calculate(right)) if first == (mark == "&&") else first
        one, other = self.calculate(left), self.calculate(right)
        if mark in ("==", "!="):
            return same(one, other) == (mark == "==")
        if mark in ("<", ">", "<=", ">="):
            one, other = _pair(one, other)
            if isinstance(one, Period) and isinstance(other, Period):
                one, other = _length(one), _length(other)
            alike = (is_number(one) and is_number(other)) or (type(one) is type(other) and isinstance(one, (str, datetime)))
            return alike and {"<": one < other, ">": one > other, "<=": one <= other, ">=": one >= other}[mark]
        return _sum(mark, one, other)

    def _call(self, name: str, args: list) -> object:
        if name == "if":
            _count(name, args, 2, 3)
            chosen = 1 if truthy(self.calculate(args[0])) else 2
            return self.calculate(args[chosen]) if chosen < len(args) else None
        if name not in FUNCTIONS:
            raise Problem(f"A função “{name}” ainda não funciona no Taskfy.")
        values = [self.calculate(item) for item in args]
        if name in ("now", "today"):
            return self.now if name == "now" else self.now.replace(hour=0, minute=0, second=0, microsecond=0)
        if name in ("max", "min"):
            numbers = [item for item in values if is_number(item)]
            return (max if name == "max" else min)(numbers, default=None)
        _count(name, args, 1, 2 if name == "link" else 1)
        value = values[0]
        if name == "date":
            return value if isinstance(value, datetime) else read_date(value) if isinstance(value, str) else None
        if name == "duration":
            if isinstance(value, Period):
                return value
            if (period := read_period(to_text(value))) is None:
                raise Problem(f"“{to_text(value)[:40]}” não é um tempo, como 1 week ou 3d.")
            return period
        if name == "list":
            return value if isinstance(value, list) else [] if value is None else [value]
        if name == "number":
            return _to_number(value)
        if name == "link":
            return Link(value.path if isinstance(value, File) else value.target if isinstance(value, Link) else to_text(value), to_text(values[1]) if len(values) > 1 else "")
        return value if isinstance(value, File) else self.open_file(value.target if isinstance(value, Link) else to_text(value))

    def _method(self, owner: object, name: str, args: list) -> object:
        if isinstance(owner, list) and name in ("filter", "map"):
            _count(name, args, 1, 1)
            before, found = self.extra, []
            for index, item in enumerate(owner):
                self.extra = before | {"value": item, "index": index}
                result = self.calculate(args[0])
                found += [result] if name == "map" else [item] if truthy(result) else []
            self.extra = before
            return found
        return _method(owner, name, [self.calculate(item) for item in args], self.now)


FUNCTIONS = {"now", "today", "max", "min", "date", "duration", "list", "number", "link", "file"}
_trees: dict[str, list] = {}


def cached(text: str) -> list:
    if text not in _trees:
        if len(_trees) > 500:
            _trees.clear()
        _trees[text] = read(text)
    return _trees[text]


def _count(name: str, args: list, least: int, most: int) -> None:
    if not least <= len(args) <= most:
        raise Problem(f"“{name}” recebe {least if least == most else f'de {least} a {most}'} valor{'es' if most > 1 else ''}.")


def _find(values: dict, name: str) -> object:
    if name in values:
        return values[name]
    return next((value for key, value in values.items() if key.lower() == name.lower()), None)


def _to_number(value: object) -> object:
    if isinstance(value, bool):
        return int(value)
    if is_number(value):
        return value
    if isinstance(value, datetime):
        return int(value.timestamp() * 1000)
    text = to_text(value).strip()
    return _tidy(float(text)) if re.fullmatch(r"[+-]?\d+(\.\d+)?", text) else None


def _length(period: Period) -> float:
    return period.milliseconds + period.months * 30 * 86_400_000


def _sum(mark: str, one: object, other: object) -> object:
    if is_number(one) and is_number(other):
        if mark in "/%" and other == 0:
            return None
        # Like the phone, that has only one kind of number.
        a, b = float(one), float(other)
        return _tidy({"+": a + b, "-": a - b, "*": a * b}[mark] if mark in "+-*" else a / b if mark == "/" else math.fmod(a, b))
    if isinstance(one, datetime) and mark in "+-":
        if isinstance(other, datetime) and mark == "-":
            return Period(_tidy(round((one - other) / timedelta(milliseconds=1), 0)))
        period = other if isinstance(other, Period) else read_period(other) if isinstance(other, str) else None
        if period:
            return _moved(one, period, 1 if mark == "+" else -1)
    if isinstance(one, Period) and isinstance(other, Period) and mark in "+-":
        sign = 1 if mark == "+" else -1
        return Period(one.milliseconds + sign * other.milliseconds, one.months + sign * other.months)
    if isinstance(one, Period) and is_number(other) and mark == "*":
        return Period(_tidy(one.milliseconds * float(other)), _tidy(one.months * float(other)))
    if mark == "+" and (isinstance(one, str) or isinstance(other, str)):
        return _short(to_text(one) + to_text(other))
    if one is None or other is None:
        return None
    raise Problem(f"Não dá para fazer “{mark}” entre “{to_text(one)[:30]}” e “{to_text(other)[:30]}”.")


def _short(text: str) -> str:
    if len(text) > LONGEST_TEXT:
        raise Problem("O texto da conta ficou longo demais.")
    return text


def _item(owner: object, name: object) -> object:
    if isinstance(owner, (list, str)) and is_number(name):
        return owner[int(name)] if 0 <= name < len(owner) else None
    return _field(owner, to_text(name))


def _field(owner: object, name: str) -> object:
    if owner is None:
        return None
    if isinstance(owner, File):
        return owner.field(name)
    if isinstance(owner, dict):
        return _find(owner, name)
    if name == "length" and isinstance(owner, (str, list)):
        return len(owner)
    if isinstance(owner, datetime) and name in ("year", "month", "day", "hour", "minute", "second", "millisecond"):
        return owner.microsecond // 1000 if name == "millisecond" else getattr(owner, name)
    if isinstance(owner, Period) and name in ("days", "hours", "minutes", "seconds", "milliseconds"):
        return _tidy(_length(owner) / {"days": 86_400_000, "hours": 3_600_000, "minutes": 60_000, "seconds": 1000, "milliseconds": 1}[name])
    raise Problem(f"“{name}” não existe em “{to_text(owner)[:30]}”.")


def _has(owner: object, wanted: object) -> bool:
    if isinstance(owner, list):
        # A tag is written with or without its mark.
        return any(same(item, wanted) or (isinstance(item, str) and item[:1] == "#" and item[1:] == wanted) for item in owner)
    return to_text(wanted).lower() in to_text(owner).lower()


def _method(owner: object, name: str, args: list, now: datetime) -> object:
    if name == "isEmpty":
        return owner is None or owner in ("", [], {})
    if name == "isTruthy":
        return truthy(owner)
    if name == "toString":
        return to_text(owner)
    if name == "isType":
        _count(name, args, 1, 1)
        return _type(owner) == to_text(args[0]).lower()
    if owner is None:
        return False if name.startswith(("contains", "has", "in", "starts", "ends")) else None
    if name in ("contains", "containsAny", "containsAll") and isinstance(owner, (str, list, Link)):
        _count(name, args, 1, 1 if name == "contains" else 50)
        return (all if name == "containsAll" else any)(_has(owner, item) for item in args)
    for kind, methods in METHODS:
        if isinstance(owner, kind) and not (isinstance(owner, bool) and kind is not bool) and name in methods:
            least, most, work = methods[name]
            _count(name, args, least, most)
            return work(owner, now, *args)
    raise Problem(f"A função “{name}” ainda não funciona no Taskfy para “{to_text(owner)[:30]}”.")


def _type(value: object) -> str:
    kinds = ((bool, "boolean"), ((int, float), "number"), (str, "string"), (datetime, "date"), (Period, "duration"), (list, "list"), (Link, "link"), (File, "file"))
    return "null" if value is None else next((name for kind, name in kinds if isinstance(value, kind)), "object")


def _whole(value: object, usual: int = 0) -> int:
    return int(max(-1e9, min(1e9, value))) if is_number(value) and value == value else usual


def _round(value: float, _now: datetime, digits: object = 0) -> object:
    size = 10 ** max(0, min(10, _whole(digits)))
    return _tidy(math.floor(float(value) * size + 0.5) / size)


def _fixed(value: float, _now: datetime, digits: object = 0) -> str:
    places = max(0, min(10, _whole(digits)))
    return f"{Decimal(float(value)).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP):f}"


def _slice(value, _now: datetime, start: object, end: object = None):
    return value[_whole(start) : None if end is None else _whole(end)]


def _repeat(value: str, _now: datetime, times: object) -> str:
    count = max(0, _whole(times))
    if count * len(value) > LONGEST_TEXT:
        raise Problem("O texto da conta ficou longo demais.")
    return value * count


def _split(value: str, _now: datetime, mark: object, most: object = None) -> list:
    parts = value.split(to_text(mark)) if to_text(mark) else list(value)
    return parts if most is None else parts[: max(0, _whole(most))]


def _replace(value: str, _now: datetime, old: object, new: object) -> str:
    return _short(value.replace(to_text(old), to_text(new))) if to_text(old) else value


def _unique(value: list, _now: datetime) -> list:
    found: list = []
    for item in value[:2000]:
        if not any(same(item, other) for other in found):
            found.append(item)
    return found


def _numbers(value: list) -> list[float]:
    return [float(item) for item in value if is_number(item)]


def format_date(value: datetime, _now: datetime, shape: object) -> str:
    month, day = MONTH_NAMES[value.month - 1], DAY_NAMES[value.weekday()]
    parts = {
        "YYYY": f"{value.year:04}", "YY": f"{value.year % 100:02}", "MMMM": month, "MMM": month[:3], "MM": f"{value.month:02}", "M": str(value.month),
        "DD": f"{value.day:02}", "D": str(value.day), "dddd": day, "ddd": day[:3], "HH": f"{value.hour:02}", "H": str(value.hour),
        "mm": f"{value.minute:02}", "m": str(value.minute), "ss": f"{value.second:02}", "s": str(value.second),
    }  # fmt: skip
    return re.sub(r"\[([^\]]*)\]|YYYY|YY|MMMM|MMM|MM|M|DD|D|dddd|ddd|HH|H|mm|m|ss|s", lambda found: found.group(1) if found.group(1) is not None else parts[found.group()], to_text(shape))


def _relative(value: datetime, now: datetime) -> str:
    days = (value.date() - now.date()).days
    if abs(days) < 2:
        return ("ontem", "hoje", "amanhã")[days + 1]
    amount, one, many = next((abs(days) // size, one, many) for size, one, many in ((365, "ano", "anos"), (30, "mês", "meses"), (1, "dia", "dias")) if abs(days) >= size)
    return f"{'em' if days > 0 else 'há'} {amount} {one if amount == 1 else many}"


def _in_folder(file: File, _now: datetime, folder: object) -> bool:
    folder = to_text(folder).strip("/").lower()
    return not folder or file.path.lower().startswith(folder + "/")


METHODS = (
    (File, {
        "hasTag": (1, 50, lambda file, _now, *tags: any(file.has_tag(to_text(tag)) for tag in tags)),
        "hasLink": (1, 1, lambda file, _now, target: file.has_link(target.path if isinstance(target, File) else target.target if isinstance(target, Link) else to_text(target))),
        "inFolder": (1, 1, _in_folder),
        "hasProperty": (1, 1, lambda file, _now, name: any(key.lower() == to_text(name).lower() for key in file.properties())),
        "asLink": (0, 1, lambda file, _now, text="": Link(file.path, to_text(text))),
    }),
    ((int, float), {
        "abs": (0, 0, lambda value, _now: abs(value)), "ceil": (0, 0, lambda value, _now: math.ceil(value)),
        "floor": (0, 0, lambda value, _now: math.floor(value)), "round": (0, 1, _round), "toFixed": (0, 1, _fixed),
    }),
    (str, {
        "startsWith": (1, 1, lambda value, _now, start: value.startswith(to_text(start))),
        "endsWith": (1, 1, lambda value, _now, end: value.endswith(to_text(end))),
        "lower": (0, 0, lambda value, _now: value.lower()), "upper": (0, 0, lambda value, _now: value.upper()),
        "title": (0, 0, lambda value, _now: re.sub(r"\S+", lambda word: word.group()[:1].upper() + word.group()[1:].lower(), value)),
        "trim": (0, 0, lambda value, _now: value.strip()), "slice": (1, 2, _slice), "split": (1, 2, _split), "replace": (2, 2, _replace),
        "repeat": (1, 1, _repeat), "reverse": (0, 0, lambda value, _now: value[::-1]),
    }),
    (datetime, {
        "format": (1, 1, format_date), "date": (0, 0, lambda value, _now: value.replace(hour=0, minute=0, second=0, microsecond=0)),
        "time": (0, 0, lambda value, _now: f"{value:%H:%M:%S}"), "relative": (0, 0, _relative),
    }),
    (list, {
        "join": (1, 1, lambda value, _now, mark: _short(to_text(mark).join(to_text(item) for item in value))),
        "sort": (0, 0, lambda value, _now: sorted([item for item in value if item is not None], key=cmp_to_key(order)) + [None for item in value if item is None]),
        "unique": (0, 0, _unique), "reverse": (0, 0, lambda value, _now: value[::-1]), "slice": (1, 2, _slice),
        "flat": (0, 0, lambda value, _now: [inner for item in value for inner in (item if isinstance(item, list) else [item])]),
        "sum": (0, 0, lambda value, _now: _tidy(math.fsum(_numbers(value)))),
        "mean": (0, 0, lambda value, _now: _tidy(math.fsum(_numbers(value)) / len(_numbers(value))) if _numbers(value) else None),
    }),
)  # fmt: skip


# Simple conditions, that a form shows

NAME = re.compile(r"[^\W\d]\w*")
WORDS = {"file", "note", "formula", "this", "true", "false", "null"}


def reference(prop: str) -> str:
    """How an expression calls a property."""
    head, _dot, tail = prop.partition(".")
    if head in ("file", "note", "formula") and tail:
        return f"{head}.{tail}" if NAME.fullmatch(tail) else f"{head}[{json.dumps(tail, ensure_ascii=False)}]"
    return prop if NAME.fullmatch(prop) and prop not in WORDS else f"note[{json.dumps(prop, ensure_ascii=False)}]"


def condition(prop: str, test: str, value: str) -> str:
    """The expression of a line of the form."""
    text = json.dumps(value.strip(), ensure_ascii=False)
    if test in ("tag", "folder", "link"):
        return f"file.{ {'tag': 'hasTag', 'folder': 'inFolder', 'link': 'hasLink'}[test]}({text})"
    name = reference(prop)
    if test in ("empty", "filled"):
        return f"{'!' if test == 'filled' else ''}{name}.isEmpty()"
    if test in ("has", "lacks"):
        return f"{'!' if test == 'lacks' else ''}{name}.contains({text})"
    plain = value.strip()
    simple = re.fullmatch(r"-?\d+(\.\d+)?|true|false", plain)
    return f"{name} {test} {plain if simple else text}"


def simple(text: str) -> tuple[str, str, str] | None:
    """The property, the test and the value of an expression that `condition` could have written."""
    try:
        tree = read(text)
    except Problem:
        return None
    no = tree[0] == "unary" and tree[1] == "!"
    inside = tree[2] if no else tree
    if inside[0] == "method":
        owner, name, args = inside[1:]
        texts = [item[1] for item in args if item[0] == "value" and isinstance(item[1], str)]
        if owner == ["name", "file"] and not no and len(args) == len(texts) == 1 and name in ("hasTag", "inFolder", "hasLink"):
            return "", {"hasTag": "tag", "inFolder": "folder", "hasLink": "link"}[name], texts[0]
        if (prop := _named(owner)) and name == "isEmpty" and not args:
            return prop, "filled" if no else "empty", ""
        if prop and name == "contains" and len(args) == len(texts) == 1:
            return prop, "lacks" if no else "has", texts[0]
    if tree[0] == "binary" and tree[1] in ("==", "!=", "<", ">", "<=", ">=") and (prop := _named(tree[2])):
        value = tree[3]
        if value[0] == "unary" and value[1] == "-" and value[2][0] == "value" and is_number(value[2][1]):
            return prop, tree[1], "-" + to_text(value[2][1])
        if value[0] == "value" and value[1] is not None:
            return prop, tree[1], to_text(value[1])
    return None


def _named(tree: list) -> str:
    if tree[0] == "name" and tree[1] not in ("file", "note", "formula", "this"):
        return tree[1]
    if tree[0] in ("field", "item") and tree[1][0] == "name" and tree[1][1] in ("file", "note", "formula"):
        tail = tree[2] if tree[0] == "field" else tree[2][1] if tree[2][0] == "value" else None
        if isinstance(tail, str):
            return tail if tree[1][1] == "note" and tail not in WORDS else f"{tree[1][1]}.{tail}"
    return ""
