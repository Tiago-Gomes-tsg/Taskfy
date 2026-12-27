"""What is inside a note: properties, headings, links and tags, in the Markdown that Obsidian writes."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from urllib.parse import quote, unquote

from taskfy.core.text import fold

FENCE = re.compile(r"^\s{0,3}(?:>\s?)*(`{3,}|~{3,})")
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
WIKI = re.compile(r"(!?)\[\[([^\[\]|#\n]*)(#[^\[\]|\n]*)?(?:\|([^\[\]\n]*))?\]\]")
LINK = re.compile(r"(!?)\[([^\[\]\n]*)\]\((?:<([^<>\n]+)>|([^()\s]+(?:\([^()\s]*\)[^()\s]*)*))(?:\s+\"[^\"\n]*\")?\)")
TAG = re.compile(r"(?<![\w/#&])#([\w/-]*[^\W\d][\w/-]*)")
CODE = re.compile(r"(`+)(?!`).+?(?<!`)\1(?!`)")
TASK = re.compile(r"^(\s*(?:>\s?)*(?:[-*+]|\d+[.)])\s+\[)(.)(\]\s)")
_FRONT = re.compile(r"\A---[ \t]*\n(.*?)(?:^|\n)(?:---|\.\.\.)[ \t]*(?:\n|\Z)", re.DOTALL)
_PROPERTY = re.compile(r"^([^\s:#-][^:\n]*):(?:\s+(.*)|\s*)$")


@dataclass(frozen=True)
class Heading:
    level: int
    text: str
    line: int


@dataclass(frozen=True)
class Parsed:
    properties: dict[str, list[str]]
    headings: tuple[Heading, ...]
    links: tuple[str, ...]  # Where each one goes, as written, without the heading.
    tags: tuple[str, ...]


def split_front(text: str) -> tuple[str, str]:
    """The properties at the top, as they are written, and the note."""
    found = _FRONT.match(text)
    return (found.group(1), text[found.end() :]) if found else ("", text)


def _plain(value: str) -> str:
    value = value.strip()
    if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
        value = value[1:-1]
        value = value.replace('\\"', '"').replace("\\\\", "\\")
    return value


def read_properties(front: str) -> dict[str, list[str]]:
    """Names and values of the simple YAML that Obsidian writes. Anything deeper is left out."""
    found: dict[str, list[str]] = {}
    name = ""
    for line in front.splitlines():
        if match := _PROPERTY.match(line):
            name, value = match.group(1).strip(), (match.group(2) or "").strip()
            if value.startswith("[") and value.endswith("]") and not value.startswith("[["):
                found[name] = [item for part in value[1:-1].split(",") if (item := _plain(part))]
            else:
                found[name] = [_plain(value)] if value else []
        elif name and (item := line.strip()).startswith("- "):
            found[name].append(_plain(item[2:]))
    return found


def outside_code(text: str) -> Iterator[tuple[int, str, bool]]:
    """Each line with its number, and whether it is text. The lines of a block of code are not."""
    fence = ""
    for number, line in enumerate(text.split("\n")):
        mark = FENCE.match(line)
        if fence:
            yield number, line, False
            if mark and mark.group(1).startswith(fence) and not line.strip(" >`~"):
                fence = ""
        elif mark:
            fence = mark.group(1)
            yield number, line, False
        else:
            yield number, line, True


def change_text(line: str, change: Callable[[str], str]) -> str:
    """The line with `change` applied to what is not `code`."""
    parts, last = [], 0
    for code in CODE.finditer(line):
        parts += [change(line[last : code.start()]), code.group()]
        last = code.end()
    return "".join([*parts, change(line[last:])])


def _is_address(target: str) -> bool:
    return bool(re.match(r"[A-Za-z][\w+.-]*:", target)) or target.startswith(("//", "#"))


def parse(text: str) -> Parsed:
    front, _body = split_front(text)
    properties = read_properties(front)
    skip = front.count("\n") + 2 if front or text.startswith("---\n---") else 0
    headings, links, tags = [], [], []
    for name in ("tags", "tag"):
        tags += [part.lstrip("#") for value in properties.get(name, []) for part in re.split(r"[,\s]+", value) if part.strip("#")]
    for value in (item for values in properties.values() for item in values):
        links += [match.group(2).strip() for match in WIKI.finditer(value) if match.group(2).strip()]

    def look(piece: str) -> str:
        links.extend(match.group(2).strip() for match in WIKI.finditer(piece) if match.group(2).strip())
        rest = WIKI.sub(" ", piece)
        for match in LINK.finditer(rest):
            target = match.group(3) or match.group(4)
            if not _is_address(target) and (path := unquote(target).partition("#")[0]):
                links.append(path)
        tags.extend(match.group(1).strip("/") for match in TAG.finditer(LINK.sub(" ", rest)))
        return piece

    for number, line, is_text in outside_code(text):
        if number < skip or not is_text:
            continue
        if match := HEADING.match(line):
            headings.append(Heading(len(match.group(1)), match.group(2), number))
        change_text(line, look)
    seen = {fold(tag): tag for tag in reversed(tags) if tag}
    return Parsed(properties, tuple(headings), tuple(dict.fromkeys(links)), tuple(sorted(seen.values(), key=fold)))


def section(text: str, name: str) -> str | None:
    """The part of a note under a heading, with the smaller headings inside it. None when there is no such heading."""
    wanted = fold(name.strip().lstrip("#").strip())
    headings = parse(text).headings
    chosen = next((item for item in headings if fold(item.text) == wanted), None)
    chosen = chosen or next((item for item in headings if wanted and wanted in fold(item.text)), None)
    if not chosen:
        return None
    end = next((item.line for item in headings if item.line > chosen.line and item.level <= chosen.level), None)
    return "\n".join(text.split("\n")[chosen.line : end]).strip()


def outline(text: str) -> str:
    return "\n".join(f"{'  ' * (item.level - 1)}- {item.text}" for item in parse(text).headings)


def relink(text: str, source: str, new_source: str, target_of: Callable[[str], str | None], wiki_name: Callable[[str], str], moved: dict[str, str]) -> str:
    """The text with its links to the notes of `moved` (old path to new path) going to the new places.

    `target_of` tells the note a link goes to today. A note that changes folder also needs its own relative links redone.
    """

    def change(piece: str) -> str:
        def wiki(match: re.Match) -> str:
            old = target_of(match.group(2).strip()) if match.group(2).strip() else None
            if old not in moved:
                return match.group()
            shown = f"|{match.group(4)}" if match.group(4) is not None else ""
            return f"{match.group(1)}[[{wiki_name(moved[old])}{match.group(3) or ''}{shown}]]"

        def common(match: re.Match) -> str:
            written = match.group(3) or match.group(4)
            if _is_address(written):
                return match.group()
            path, mark, heading = unquote(written).partition("#")
            old = target_of(path) if path else None
            if old is None or (old not in moved and source == new_source):
                return match.group()
            place = posixpath.relpath(moved.get(old, old), posixpath.dirname(new_source) or ".")
            return f"{match.group(1)}[{match.group(2)}]({quote(place + mark + heading, safe='/#')})"

        return LINK.sub(common, WIKI.sub(wiki, piece))

    lines = [change_text(line, change) if is_text else line for _number, line, is_text in outside_code(text)]
    return "\n".join(lines)


CALLOUT = re.compile(r"^(\s*(?:>\s?)+)\[!([\w-]+)\][+-]?\s*(.*)$")
CALLOUTS = {
    "note": "Nota", "info": "Informação", "tip": "Dica", "warning": "Atenção", "danger": "Perigo", "example": "Exemplo",
    "question": "Pergunta", "quote": "Citação", "todo": "A fazer", "success": "Certo", "failure": "Falhou", "bug": "Erro",
    "abstract": "Resumo", "important": "Importante",
}  # fmt: skip
NOTE, TAGGED, PICTURE = "nota:", "etiqueta:", "imagem:"


def to_markdown(text: str, picture: Callable[[str, int], int | None]) -> str:
    """The note in common Markdown, with what only Obsidian has written as links that begin with NOTE and TAGGED.

    `picture` receives what an image shows and its width, and answers its number, or None when it is not to be shown.
    """
    body = split_front(text.replace("\0", ""))[1]
    kept: list[str] = []

    def keep(piece: str) -> str:
        kept.append(piece)
        return f"\0{len(kept) - 1}\0"

    def link(shown: str, address: str) -> str:
        shown = re.sub(r"([\[\]\\])", r"\\\1", shown) or "link"
        return keep(f"[{shown}]({address})")

    def image(target: str, about: str) -> str:
        width = int(about) if about.isdigit() and len(about) < 5 else 0
        number = picture(target, width)
        name = posixpath.basename(target) or "imagem"
        return keep(f"![imagem]({PICTURE}{number})") if number is not None else keep(f"[imagem: {name}]".replace("[", "\\[").replace("]", "\\]"))

    def wiki(match: re.Match) -> str:
        target, heading, shown = match.group(2).strip(), match.group(3) or "", match.group(4)
        if match.group(1) and re.search(r"\.(png|jpe?g|gif|webp|bmp|svg)$", target, re.IGNORECASE):
            return image(target, shown or "")
        name = shown or (target + heading.replace("#", " > ") if target else heading.lstrip("#"))
        return link(name, NOTE + quote(target + heading, safe=""))

    def common(match: re.Match) -> str:
        written = match.group(3) or match.group(4)
        if match.group(1):
            return image(unquote(written), match.group(2).rpartition("|")[2])
        if _is_address(written) and not written.startswith("#"):
            return keep(match.group())
        return link(match.group(2), NOTE + quote(unquote(written), safe=""))

    def tag(match: re.Match) -> str:
        return link(match.group(), TAGGED + quote(match.group(1), safe=""))

    def change(piece: str) -> str:
        piece = re.sub(r"%%.*?%%", "", piece)
        piece = LINK.sub(common, WIKI.sub(wiki, piece))
        piece = re.sub(r"(?<!\w)https?://[^\s<>\0]+", lambda match: keep(match.group()), piece)
        return re.sub(r"==(?=\S)(.+?)(?<=\S)==", r"**\1**", TAG.sub(tag, piece))

    lines = []
    for _number, line, is_text in outside_code(body):
        if is_text:
            if match := CALLOUT.match(line):
                title = match.group(3) or CALLOUTS.get(match.group(2).lower(), match.group(2).capitalize())
                line = f"{match.group(1)}**{title}**"
            line = change_text(re.sub(r"\s\^[\w-]+$", "", line), change)
            if line.strip() and not line.lstrip(" >").startswith(("|", "#")):
                line = line.rstrip() + "  "  # Obsidian keeps the end of each line.
        lines.append(line)
    # A link may hold another piece that was kept, such as a tag in its text.
    found = "\n".join(lines)
    while "\0" in found:
        found = re.sub(r"\0(\d+)\0", lambda match: kept[int(match.group(1))], found)
    return found


def toggle_task(text: str, index: int) -> str:
    """Mark or clear the task at this position, counted from zero."""
    count, lines = -1, []
    skip = len(split_front(text)[0].split("\n")) + 1 if split_front(text)[0] else 0
    for number, line, is_text in outside_code(text):
        if is_text and number >= skip and TASK.match(line):
            count += 1
            if count == index:
                line = TASK.sub(lambda m: f"{m.group(1)}{'x' if m.group(2) == ' ' else ' '}{m.group(3)}", line)
        lines.append(line)
    return "\n".join(lines)
