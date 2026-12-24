"""Plugins and skills of Claude Code, managed through the program's own commands."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.core.time_utils import local_now
from taskfy.integrations.agents.process import NO_WINDOW, clean_env

PLUGIN_ID = re.compile(r"[A-Za-z0-9][\w.-]*@[A-Za-z0-9][\w.-]*")
SKILL_NAME = re.compile(r"[A-Za-z0-9][\w.-]{0,79}")
# owner/repo or an https address. Nothing that could be read as an option or a local program.
SOURCE = re.compile(r"[A-Za-z0-9][\w.-]*/[\w.-]+|https://[^\s\"'|&<>^%]+")
ACTIONS = ("install", "uninstall", "enable", "disable", "update")
BATCH_LIMIT = 200
# What Claude Code and git say, and what to tell the person.
REASONS = (
    (r"could ?n.t resolve|could not resolve|ENOTFOUND|ETIMEDOUT|ECONN", "Sem conexão com o site do plugin."),
    (
        r"repository not found|authentication failed|could not read username|permission denied \(publickey",
        "O repositório não existe mais ou é privado.",
    ),
    (r"EBUSY|EPERM|being used by another", "Um arquivo do plugin está em uso. Feche as conversas e tente de novo."),
)
SKILL_LIMIT = 50 * 1024 * 1024


@dataclass(frozen=True)
class Plugin:
    id: str
    name: str
    marketplace: str
    description: str = ""
    version: str = ""
    source: str = ""  # Where the code comes from, for the user to judge.
    installs: int = 0
    installed: bool = False
    enabled: bool = False
    managed: bool = False  # Comes with Claude Code or from the claude.ai account, and is changed there.
    owned: bool = False  # Offered here, but one with this name already comes from the claude.ai account.


@dataclass(frozen=True)
class Skill:
    name: str
    description: str


@dataclass
class Step:
    """One plugin of a list being installed."""

    id: str
    name: str
    state: str = "waiting"  # waiting, running, done, failed or stopped
    reason: str = ""


class ClaudePlugins:
    def __init__(self, program: Callable[[], str], folder: Path, home: Path | None = None):
        self._program = program
        self._folder = folder
        self.skills_folder = (home or Path.home() / ".claude") / "skills"
        self._plugins: list[Plugin] | None = None
        self._changing = threading.Lock()  # Two changes at once would overwrite the settings of Claude Code.
        self._queue = threading.Lock()
        self._steps: list[Step] = []
        self._installing = False

    def _run(self, *arguments: str, timeout: int = 180) -> tuple[bool, str, str]:
        program = self._program()
        if not program:
            raise IntegrationUnavailableError("O Claude Code ainda não está instalado. Veja em Conexões.")
        self._folder.mkdir(parents=True, exist_ok=True)
        try:
            result = subprocess.run(
                [program, "plugin", *arguments],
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
        return result.returncode == 0, result.stdout, result.stderr

    # Plugins

    def list(self, *, fresh: bool = False) -> list[Plugin]:
        """Installed plugins first, then the ones that can be installed, the most used first. Slow when fresh."""
        if self._plugins is None or fresh:
            ok, output, errors = self._run("list", "--json", "--available")
            try:
                data = json.loads(output)
            except ValueError:
                raise TaskfyError(f"O Claude Code não listou os plugins: {_last(errors)}") from None
            if not ok or not isinstance(data, dict):
                raise TaskfyError("O Claude Code não listou os plugins.")
            self._plugins = _read(data)
        return self._plugins

    def find(self, text: str, limit: int = 60) -> list[Plugin]:
        words = text.lower().split()
        found = (
            item
            for item in self.list()
            if not item.installed and all(word in f"{item.id} {item.description}".lower() for word in words)
        )
        return [item for item, _index in zip(found, range(limit), strict=False)]

    def change(self, action: str, plugin_id: str) -> None:
        if action not in ACTIONS or not PLUGIN_ID.fullmatch(plugin_id):
            raise ValidationError("Plugin inválido.")
        try:
            self._change(action, plugin_id)
        finally:
            self._plugins = None

    def _change(self, action: str, plugin_id: str) -> None:
        # Without -y, Claude Code refuses plugins that install by running a command chosen by someone else.
        with self._changing:
            ok, output, errors = self._run(action, plugin_id, "--json", timeout=600)
        answer = _last_json(output)
        if answer.get("shownCommand"):
            raise TaskfyError(
                "Este plugin executa um comando próprio para se instalar. Por segurança, isso só pode ser aprovado"
                f" no terminal, com: claude plugin {action} {plugin_id}"
            )
        if not ok or answer.get("outcome") == "failed":
            message = str(answer.get("message") or _last(errors))
            known = next((text for pattern, text in REASONS if re.search(pattern, message, re.IGNORECASE)), "")
            raise TaskfyError(known or f"O Claude Code recusou: {message}")

    # Several at once

    def install_all(self, plugin_ids: Iterable[str], done: Callable[[], object] | None = None) -> None:
        """Install one after the other in a thread. One that fails does not stop the others.

        While a list is being installed, more plugins join its end. `done` is called in the thread.
        """
        wanted = list(dict.fromkeys(plugin_ids))
        if not wanted or not all(PLUGIN_ID.fullmatch(item) for item in wanted):
            raise ValidationError("Plugin inválido.")
        if len(wanted) > BATCH_LIMIT:
            raise ValidationError(f"Escolha até {BATCH_LIMIT} plugins por vez.")
        names = {item.id: item.name for item in self._plugins or []}
        with self._queue:
            if not self._installing:
                self._steps = []
            going = {step.id for step in self._steps if step.state in {"waiting", "running", "done"}}
            self._steps = [step for step in self._steps if step.id in going or step.id not in wanted]
            self._steps += [
                Step(item, names.get(item) or item.rpartition("@")[0]) for item in wanted if item not in going
            ]
            if self._installing:
                return
            self._installing = True
        threading.Thread(target=self._install_steps, args=(done,), name="plugins", daemon=True).start()

    def _install_steps(self, done: Callable[[], object] | None) -> None:
        while True:
            with self._queue:
                step = next((item for item in self._steps if item.state == "waiting"), None)
                if step:
                    step.state = "running"
            if not step:
                with suppress(TaskfyError):
                    self.list(fresh=True)
                with self._queue:
                    if any(item.state == "waiting" for item in self._steps):
                        continue  # More were chosen while the list was being read.
                    self._installing = False
                break
            try:
                self._change("install", step.id)
                step.state = "done"
            except Exception as exc:  # The next ones must still be installed.
                step.reason, step.state = str(exc) or "sem detalhes", "failed"
        if done:
            with suppress(Exception):
                done()

    def stop_installing(self) -> None:
        """The one being installed ends normally, and the next ones are left out."""
        with self._queue:
            for step in self._steps:
                if step.state == "waiting":
                    step.state = "stopped"

    def progress(self) -> tuple[bool, list[Step]]:
        """Whether a list is being installed, and how each plugin of the last list went."""
        with self._queue:
            return self._installing, [replace(step) for step in self._steps]

    def forget_progress(self) -> None:
        with self._queue:
            if not self._installing:
                self._steps = []

    # Marketplaces

    def marketplaces(self) -> list[tuple[str, str]]:
        """Name and address of each catalogue of plugins."""
        _ok, output, errors = self._run("marketplace", "list", "--json")
        try:
            found = json.loads(output)
            return [(item["name"], str(item.get("repo") or item.get("url") or item.get("path") or "")) for item in found]
        except (ValueError, TypeError, KeyError):
            raise TaskfyError(f"O Claude Code não listou os catálogos: {_last(errors)}") from None

    def add_marketplace(self, source: str) -> None:
        source = source.strip()
        if not SOURCE.fullmatch(source):
            raise ValidationError("Use dono/repositório do GitHub ou um endereço https.")
        self._change_marketplace("add", source)

    def remove_marketplace(self, name: str) -> None:
        if not SKILL_NAME.fullmatch(name):
            raise ValidationError("Catálogo inválido.")
        self._change_marketplace("remove", name)

    def _change_marketplace(self, action: str, value: str) -> None:
        ok, output, errors = self._run("marketplace", action, value, "--json", timeout=600)
        self._plugins = None
        answer = _last_json(output)
        if not ok or answer.get("outcome") == "failed":
            raise TaskfyError(f"O Claude Code recusou: {answer.get('message') or _last(errors)}")

    # Skills are folders with a SKILL.md that Claude Code reads by itself.

    def skills(self) -> list[Skill]:
        try:
            folders = sorted(self.skills_folder.iterdir(), key=lambda item: item.name.lower())
        except OSError:
            return []
        return [Skill(item.name, describe(item)) for item in folders if (item / "SKILL.md").is_file()]

    def add_skill(self, folder: Path) -> Skill:
        if not (folder / "SKILL.md").is_file():
            raise ValidationError("Escolha uma pasta que tenha o arquivo SKILL.md.")
        name = re.sub(r"[^\w.-]+", "-", folder.name).strip("-.")
        if not SKILL_NAME.fullmatch(name):
            raise ValidationError("O nome da pasta não serve para uma skill.")
        target = self.skills_folder / name
        if target.exists():
            raise ValidationError(f"Já existe uma skill chamada {name}.")
        if sum(item.stat().st_size for item in folder.rglob("*") if item.is_file()) > SKILL_LIMIT:
            raise ValidationError("Esta pasta tem mais de 50 MB. Escolha só a pasta da skill.")
        self.skills_folder.mkdir(parents=True, exist_ok=True)
        shutil.copytree(folder, target, ignore=shutil.ignore_patterns(".git"))
        return Skill(name, describe(target))

    def remove_skill(self, name: str) -> Path:
        """Take a skill out of use. The folder is kept and its new place is returned."""
        source = self.skills_folder / name
        if not SKILL_NAME.fullmatch(name) or not (source / "SKILL.md").is_file():
            raise ValidationError("Esta skill não existe mais.")
        removed = self._folder / "skills-removidas"
        removed.mkdir(parents=True, exist_ok=True)
        target = removed / f"{name}-{local_now():%Y%m%d-%H%M%S}"
        shutil.move(source, target)
        return target


def describe(folder: Path) -> str:
    """The 'description' of the header of SKILL.md, in one line."""
    try:
        text = (folder / "SKILL.md").read_text(encoding="utf-8", errors="replace")[:8000]
    except OSError:
        return ""
    header = re.match(r"\s*---\n(.*?)\n---", text.replace("\r\n", "\n"), re.DOTALL)
    found = re.search(r"^description:[ \t]*(.*(?:\n[ \t]+.*)*)", header.group(1), re.MULTILINE) if header else None
    return " ".join(re.sub(r"^[>|][+-]?\s", "", found.group(1) + " ").split()).strip("\"'") if found else ""


def _read(data: dict) -> list[Plugin]:
    offered = {str(item.get("pluginId")): item for item in data.get("available") or []}
    installed, others = [], []
    for item in data.get("installed") or []:
        plugin_id = str(item.get("id"))
        name, _at, marketplace = plugin_id.rpartition("@")
        offered.pop(plugin_id, None)
        installed.append(
            Plugin(
                plugin_id,
                str(item.get("displayName") or name),
                marketplace,
                str(item.get("summary") or _own_description(item.get("installPath"))),
                "" if item.get("version") == "unknown" else str(item.get("version") or ""),
                installed=True,
                enabled=bool(item.get("enabled")),
                managed=marketplace in {"synced", "builtin"} or item.get("scope") != "user",
            )
        )
    account = {item.id.rpartition("@")[0] for item in installed if item.marketplace == "synced"}
    for plugin_id, item in offered.items():
        if PLUGIN_ID.fullmatch(plugin_id):
            others.append(
                Plugin(
                    plugin_id,
                    str(item.get("name") or plugin_id),
                    str(item.get("marketplaceName") or ""),
                    str(item.get("description") or ""),
                    str(item.get("version") or ""),
                    _source(item.get("source")),
                    int(item.get("installCount") or 0),
                    owned=plugin_id.rpartition("@")[0] in account,
                )
            )
    installed.sort(key=lambda item: (item.managed, item.name.lower()))
    others.sort(key=lambda item: -item.installs)
    return installed + others


def _own_description(folder: object) -> str:
    try:
        text = (Path(str(folder)) / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8")
        return str(json.loads(text).get("description") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def _source(source: object) -> str:
    if isinstance(source, dict):
        return str(source.get("url") or source.get("repo") or source.get("package") or "")
    return ""  # A folder inside the marketplace itself.


def _last_json(output: str) -> dict:
    for line in reversed(output.strip().splitlines()):
        try:
            found = json.loads(line)
        except ValueError:
            continue
        if isinstance(found, dict):
            return found
    return {}


def _last(errors: str) -> str:
    return (errors.strip().splitlines() or ["sem detalhes"])[-1][:300]
