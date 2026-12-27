"""Conversations the user had with Claude Code outside Taskfy, on this computer.

Only the texts are read, to show them. Going on with one is done by Claude Code itself, from a copy of the
conversation, so the original stays as it was. Claude Code says that the format of these files may change: a line
that is not understood is left out, and the conversation still continues with all that Claude Code knows.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from collections.abc import Callable, Iterator
from contextlib import suppress
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

LISTED = 500
HEAD_LINES = 400
SESSION_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}")
# What programs add around what the person wrote.
_ADDED = re.compile(r"<(system-reminder|command-message|local-command-\w+)\b[^>]*>.*?</\1>", re.DOTALL)
# In the threads of a claude.ai project, what the person wrote comes inside a message of the program.
_PROJECT = re.compile(r"\s*<(?:wake|relay|coordinator-relay|project_claude_message)\b")
_PERSON = re.compile(
    r"<(cited|message)\b(?=[^>]*\b(?:author=\"user\"|from=\"human\"))[^>]*>(.*?)</\1>", re.DOTALL
)
_NOTE = re.compile(r"<note>(.*?)</note>", re.DOTALL)
_TOLD = re.compile(r"\[ferramenta (\w+:[0-9a-f]{12})\]")
NEWS = (
    "Aviso do Taskfy, que não foi escrito pela pessoa: ele foi atualizado, e as ferramentas abaixo mudaram depois que esta "
    "conversa as carregou. Use os campos daqui, mesmo que a definição que você tem não os mostre."
)
_COMMAND = re.compile(r"<command-name>(.*?)</command-name>", re.DOTALL)


@dataclass(frozen=True)
class Session:
    id: str
    title: str
    folder: str
    updated_at: str


class ClaudeSessions:
    def __init__(self, folder: Path):
        self.folder = folder

    def list(self, known: set[str] = frozenset()) -> list[Session]:
        """The latest ones, except those in `known`, which Taskfy already has."""
        dated = []
        for path in self.folder.glob("*/*.jsonl"):
            try:
                if SESSION_ID.fullmatch(path.stem) and path.stem not in known:
                    dated.append((path.stat().st_mtime, path))
            except OSError:
                continue
        found = []
        for moment, path in sorted(dated, key=lambda item: item[0], reverse=True):
            if session := _about(path, moment):
                found.append(session)
                if len(found) == LISTED:
                    break
        return found

    def get(self, session_id: str) -> Session | None:
        path = self._path(session_id)
        return _about(path, path.stat().st_mtime) if path else None

    def dates(self, session_ids: set[str]) -> dict[str, str]:
        """When each of these conversations was last used, without reading them."""
        found = {}
        for path in self.folder.glob("*/*.jsonl") if session_ids else ():
            if path.stem in session_ids:
                with suppress(OSError):
                    found[path.stem] = _when(path.stat().st_mtime)
        return found

    def messages(self, session_id: str, tool_title: Callable[[str, dict], str]) -> list[tuple[str, str]]:
        """Role and text of each message, oldest first."""
        path = self._path(session_id)
        found: list[tuple[str, str]] = []
        for item in _lines(path) if path else ():
            if item.get("type") == "user":
                if text := _written(item):
                    found.append(("user", text))
                continue
            content = (item.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if not isinstance(block, dict):
                    continue
                given = block.get("input")
                if isinstance(given, dict) and str(block.get("name")).endswith("__post_message") and given.get("text"):
                    found.append(("agent", str(given["text"]).strip()))  # How it answers in a project.
                elif block.get("type") == "text" and str(block.get("text") or "").strip():
                    found.append(("agent", str(block["text"]).strip()))
                elif block.get("type") == "tool_use":
                    found.append(("tool", tool_title(str(block.get("name") or ""), block.get("input") or {})))
        return found

    def spent(self, session_id: str) -> dict[str, dict]:
        """Tokens by model until now. Claude Code goes on counting from there in a copy."""
        path, found = self._path(session_id), {}
        with suppress(OSError):
            for line in path.open(encoding="utf-8", errors="replace") if path else ():
                if '"type":"cost-state"' in line:
                    with suppress(ValueError):
                        found = json.loads(line).get("modelUsage") or found
        return found if isinstance(found, dict) else {}

    def news(self, session_id: str, tools: list[dict]) -> str:
        """What to tell a conversation about tools that changed after it loaded them. Empty when there is nothing new.

        Claude Code keeps the first definition it loaded and goes on sending that one, even after an update of Taskfy.
        Each change is told once: the mark left in the conversation says so.
        """
        path = self._path(session_id)
        loaded: dict[str, tuple] = {}
        told = set()
        with suppress(OSError):
            for line in path.open(encoding="utf-8", errors="replace") if path else ():
                told.update(_TOLD.findall(line))
                if '"deferred_tools_record"' not in line:
                    continue
                with suppress(ValueError, AttributeError, TypeError, KeyError):
                    for item in json.loads(line)["attachment"]["entries"]:
                        loaded[item["name"]] = (item.get("description"), item.get("input_schema"))
        changed = []
        for tool in tools:
            now = (tool["description"], tool["inputSchema"])
            before = loaded.get(f"mcp__taskfy__{tool['name']}", now)
            text = json.dumps(now, ensure_ascii=False, separators=(",", ":"))
            mark = f"{tool['name']}:{hashlib.sha256(text.encode()).hexdigest()[:12]}"
            if before != now and mark not in told:
                changed.append(f"[ferramenta {mark}] {now[0]} Campos: {json.dumps(now[1], ensure_ascii=False, separators=(',', ':'))}")
        return "\n".join([NEWS, *changed]) if changed else ""

    def _path(self, session_id: str) -> Path | None:
        if not SESSION_ID.fullmatch(session_id):
            return None
        return next(iter(self.folder.glob(f"*/{session_id}.jsonl")), None)


def _lines(path: Path, limit: int = 0) -> Iterator[dict]:
    """What the person and Claude said, without the steps of subagents."""
    try:
        with path.open(encoding="utf-8", errors="replace") as file:
            for number, line in enumerate(file):
                if limit and number >= limit:
                    return
                # Most lines are records of the program, and some are very long.
                if '"type":"user"' not in line and '"type":"assistant"' not in line:
                    continue
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if isinstance(item, dict) and item.get("type") in {"user", "assistant"} and not item.get("isSidechain"):
                    yield item
    except OSError:
        return


def _written(item: dict) -> str:
    if item.get("isCompactSummary"):
        return ""
    content = (item.get("message") or {}).get("content")
    if isinstance(content, list):
        content = "\n".join(
            str(block.get("text") or "") for block in content if isinstance(block, dict) and block.get("type") == "text"
        )
    text = str(content or "")
    if _PROJECT.match(text):
        return "\n\n".join(html.unescape(found[1]).strip() for found in _PERSON.findall(text))
    if item.get("isMeta"):
        return ""
    if command := _COMMAND.search(text):
        return command[1].strip()
    text = _ADDED.sub("", text).strip()
    return "" if text.startswith("<") else text


def _note(item: dict) -> str:
    """What the coordinator of a project asked, for a thread that the person did not write in."""
    content = (item.get("message") or {}).get("content")
    found = _NOTE.search(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False))
    return html.unescape(found[1].replace("\\n", " ")).strip() if found else ""


def _about(path: Path, moment: float) -> Session | None:
    title = folder = note = ""
    for item in _lines(path, HEAD_LINES):
        if str(item.get("entrypoint") or "").startswith("sdk"):
            return None  # Started by a program, as Taskfy does.
        folder = folder or str(item.get("cwd") or "")
        if item["type"] == "user" and (text := _written(item)):
            title = " ".join(text.split())[:120]
            break
        if item["type"] == "user" and not note:
            note = " ".join(_note(item).split())[:120]
    title = title or note
    if not title:
        return None
    return Session(path.stem, title, folder, _when(moment))


def _when(moment: float) -> str:
    return datetime.fromtimestamp(moment, UTC).isoformat(timespec="seconds")
