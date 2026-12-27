"""MCP servers of Claude Code, managed through the program's own commands.

Sign-ins are done by Claude Code in the browser, and Taskfy never sees them.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.integrations.agents.process import NO_WINDOW, clean_env

NAME = re.compile(r"[A-Za-z0-9][\w-]{0,63}")
_VARIABLE = re.compile(r"[A-Za-z_]\w*=.*")
_LINE = re.compile(r"(?P<name>[^:]+(?::[^:\s]+)*): (?P<target>.*) - \S+ (?P<state>[^-]+)")
_ACCOUNT, _PLUGIN = "claude.ai ", "plugin:"
# A launcher of Windows (.cmd) gives these another meaning.
_UNSAFE = re.compile(r"[\"&|<>^%\r\n]")


@dataclass(frozen=True)
class Server:
    name: str
    target: str  # Address or command.
    state: str  # ready, sign_in or failed
    origin: str = "user"  # user, account or plugin. Only the ones of the user are removed here.

    @property
    def title(self) -> str:
        return self.name.removeprefix(_ACCOUNT)


class ClaudeServers:
    def __init__(self, program: Callable[[], str], folder: Path):
        self._program = program
        self._folder = folder

    def _run(self, *arguments: str, timeout: int = 90) -> str:
        program = self._program()
        if not program:
            raise IntegrationUnavailableError("O Claude Code ainda não está instalado. Veja em Conexões.")
        if program.lower().endswith((".cmd", ".bat")) and any(_UNSAFE.search(item) for item in arguments):
            raise ValidationError("Não use aspas nem os sinais & | < > ^ % aqui.")
        self._folder.mkdir(parents=True, exist_ok=True)
        try:
            result = subprocess.run(
                [program, "mcp", *arguments],
                cwd=self._folder,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                env=clean_env(),
                creationflags=NO_WINDOW,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TaskfyError("O Claude Code demorou demais para responder.") from exc
        except OSError as exc:
            raise IntegrationUnavailableError(f"Não foi possível abrir o Claude Code: {exc}") from exc
        if result.returncode:
            # The whole answer could repeat a key that was typed.
            known = "already exists" in result.stdout + result.stderr
            raise ValidationError("Já existe um servidor com este nome.") if known else TaskfyError(
                "O Claude Code recusou este servidor. Confira o nome e o endereço."
            )
        return result.stdout

    def list(self) -> list[Server]:
        """Slow: Claude Code tries to reach each one."""
        return read_list(self._run("list"))

    def add_address(self, name: str, address: str, header: str = "") -> None:
        address, header = address.strip(), header.strip()
        try:
            parts = urlsplit(address)
            local = parts.scheme == "http" and parts.hostname in {"localhost", "127.0.0.1"}
            valid = (local or (parts.scheme == "https" and parts.hostname)) and not parts.username
        except ValueError:
            valid = False
        if not valid or re.search(r"\s", address):
            raise ValidationError("Use um endereço https, ou http://localhost para um servidor deste computador.")
        if header and (not re.match(r"[\w-]+: ?\S", header) or "\n" in header):
            raise ValidationError("Escreva o cabeçalho assim: Authorization: Bearer sua-chave")
        kind = "sse" if parts.path.rstrip("/").endswith("/sse") else "http"
        extra = ("--header", header) if header else ()
        self._run("add", "--scope", "user", "--transport", kind, _named(name), address, *extra)

    def add_command(self, name: str, command: str, variables: str = "") -> None:
        """A program of this computer. It runs with everything the user can do."""
        try:
            words = [word.strip("\"'") for word in shlex.split(command, posix=False)]
        except ValueError:
            raise ValidationError("Faltou fechar as aspas do comando.") from None
        if not words:
            raise ValidationError("Escreva o comando que abre o servidor.")
        lines = [line.strip() for line in variables.splitlines() if line.strip()]
        if not all(_VARIABLE.fullmatch(line) for line in lines):
            raise ValidationError("Escreva uma variável por linha, assim: NOME=valor")
        extra = [part for line in lines for part in ("--env", line)]
        self._run("add", "--scope", "user", _named(name), *extra, "--", *words)

    def remove(self, name: str) -> None:
        self._run("remove", "--scope", "user", _named(name))


def _named(name: str) -> str:
    name = name.strip()
    if not NAME.fullmatch(name) or name.lower() == "taskfy":
        raise ValidationError("Use um nome curto, só com letras, números e hífen.")
    return name


def read_list(output: str) -> list[Server]:
    found = []
    for line in output.splitlines():
        if not (match := _LINE.fullmatch(line.strip())):
            continue
        name, state = match["name"], match["state"].lower()
        origin = "account" if name.startswith(_ACCOUNT) else "plugin" if name.startswith(_PLUGIN) else "user"
        shown = "ready" if state.startswith("connected") else "sign_in" if "authentication" in state else "failed"
        found.append(Server(name, match["target"], shown, origin))
    return sorted(found, key=lambda item: (item.origin != "user", item.title.lower()))
