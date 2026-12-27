"""Text of the sources of a notebook: reading files, cutting them in passages, and what the AI sends back."""

from __future__ import annotations

import re
import zipfile
from contextlib import suppress
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from xml.etree import ElementTree
from xml.parsers import expat

from taskfy.core.errors import ValidationError
from taskfy.core.text import fold
from taskfy.core.vault_text import parse, split_front

PASSAGE = 900
MAX_FILE = 200 * 1024 * 1024
MAX_ANSWER = 200_000
# "P:", "**1. Pergunta:**", "- R:" at the start of a line.
CARD_SIDE = re.compile(r"[^\w\n]{0,20}(?:\d{1,4}[.)]\s{0,5})?(P|R)(?:ergunta|esposta)?\s{0,5}:")
MAX_XML = 50 * 1024 * 1024
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Words that say nothing about the subject of a question.
COMMON = frozenset(
    ["a", "ao", "aos", "as", "ate", "com", "como", "da", "das", "de", "dela", "dele", "do", "dos", "e", "ela", "ele", "eles", "em", "entre", "era", "essa", "esse", "esta", "este", "eu", "foi", "ha", "isso", "isto", "ja", "la", "mais", "mas", "me", "mesmo", "meu", "minha", "muito", "na", "nas", "nem", "no", "nos", "nao", "o", "os", "ou", "para", "pela", "pelo", "por", "porque", "qual", "quais", "quando", "que", "quem", "sao", "se", "sem", "ser", "seu", "sua", "so", "sobre", "tambem", "tem", "um", "uma", "voce", "the", "of", "and", "to", "in", "is", "are", "what", "how", "why", "which", "who", "when", "does", "do", "explique", "explica", "fale", "diga", "defina", "significa", "quer", "dizer"]
)


@dataclass
class Passage:
    text: str
    place: str = ""  # "p. 12" or "parte 3"


def split_note(text: str) -> list[Passage]:
    """The passages of a Markdown note, each with the heading it is under. celular/src/cadernos.js does the same."""
    _front, body = split_front(text)
    headings, lines = parse(body).headings, body.split("\n")
    found = split("\n".join(lines[: headings[0].line if headings else None]))
    for item, following in pairwise([*headings, None]):
        inside = "\n".join(lines[item.line + 1 : following.line if following else None])
        found += split(f"{item.text}\n\n{inside}", item.text) if inside.strip() else []
    return found


def split(text: str, place: str = "") -> list[Passage]:
    """Cut a page or chapter in passages of about PASSAGE characters, at the end of a sentence."""
    text = text.replace("\x00", "").replace("\r\n", "\n")
    text = re.sub(r"(?<=\w)[-\u00ad]\n(?=[a-zà-ÿ])", "", text)  # A word broken at the end of the line.
    paragraphs = (" ".join(part.split()) for part in re.split(r"\n\s*\n", text))
    pieces: list[str] = []
    for paragraph in filter(None, paragraphs):
        for sentence in re.split(r"(?<=[.!?…:;])\s+", paragraph):
            start = 0  # Only the passage is copied: copying what is left each time would take minutes in a long text.
            while len(sentence) - start > PASSAGE:
                cut = sentence.rfind(" ", start + 1, start + PASSAGE)
                cut = cut if cut > 0 else start + PASSAGE
                pieces.append(sentence[start:cut])
                start = cut + (sentence[cut] == " ")
            pieces.append(sentence[start:])
    found, current = [], ""
    for piece in filter(None, pieces):
        if current and len(current) + len(piece) >= PASSAGE:
            found.append(Passage(current, place))
            current = piece
        else:
            current = f"{current} {piece}".strip()
    if current:
        found.append(Passage(current, place))
    return found


def search_terms(question: str) -> str:
    """The question as a search of SQLite. Longer words lose the ending, so plurals and verbs also match."""
    words = dict.fromkeys(re.findall(r"\w+", fold(question).replace("_", " ")))
    useful = [word for word in words if word not in COMMON and (len(word) > 1 or word.isdigit())]
    terms = [f'"{word[: max(4, len(word) - 2)]}"*' if len(word) > 4 else f'"{word}"' for word in useful]
    return " OR ".join(terms[:40])


def read_plain(path: Path) -> str:
    """TXT, Markdown or Word."""
    try:
        if path.stat().st_size > MAX_FILE:
            raise ValidationError("O arquivo passa de 200 MB.")
        if path.suffix.lower() == ".docx":
            return _read_word(path)
        data = path.read_bytes()
    except (OSError, KeyError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise ValidationError(f"Não foi possível ler {path.name}.") from exc
    for encoding in ("utf-16",) if data[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _refuse_doctype(data: bytes) -> None:
    """A document type can make a small file grow without end, and Word never writes one."""

    def found(*_about) -> None:
        raise ValidationError("Este documento do Word não é válido.")

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = found
    with suppress(expat.ExpatError):  # The reading after this says what is wrong.
        parser.Parse(data, True)


def _read_word(path: Path) -> str:
    with zipfile.ZipFile(path) as archive:
        if archive.getinfo("word/document.xml").file_size > MAX_XML:
            raise ValidationError("O documento é grande demais.")
        data = archive.read("word/document.xml")
    _refuse_doctype(data)
    paragraphs = ElementTree.fromstring(data).iter(f"{WORD}p")
    return "\n\n".join("".join(node.text or "" for node in item.iter(f"{WORD}t")) for item in paragraphs)


def cited(answer: str, count: int) -> list[int]:
    """The passages an answer points to, in order. Numbers that were never sent are left out."""
    numbers = [int(n) for group in re.findall(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]", answer) for n in re.findall(r"\d+", group)]
    return [number for number in dict.fromkeys(numbers) if 1 <= number <= count]


def read_generated_cards(answer: str) -> list[tuple[str, str]]:
    """Cards written as 'P: question' and 'R: answer'."""
    clean = re.sub(r"\*\*|__", "", answer[:MAX_ANSWER])
    found, side = [], ""
    for line in clean.splitlines():
        start = CARD_SIDE.match(line)
        if start and start[1].upper() == "P":
            found.append(["", ""])
            side = "P"
        elif start and found and side == "P":
            side = "R"
        elif not start and not side:
            continue
        else:
            start = None
        if found:
            found[-1][side == "R"] += "\n" + (line[start.end() :] if start else line)
    # The numbers of the passages mean nothing outside the notebook.
    tidy = [tuple(" ".join(re.sub(r"\s*\[[\d,;\s]+\]", "", side).split()) for side in pair) for pair in found]
    return [(front, back) for front, back in dict.fromkeys(tidy) if front and back]
