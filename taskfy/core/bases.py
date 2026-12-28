"""Bases: tables of the notes, kept in the `.base` files of Obsidian.

celular/src/bases.js makes the same tables, and a test compares both. What this version does not know in a file stays
in it when the file is saved.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime
from functools import cmp_to_key, lru_cache

import yaml

from taskfy.core.base_language import (
    File,
    Link,
    Problem,
    Scope,
    cached,
    condition,
    is_number,
    order,
    read_date,
    shown,
    simple,
    to_text,
    truthy,
    typed,
)
from taskfy.core.vault import Links, Note
from taskfy.core.vault_text import WIKI, read_properties, split_front

KINDS = {"table": "Tabela", "cards": "Cartões", "list": "Lista"}
FILE_TITLES = {
    "name": "Nome", "basename": "Nome", "path": "Caminho", "folder": "Pasta", "ext": "Tipo", "size": "Tamanho", "ctime": "Criada", "mtime": "Mudada",
    "tags": "Etiquetas", "links": "Links", "backlinks": "Citada em", "embeds": "Anexos", "properties": "Propriedades",
}  # fmt: skip
MOST_ROWS = 1000
DEEPEST = 20
NEW = "Tabela"


# The files


class _Loader(yaml.SafeLoader):
    """YAML with the few kinds that Obsidian writes. A date stays a text, and nothing is repeated by reference."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise yaml.YAMLError("referência")
        return super().compose_node(parent, index)


_Loader.yaml_implicit_resolvers = {}
for _tag, _shape, _first in (
    ("null", r"~|null|Null|NULL|", ["~", "n", "N", ""]),
    ("bool", r"true|True|TRUE|false|False|FALSE", list("tTfF")),
    ("int", r"[-+]?[0-9]+", list("-+0123456789")),
    ("float", r"[-+]?(?:\.[0-9]+|[0-9]+(?:\.[0-9]*)?)(?:[eE][-+]?[0-9]+)?", list("-+0123456789.")),
):
    _Loader.add_implicit_resolver(f"tag:yaml.org,2002:{_tag}", re.compile(rf"^(?:{_shape})$"), _first)
_Loader.add_constructor("tag:yaml.org,2002:int", lambda _loader, node: int(node.value) if len(node.value) < 16 else float(node.value))
_Loader.add_constructor("tag:yaml.org,2002:float", lambda _loader, node: float(node.value))


def read_yaml(text: str) -> object:
    try:
        return yaml.load(text, _Loader)  # noqa: S506 - a safe loader, with less than the usual one.
    except (yaml.YAMLError, ValueError, RecursionError) as exc:
        mark = getattr(exc, "problem_mark", None)
        raise Problem(f"O texto da base tem um erro{f' na linha {mark.line + 1}' if mark else ''}.") from exc


@lru_cache(4000)
def _front(front: str) -> str:
    """As JSON, so that nobody changes what is remembered."""
    try:
        found = read_yaml(front)
        if isinstance(found, dict):
            return json.dumps({to_text(name): value for name, value in found.items()}, default=str)
    except (Problem, TypeError):
        pass
    return json.dumps({name: values if len(values) > 1 else "".join(values) or None for name, values in read_properties(front).items()})


def properties_of(text: str) -> dict[str, object]:
    """The properties of a note, with their kinds."""
    front = split_front(text)[0]
    return typed(json.loads(_front(front))) if front else {}


