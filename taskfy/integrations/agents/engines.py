"""The agents Taskfy knows how to run, and how to find, install and sign in to each one."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from taskfy.app.config import project_root
from taskfy.integrations.agents.process import NO_WINDOW, clean_env

HERMES_VERSION = "0.19.0"
OPENROUTER = "https://openrouter.ai/api/v1"
KEEP_FOUND_SECONDS = 2
_found: dict[str, tuple[float, str]] = {}  # When each program was looked for, and where it was.


@dataclass(frozen=True)
class Engine:
    key: str
    name: str
    account: str  # who is charged, in one line
    programs: tuple[str, ...]
    arguments: tuple[str, ...] = ()
    login: tuple[str, ...] = ()  # program and arguments that sign in
    install: str = ""  # command for a terminal


ENGINES = {
    "claude": Engine(
        "claude",
        "Claude Code",
        "Usa a sua assinatura Claude, dentro dos limites do plano.",
        ("claude",),
        login=("claude", "auth", "login"),
        install="winget install Anthropic.ClaudeCode",
    ),
    "hermes": Engine(
        "hermes",
        "Hermes",
        "Usa créditos do OpenRouter, pagos por uso, ou um modelo que roda no seu PC, de graça.",
        ("hermes-acp",),
    ),
    "codex": Engine(
        "codex",
        "Codex (GPT)",
        "Usa a sua assinatura do ChatGPT, dentro dos limites do plano.",
        ("codex-acp",),
        login=("codex", "login"),
        install="npm install -g @openai/codex @agentclientprotocol/codex-acp",
    ),
    "grok": Engine(
        "grok",
        "Grok",
        "Usa a sua assinatura do Grok, dentro dos limites do plano.",
        ("grok",),
        arguments=("agent", "stdio"),
        login=("grok", "login"),
        install="irm https://x.ai/cli/unified/install.ps1 | iex",
    ),
    "gemini": Engine("gemini", "Gemini", "Usa a opção gratuita do Google, com uma chave sua. O Google pode ler e usar o que é enviado.", ()),
    "local": Engine("local", "Modelo do PC", "Roda nos seus computadores, de graça e sem internet. Bom para comandos e cronograma, não para conversas longas.", ()),
}
# These only have a chat, and Taskfy itself runs the tools they ask for.
CHATS = ("gemini", "local")


PLANS = {"pro": "Pro", "max": "Max", "ultra": "Ultra", "team": "Team", "enterprise": "Enterprise"}


def find_program(name: str) -> str:
    """Path of a program, also when it was installed after Taskfy started and PATH is outdated.

    One screen asks for the same programs several times, and a missing one takes hundreds of disk reads. The
    answer is kept for a moment only, so a new installation still shows up by itself.
    """
    when, path = _found.get(name, (0.0, ""))
    if not when or time.monotonic() - when > KEEP_FOUND_SECONDS:
        path = _search_program(name)
        _found[name] = (time.monotonic(), path)
    return path


def _search_program(name: str) -> str:
    if found := shutil.which(name):
        return found
    home = Path.home()
    folders = [home / ".local" / "bin", home / ".grok" / "bin"]
    if appdata := os.getenv("APPDATA"):
        folders.append(Path(appdata) / "npm")
    if local := os.getenv("LOCALAPPDATA"):
        folders += [Path(local) / "Microsoft" / "WinGet" / "Links", Path(local) / "hermes" / "bin"]
    return shutil.which(name, path=os.pathsep.join(map(str, folders))) or ""


def open_console(program: str, *arguments: str) -> None:
    """Run a program in a console window of its own, for sign-ins the user completes there."""
    # cmd keeps the window open, so the result can be read.
    subprocess.Popen(
        ["cmd", "/k", program, *arguments],
        env=clean_env(),
        cwd=str(Path.home()),
        creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
    )


def claude_signed_in(program: str) -> str:
    """The plan of the account, or how else it is signed in. Empty when it is not."""
    try:
        answer = subprocess.run(
            [program, "auth", "status"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            env=clean_env(),
            creationflags=NO_WINDOW,
            check=False,
        )
        found = json.loads(answer.stdout)
        return str(found.get("subscriptionType") or found.get("authMethod") or "conta") if found.get("loggedIn") else ""
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return ""


def claude_note(account: str) -> str:
    """What pays for the messages. A key on the computer is used by Claude Code before the plan."""
    if any(clean_env().get(name) for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")):
        return (
            "Há uma chave de API nas variáveis do Windows (ANTHROPIC_API_KEY), e o Claude Code a usa antes do plano."
            " Para usar só o plano, apague essa variável e abra o Taskfy de novo."
        )
    if account in PLANS:
        return f"Usando o seu plano {PLANS[account]}, dentro dos limites dele. Nenhuma chave de API é usada."
    return "Conectado."


class HermesHome:
    """Taskfy's own copy of Hermes Agent (MIT, Nous Research), apart from any other one on the computer.

    It has its own settings, so that commands always ask first, whatever another Hermes is set to do.
    """

    MANNERS = (
        "O Taskfy é o programa que reúne as tarefas, os estudos e as notas do usuário. "
        "Responda em português do Brasil, de forma direta. Use as ferramentas do Taskfy para ver e criar "
        "tarefas e para ler e escrever notas do Obsidian. Antes de apagar, enviar ou gastar qualquer coisa, "
        "explique o que vai fazer e espere a confirmação."
    )

    def __init__(self, folder: Path):
        self.home = folder / "hermes"
        self.packages = folder / "hermes-programa"

    # Hermes only asks about the commands it finds dangerous, and a plain "rm file" is not one of them. In Taskfy it
    # asks about every command. The names keep an approval of common commands from covering the others.
    RULES = (
        (r"\b(rm|rmdir|del|erase|rd|unlink|remove-item)\b", "Apagar"),
        (r"\bgit\s+push\b|\bgh\b|\b(curl|wget|invoke-webrequest|invoke-restmethod|iwr|irm)\b", "Enviar ou baixar"),
        (r"\S", "Executar comando"),
    )
    # Programs that Hermes starts inherit its input. Git Bash hangs on a pipe that is being read, so Hermes keeps
    # the pipe to itself and gives them an empty input.
    START = (
        "import os, sys; pipe = os.dup(0); empty = os.open(os.devnull, os.O_RDONLY); os.dup2(empty, 0); "
        "os.close(empty); sys.stdin = os.fdopen(pipe, 'r', encoding='utf-8'); "
        "import re; from tools import approval; approval.DANGEROUS_PATTERNS_COMPILED += "
        "[(re.compile(rule), name) for rule, name in {rules!r}]; "
        "from acp_adapter.entry import main; sys.exit(main())"
    )

    @property
    def command(self) -> list[str]:
        python = Path(self.program).with_name("python.exe" if sys.platform.startswith("win") else "python")
        # -P keeps the files of the project folder from being imported in place of Hermes's.
        return [str(python), "-P", "-c", self.START.format(rules=self.RULES)]

    @property
    def program(self) -> str:
        scripts = "Scripts" if sys.platform.startswith("win") else "bin"
        found = self.packages / scripts / ("hermes-acp.exe" if sys.platform.startswith("win") else "hermes-acp")
        return str(found) if found.exists() else ""

    def install(self) -> None:
        """Download Hermes from PyPI, where Nous Research publishes it, into Taskfy's folder."""
        uv = find_program("uv")
        if not uv:
            raise OSError("Falta o programa uv. Instale com: winget install astral-sh.uv")
        self.packages.parent.mkdir(parents=True, exist_ok=True)
        python = self.packages / ("Scripts/python.exe" if sys.platform.startswith("win") else "bin/python")
        for command in (
            [uv, "venv", "--clear", "--python", "3.11", str(self.packages)],
            [uv, "pip", "install", "--python", str(python), f"hermes-agent[acp,mcp]=={HERMES_VERSION}"],
        ):
            result = subprocess.run(
                command,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=900,
                env=clean_env(),
                creationflags=NO_WINDOW,
                check=False,
            )
            if result.returncode:
                lines = result.stderr.strip().splitlines() or ["sem detalhes"]
                raise OSError(f"Não foi possível instalar o Hermes: {lines[-1]}")

    def prepare(self, address: str, model: str, key: str, persona: str = "") -> dict[str, str]:
        """Write the settings and return the environment to run with. The key is never written."""
        self.home.mkdir(parents=True, exist_ok=True)
        env = {"HERMES_HOME": str(self.home), "PYTHONUTF8": "1"}
        if address.rstrip("/") == OPENROUTER:
            provider = {"provider": "openrouter", "default": model}
            env["OPENROUTER_API_KEY"] = key
        else:
            provider = {"provider": "custom", "default": model, "base_url": address, "context_length": 128_000}
            if address.startswith("http://"):
                # On this computer memory is short, and Ollama cuts what passes 4096 unless told otherwise.
                provider |= {"context_length": 65_536, "ollama_num_ctx": 65_536}
            provider["api_key"] = "${TASKFY_HERMES_KEY}"
            env["TASKFY_HERMES_KEY"] = key or "sem-chave"
        config = {
            "model": provider,
            "approvals": {"mode": "manual", "cron_mode": "deny", "timeout": 3600},
            "agent": {"disabled_toolsets": ["cronjob", "computer_use", "code_execution"]},
        }
        # JSON is valid YAML.
        (self.home / "config.yaml").write_text(json.dumps(config, indent=2), encoding="utf-8")
        (self.home / "SOUL.md").write_text(f"{persona}\n\n{self.MANNERS}".strip(), encoding="utf-8")
        return env


def tools_command() -> list[str]:
    from taskfy.integrations.agents.tools_server import FLAG

    if getattr(sys, "frozen", False):
        return [sys.executable, FLAG]
    return [sys.executable, "-m", "taskfy", FLAG]


def tools_env(data_dir: Path) -> dict[str, str]:
    env = {"TASKFY_DATA_DIR": str(data_dir), "PYTHONUTF8": "1"}
    if getattr(sys, "frozen", False):
        # Without it, the second copy of the executable would share the unpacked folder of the first.
        return env | {"PYINSTALLER_RESET_ENVIRONMENT": "1"}
    return env | {"PYTHONPATH": str(project_root())}
