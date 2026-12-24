"""One job for the user's own Claude Code, which can only read and edit files of the separate copy."""

from __future__ import annotations

import json
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from taskfy_evolution.runtime import LOW_PRIORITY, NO_WINDOW, kill_tree, user_env

READ = ("Read", "Glob", "Grep")
EDIT = (*READ, "Edit", "Write")
MAX_SECONDS = 40 * 60
VERBS = {"Read": "Lendo", "Edit": "Mudando", "Write": "Escrevendo", "Glob": "Procurando", "Grep": "Procurando"}


@dataclass(frozen=True)
class Spent:
    model: str
    input: int
    output: int
    cached: int
    cost_usd: float


@dataclass(frozen=True)
class Answer:
    text: str
    spent: tuple[Spent, ...]
    error: str = ""
    over: bool = False  # Stopped because the limit of tokens was reached.

    @property
    def tokens(self) -> int:
        return sum(item.input + item.output for item in self.spent)


def ask(
    program: str,
    folder: Path,
    rules: str,
    prompt: str,
    *,
    edit: bool,
    limit: int,
    stop: threading.Event,
    progress: Callable[[str], None],
) -> Answer:
    """Run Claude Code to the end of one job. It has no commands, no internet, no plugins and no other folder."""
    with tempfile.TemporaryDirectory(prefix="taskfy-evolucao-", ignore_cleanup_errors=True) as temp:
        system, task = Path(temp) / "regras.md", Path(temp) / "pedido.md"
        system.write_text(rules, encoding="utf-8")
        task.write_text(prompt, encoding="utf-8")
        command = [program, "-p", "--output-format", "stream-json", "--verbose"]
        command += ["--restricted", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"]
        command += ["--tools", ",".join(EDIT if edit else READ)]
        command += ["--permission-mode", "acceptEdits" if edit else "dontAsk"]
        command += ["--append-system-prompt-file", str(system)]
        with task.open("rb") as entry:
            process = subprocess.Popen(
                command,
                cwd=folder,
                env=user_env(),
                stdin=entry,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=NO_WINDOW | LOW_PRIORITY,
            )
        reader = _Reader(process, limit, progress)
        thread = threading.Thread(target=reader.read, daemon=True)
        errors: list[bytes] = []
        complaints = threading.Thread(target=lambda: errors.append(process.stderr.read()), daemon=True)
        thread.start()
        complaints.start()
        end = time.monotonic() + MAX_SECONDS
        try:
            while thread.is_alive():
                thread.join(0.2)
                if stop.is_set() or reader.over or time.monotonic() > end:
                    break
        finally:
            kill_tree(process)
            thread.join(5)
        complaints.join(2)
        return reader.answer(b"".join(errors).decode("utf-8", "replace"), time.monotonic() > end)


class _Reader:
    def __init__(self, process: subprocess.Popen, limit: int, progress: Callable[[str], None]):
        self._process = process
        self._limit = limit
        self._progress = progress
        self._live: dict[str, tuple[str, int, int, int]] = {}  # Tokens of each message until the final count.
        self._result: dict | None = None
        self.over = False

    def read(self) -> None:
        for line in self._process.stdout:
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("type") == "result":
                self._result = message
            elif message.get("type") == "assistant":
                self._said(message.get("message") or {})

    def _said(self, message: dict) -> None:
        usage = message.get("usage") or {}
        self._live[str(message.get("id"))] = (
            str(message.get("model") or "claude"),
            int(usage.get("input_tokens") or 0) + int(usage.get("cache_creation_input_tokens") or 0),
            int(usage.get("output_tokens") or 0),
            int(usage.get("cache_read_input_tokens") or 0),
        )
        if sum(read + written for _model, read, written, _cached in self._live.values()) > self._limit:
            self.over = True
            return
        for block in message.get("content") or []:
            if block.get("type") == "tool_use" and (verb := VERBS.get(block.get("name"))):
                path = str((block.get("input") or {}).get("file_path") or "")
                self._progress(f"{verb} {Path(path).name}" if path else f"{verb} no código")

    def answer(self, errors: str, late: bool) -> Answer:
        if not self._result:
            spent = tuple(Spent(*item, 0.0) for item in self._live.values())
            if self.over:
                return Answer("", spent, "O teto de uso foi atingido.", True)
            if late:
                return Answer("", spent, "O Claude Code passou do tempo máximo.")
            reason = errors.strip().splitlines() or ["sem detalhes"]
            return Answer("", spent, f"O Claude Code não respondeu: {reason[-1][:300]}")
        spent = tuple(
            Spent(
                model,
                int(item.get("inputTokens") or 0) + int(item.get("cacheCreationInputTokens") or 0),
                int(item.get("outputTokens") or 0),
                int(item.get("cacheReadInputTokens") or 0),
                float(item.get("costUSD") or 0),
            )
            for model, item in (self._result.get("modelUsage") or {}).items()
        )
        text = str(self._result.get("result") or "").strip()
        failed = self._result.get("is_error") or not text
        return Answer(text, spent, (text or "O Claude Code não concluiu.") if failed else "")