class Entry(File):
    def __init__(self, note: Note, shelf: Shelf, created: float):
        self.note, self.shelf, self.path, self.created = note, shelf, note.path, created
        self._properties: dict[str, object] | None = None

    def properties(self) -> dict[str, object]:
        if self._properties is None:
            self._properties = properties_of(self.note.text)
        return self._properties

    def has_tag(self, tag: str) -> bool:
        tag = tag.lstrip("#").lower()
        return any(own.lower() == tag or own.lower().startswith(f"{tag}/") for own in self.note.tags)

    def has_link(self, target: str) -> bool:
        target = re.sub(r"^\[\[|\]\]$", "", target.strip()).partition("|")[0].partition("#")[0]
        links = self.shelf.links
        if place := links.resolve(target, self.path):
            return any(links.resolve(item, self.path) == place for item in self.note.parsed.links)
        return any(item.lower() == target.lower() for item in self.note.parsed.links)

    def field(self, name: str) -> object:
        base = self.path.rsplit("/", 1)[-1]
        simple_ones = {"name": base, "basename": base[:-3], "path": self.path, "folder": self.note.folder, "ext": "md", "size": self.note.stamp.size, "file": self}
        if name in simple_ones:
            return simple_ones[name]
        if name == "tags":
            return [f"#{tag}" for tag in self.note.tags]
        if name == "links":
            return [Link(item) for item in self.note.parsed.links]
        if name == "backlinks":
            return [Link(path) for path in self.shelf.citing(self.path)]
        if name == "embeds":
            return [Link(target) for target in dict.fromkeys(found.group(2).strip() for found in WIKI.finditer(self.note.text) if found.group(1)) if target]
        if name == "properties":
            return self.properties()
        if name in ("ctime", "mtime"):
            return _moment(self.created if name == "ctime" else self.note.stamp.changed / 1e9)
        raise Problem(f"“file.{name}” não existe.")


def _moment(seconds: float) -> datetime | None:
    try:
        return datetime.fromtimestamp(int(seconds))
    except (ValueError, OSError, OverflowError):
        return None


class Shelf:
    """Every note, ready for the questions of a base."""

    def __init__(self, notes: Iterable[Note], created: dict[str, float] | None = None):
        notes = list(notes)
        created = created or {}
        self.links = Links([note.path for note in notes])
        self.entries = {note.path: Entry(note, self, created.get(note.path, note.stamp.changed / 1e9)) for note in notes}
        self._citing: dict[str, list[str]] | None = None

    def citing(self, path: str) -> list[str]:
        if self._citing is None:
            self._citing = {}
            for entry in self.entries.values():
                for place in dict.fromkeys(self.links.resolve(item, entry.path) for item in entry.note.parsed.links):
                    if place and place != entry.path:
                        self._citing.setdefault(place, []).append(entry.path)
        return self._citing.get(path, [])

    def find(self, name: str) -> Entry | None:
        return self.entries.get(self.links.resolve(name) or "")

    def names(self) -> list[str]:
        """The properties that the notes have, the most used first."""
        count: dict[str, int] = {}
        for entry in self.entries.values():
            for name in entry.properties():
                count[name] = count.get(name, 0) + 1
        return sorted(count, key=lambda name: (-count[name], name.lower()))


# A base


@dataclass
class Row:
    path: str
    values: list[object]

    @property
    def texts(self) -> list[str]:
        return [shown(value) for value in self.values]


@dataclass
class Table:
    kind: str
    columns: list[tuple[str, str]]  # How the file calls each one, and its title.
    groups: list[tuple[str, list[Row]]] = field(default_factory=list)  # One without a name when there are no groups.
    total: int = 0
    problem: str = ""  # Of a column. The rest of the table is right.

    @property
    def rows(self) -> list[Row]:
        return [row for _name, rows in self.groups for row in rows]


def bare(prop: str) -> str:
    """The same property has the same name with or without `note.`."""
    name = prop.removeprefix("note.")
    return prop if name.startswith(("file.", "formula.")) else name


