"""The agents the user creates, kept where Claude Code itself reads them.

Each one is a file in `~/.claude/agents`, in the format Claude Code documents, so an agent made here also works in
its terminal and in the Claude app on this computer, and the other way around.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.file_validation import clean_limited_text
from taskfy.core.text import fold
from taskfy.core.time_utils import local_now

PROFILE_ID = re.compile(r"[A-Za-z0-9][\w.-]{0,79}")
READING = "Read, Glob, Grep, WebSearch, WebFetch"
MODELS = {"": "O da conversa", "opus": "Opus", "sonnet": "Sonnet", "haiku": "Haiku"}
OURS = ("name", "title", "description", "model", "tools")
_HEADER = re.compile(r"---\n(.*?)\n---[ \t]*(?:\n|$)(.*)", re.DOTALL)


@dataclass(frozen=True)
class AgentProfile:
    id: str  # The name Claude Code knows it by.
    title: str
    description: str = ""
    instructions: str = ""
    model: str = ""
    tools: str = ""  # Empty for all of them.


class ClaudeProfiles:
    def __init__(self, folder: Path, removed: Path):
        self.folder = folder
        self._removed = removed

    def _files(self) -> dict[str, Path]:
        found = {}
        for path in sorted(self.folder.glob("*.md")) if self.folder.is_dir() else []:
            header, _body = _split(path)
            name = _value(header.get("name", ""))
            if PROFILE_ID.fullmatch(name):
                found.setdefault(name, path)
        return found

    def list(self) -> list[AgentProfile]:
        return sorted((_profile(name, path) for name, path in self._files().items()), key=lambda item: fold(item.title))

    def get(self, profile_id: str) -> AgentProfile:
        path = self._files().get(profile_id)
        if not path:
            raise NotFoundError("Este agente não existe mais.")
        return _profile(profile_id, path)

    def save(self, profile_id: str, title: str, description: str, instructions: str, model: str, tools: str) -> AgentProfile:
        """Create an agent, or change the one with this id. What Taskfy does not know in the file stays there."""
        title = " ".join(clean_limited_text(title, 80, "um nome para o agente", required=True).split())
        instructions = clean_limited_text(instructions, 20_000, "o que o agente deve saber e fazer", required=True)
        description = " ".join(clean_limited_text(description, 400, "quando usar o agente").split())
        if not re.fullmatch(r"[\w.\[\]-]{0,80}", model):
            raise ValidationError("Escolha um modelo da lista.")
        files = self._files()
        if profile_id:
            if profile_id not in files:
                raise NotFoundError("Este agente não existe mais.")
            path = files[profile_id]
            others = {key: text for key, text in _split(path)[0].items() if key not in OURS}
        else:
            profile_id = re.sub(r"[^a-z0-9]+", "-", fold(title)).strip("-")[:60] or "agente"
            path = self.folder / f"{profile_id}.md"
            if profile_id in files or path.exists():
                raise ValidationError("Já existe um agente com este nome.")
            others = {}
        header = {"name": profile_id, "title": title, "description": description or title, "model": model, "tools": tools}
        lines = [f"{key}: {json.dumps(' '.join(value.split()), ensure_ascii=False)}" for key, value in header.items() if value]
        text = "\n".join(["---", *lines, *(f"{key}:{rest}" for key, rest in others.items()), "---", "", instructions, ""])
        self.folder.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")
        return _profile(profile_id, path)

    def remove(self, profile_id: str) -> Path:
        """Take an agent out of use. The file is kept and its new place is returned."""
        path = self._files().get(profile_id)
        if not path:
            raise NotFoundError("Este agente não existe mais.")
        self._removed.mkdir(parents=True, exist_ok=True)
        target = self._removed / f"{path.stem}-{local_now():%Y%m%d-%H%M%S}.md"
        shutil.move(path, target)
        return target


def _split(path: Path) -> tuple[dict[str, str], str]:
    """The header as written, each field with its following lines, and the instructions."""
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
    except OSError:
        return {}, ""
    match = _HEADER.match(text)
    if not match:
        return {}, text
    header: dict[str, str] = {}
    key = ""
    for line in match[1].split("\n"):
        if field := re.match(r"([A-Za-z][\w-]*):(.*)", line):
            key = field[1]
            header[key] = field[2]
        elif key:
            header[key] += f"\n{line}"
    return header, match[2].strip()


def _value(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith('"'):
        try:
            return str(json.loads(raw))
        except ValueError:
            pass
    if items := re.findall(r"^\s*-\s+(.+)$", raw, re.MULTILINE):
        return ", ".join(item.strip("\"' ") for item in items)
    return " ".join(re.sub(r"^[>|][+-]?\s", "", raw).split()).strip("\"'")


def _profile(name: str, path: Path) -> AgentProfile:
    header, body = _split(path)
    found = {key: _value(header.get(key, "")) for key in OURS}
    title = found["title"] or name.replace("-", " ").capitalize()
    model = "" if found["model"] == "inherit" else found["model"]
    return AgentProfile(name, title, found["description"], body, model, found["tools"])