class Base:
    def __init__(self, text: str):
        data = read_yaml(text) if text.strip() else {}
        if not isinstance(data, dict):
            raise Problem("Isto não é uma base: faltam as partes dela, como views.")
        self.data: dict = data
        views = data.get("views")
        if views is not None and (not isinstance(views, list) or not all(isinstance(view, dict) for view in views)):
            raise Problem("A parte views da base precisa ser uma lista.")
        if not views:
            data["views"] = [{"type": "table", "name": NEW, "order": ["file.name"]}]

    @property
    def views(self) -> list[dict]:
        return self.data["views"]

    def names(self) -> list[str]:
        return [to_text(view.get("name")) or f"Visão {index + 1}" for index, view in enumerate(self.views)]

    def text(self) -> str:
        return yaml.safe_dump(self.data, allow_unicode=True, sort_keys=False, width=10_000)

    @property
    def formulas(self) -> dict[str, str]:
        found = self.data.get("formulas")
        return {str(name): to_text(text) for name, text in found.items()} if isinstance(found, dict) else {}

    def columns(self, index: int) -> list[str]:
        order = self.views[index].get("order")
        return [bare(str(item)) for item in order if isinstance(item, str)] if isinstance(order, list) and order else ["file.name"]

    def title(self, prop: str) -> str:
        known = self.data.get("properties")
        for name in (prop, f"note.{prop}") if isinstance(known, dict) else ():
            if isinstance(known.get(name), dict) and (title := to_text(known[name].get("displayName"))):
                return title
        head, _dot, tail = prop.partition(".")
        return FILE_TITLES.get(tail, tail) if head == "file" and tail else tail if head == "formula" and tail else prop

    def sorting(self, index: int) -> list[tuple[str, str]]:
        found = self.views[index].get("sort")
        return [
            (bare(str(item["property"])), item["direction"])
            for item in (found if isinstance(found, list) else [])
            if isinstance(item, dict) and item.get("property") and item.get("direction") in ("ASC", "DESC")
        ]

    def grouping(self, index: int) -> str:
        found = self.views[index].get("groupBy")
        return bare(to_text(found.get("property") if isinstance(found, dict) else found))

    # Changing

    def sort_by(self, index: int, prop: str) -> None:
        """A click on a title: upwards, downwards, and as it was."""
        now = self.sorting(index)
        way = {"ASC": "DESC", "DESC": ""}.get(now[0][1] if now and now[0][0] == prop else "", "ASC")
        _put(self.views[index], "sort", [{"property": prop, "direction": way}] if way else None)

    def group_by(self, index: int, prop: str) -> None:
        view = self.views[index]
        if prop != self.grouping(index):
            view.pop("groupOrder", None)
            _put(view, "groupBy", {"property": prop, "direction": "ASC"} if prop else None)

    def show(self, index: int, columns: list[str]) -> None:
        self.views[index]["order"] = columns or ["file.name"]

    def add_view(self, name: str, kind: str, like: int | None = None) -> int:
        view = json.loads(json.dumps(self.views[like], default=str)) if like is not None else {"order": ["file.name"]}
        self.views.append({"type": kind, "name": name} | {key: value for key, value in view.items() if key not in ("type", "name")})
        return len(self.views) - 1

    def filter_form(self, index: int) -> tuple[str, list[tuple[str, str, str]]] | None:
        """The filters of a view as a form shows them, or None when they are more than that."""
        found = self.views[index].get("filters")
        if not found:
            return "and", []
        if isinstance(found, str):
            found = {"and": [found]}
        if not isinstance(found, dict) or len(found) != 1:
            return None
        mode, items = next(iter(found.items()))
        if mode not in ("and", "or") or not isinstance(items, list) or not all(isinstance(item, str) for item in items):
            return None
        lines = [simple(item) for item in items]
        return (mode, lines) if all(lines) else None

    def set_filters(self, index: int, mode: str, lines: list[tuple[str, str, str]]) -> None:
        _put(self.views[index], "filters", {mode: [condition(*line) for line in lines]} if lines else None)

    # The table

    def table(self, index: int, shelf: Shelf, now: datetime, here: File | None = None) -> Table:
        """The notes of a view. An error in the filters is raised, because the notes shown would be the wrong ones."""
        view, formulas = self.views[index], self.formulas
        columns, sorting, group = self.columns(index), self.sorting(index), self.grouping(index)
        kind = to_text(view.get("type"))
        table = Table(kind if kind in KINDS else "table", [(prop, self.title(prop)) for prop in columns])
        found = []
        for entry in shelf.entries.values():
            scope = Scope(entry, formulas, now, here, shelf.find)
            if passes(self.data.get("filters"), scope) and passes(view.get("filters"), scope):
                found.append((entry, scope))

        def value(scope: Scope, prop: str) -> object:
            try:
                return value_of(scope, prop)
            except Problem as exc:
                table.problem = table.problem or f"{self.title(prop)}: {exc}"
                return None

        found.sort(key=lambda item: item[0].path.lower())
        for prop, way in reversed(sorting):
            found = _sorted([(value(scope, prop), (entry, scope)) for entry, scope in found], way)
        table.total = len(found)
        limit = view.get("limit")
        found = found[: min(MOST_ROWS, max(0, int(limit)) if is_number(limit) and limit > 0 else MOST_ROWS)]
        rows = [(value(scope, group) if group else None, Row(entry.path, [value(scope, prop) for prop in columns])) for entry, scope in found]
        if not group:
            table.groups = [("", [row for _key, row in rows])]
            return table
        groups: dict[str, tuple[object, list[Row]]] = {}
        for key, row in rows:
            groups.setdefault(shown(key), (key, []))[1].append(row)
        chosen = view.get("groupOrder")
        if isinstance(chosen, list) and chosen:
            names = [name for name in dict.fromkeys(shown(typed(item)) for item in chosen) if name in groups]
        else:
            how = view.get("groupBy")
            way = to_text(how.get("direction")) if isinstance(how, dict) else ""
            names = _sorted([(groups[name][0], name) for name in groups], way)
        table.groups = [(name or "Sem valor", groups[name][1]) for name in names]
        return table


def _put(view: dict, name: str, value: object) -> None:
    if value is None:
        view.pop(name, None)
    else:
        view[name] = value


def _sorted(items: list[tuple[object, object]], way: str) -> list:
    """What has no value goes to the end, whatever the way."""
    full = [item for item in items if item[0] not in (None, "", [])]
    full.sort(key=cmp_to_key(lambda one, other: order(one[0], other[0]) * (-1 if way == "DESC" else 1)))
    return [item for _value, item in full] + [item for value, item in items if value in (None, "", [])]


def value_of(scope: Scope, prop: str) -> object:
    head, _dot, tail = prop.partition(".")
    if head == "file" and tail:
        return scope.file.field("basename" if tail == "name" else tail)
    if head == "formula" and tail:
        return scope.formula(tail)
    return scope.prop(prop)


def passes(filters: object, scope: Scope, depth: int = 0) -> bool:
    if filters is None or filters == "":
        return True
    if isinstance(filters, str):
        return truthy(scope.calculate(cached(filters)))
    if isinstance(filters, bool):
        return filters
    if depth > DEEPEST:
        raise Problem("Os filtros da base têm grupos demais, um dentro do outro.")
    if isinstance(filters, dict) and len(filters) == 1:
        mode, items = next(iter(filters.items()))
        items = items if isinstance(items, list) else [items]
        if mode == "and":
            return all(passes(item, scope, depth + 1) for item in items)
        if mode == "or":
            return not items or any(passes(item, scope, depth + 1) for item in items)
        if mode == "not":
            return not any(passes(item, scope, depth + 1) for item in items if item)
    raise Problem("Cada grupo de filtros precisa ser and, or ou not.")


def as_text(table: Table, most: int) -> str:
    """A small table for the AI, that pays for each word."""
    lines = [" | ".join(title for _prop, title in table.columns)]
    left = most
    for name, rows in table.groups:
        if left <= 0:
            break
        if name:
            lines.append(f"[{name}]")
        lines += [" | ".join(" ".join(text.split())[:120] for text in row.texts) for row in rows[:left]]
        left -= len(rows)
    count = min(most, len(table.rows))
    lines.append(f"({count} de {table.total} notas)" if count < table.total else f"({table.total} nota{'' if table.total == 1 else 's'})")
    return "\n".join([*lines, *([f"Aviso: {table.problem}"] if table.problem else [])])


# Changing a property of a note

_KEY = re.compile(r"^(\"(?:[^\"\\]|\\.)*\"|'[^']*'|[^\s:#\"'-][^:\n]*):(?:\s|$)")
_SAFE = re.compile(r"[^\W\d_][\w ]*(?<! )")
_WORDS = {"true", "false", "null", "yes", "no", "on", "off", "y", "n"}


def _written(value: str) -> str:
    value = " ".join(value.split())
    number = re.fullmatch(r"-?(?:0|[1-9]\d{0,14})(?:\.\d+)?", value)
    day = re.fullmatch(r"\d{4}-\d\d-\d\d(?:T\d\d:\d\d(?::\d\d)?)?", value) and read_date(value)
    if number or day or value in ("true", "false") or (_SAFE.fullmatch(value) and value.lower() not in _WORDS):
        return value
    return json.dumps(value, ensure_ascii=False)


def set_property(text: str, name: str, value: str) -> str:
    """The note with another value in one property. The other lines stay as they are written."""
    text = text.replace("\r\n", "\n")
    front, body = split_front(text)
    if text.startswith("---\n---\n"):
        body = text[8:]
    old = properties_of(text)
    key = next((item for item in old if item.lower() == name.lower()), name)
    if isinstance(old.get(key), dict):
        raise Problem("Esta propriedade tem partes dentro dela. Mude na nota.")
    parts = [part for item in value.split(",") if (part := item.strip())] if isinstance(old.get(key), list) else None
    title = key if _SAFE.fullmatch(key) and key.lower() not in _WORDS else json.dumps(key, ensure_ascii=False)
    fresh = [f"{title}:", *(f"  - {_written(part)}" for part in parts)] if parts is not None else [f"{title}: {_written(value)}" if value.strip() else f"{title}:"]
    lines, result, at, done = front.split("\n") if front else [], [], 0, False
    while at < len(lines):
        found = _KEY.match(lines[at])
        if found and not done and to_text(read_yaml(found.group(1))) == key:
            result += fresh
            done, at = True, at + 1
            while at < len(lines) and (not lines[at].strip() or lines[at][0] in " \t-"):
                at += 1
            continue
        result.append(lines[at])
        at += 1
    changed = "\n".join(["---", *result, *([] if done else fresh), "---", body])
    now = properties_of(changed)
    if {item: value for item, value in now.items() if item != key} != {item: value for item, value in old.items() if item != key} or key not in now:
        raise Problem("Não consegui mudar só esta propriedade. Mude na nota.")
    return changed


def editable(value: object) -> str:
    """A value as `set_property` takes it back."""
    if isinstance(value, list):
        return ", ".join(editable(item) for item in value)
    if isinstance(value, Link):
        return f"[[{value.target}{f'|{value.shown}' if value.shown else ''}]]"
    return to_text(value).replace(" ", "T") if isinstance(value, datetime) else to_text(value)


def starting(name: str, value: str, shelf: Shelf) -> Base:
    """A new base with the notes of a folder or of a tag, and the properties that they use most."""
    base = Base("")
    if name and value.strip():
        base.set_filters(0, "and", [("", name, value.strip().lstrip("#"))])
    paths = {row.path for row in base.table(0, shelf, datetime.now()).rows}
    chosen = Shelf([entry.note for path, entry in shelf.entries.items() if path in paths])
    base.show(0, ["file.name", *[item for item in chosen.names() if item.lower() not in ("tags", "tag", "aliases", "cssclasses")][:4]])
    return base
