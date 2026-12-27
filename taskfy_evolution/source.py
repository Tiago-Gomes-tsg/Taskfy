"""The separate copy of the code where changes are made, with a history of its own.

The history is kept outside the folder that the agent sees, so it cannot rewrite it or add hooks to it.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

from taskfy_evolution.guards import Change
from taskfy_evolution.runtime import NO_WINDOW, SOURCE_FILES, SOURCE_FOLDERS, user_env

FETCH_SECONDS = 180


class SourceError(Exception):
    pass


class Source:
    def __init__(self, folder: Path):
        self.repo = folder / "historico.git"
        self.work = folder / "oficina"

    def _git(self, *arguments: str, env: dict | None = None, timeout: float = 120, online: bool = False) -> str:
        program = shutil.which("git")
        if not program:
            raise SourceError("Falta o programa Git. Instale com: winget install Git.Git")
        settings = {
            "GIT_DIR": str(self.repo),
            "GIT_WORK_TREE": str(self.work),
            "GIT_AUTHOR_NAME": "Taskfy",
            "GIT_AUTHOR_EMAIL": "taskfy@localhost",
            "GIT_COMMITTER_NAME": "Taskfy",
            "GIT_COMMITTER_EMAIL": "taskfy@localhost",
            "GIT_TERMINAL_PROMPT": "0",
            "GCM_INTERACTIVE": "never",
        }
        if not online:
            # The user's own Git settings could run hooks or change line endings. Only a download needs them.
            settings |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}
        environment = {key: value for key, value in user_env().items() if not key.upper().startswith("GIT_")}
        try:
            result = subprocess.run(
                [program, "-c", "core.autocrlf=false", "-c", f"core.hooksPath={os.devnull}", "-c", "gc.auto=0", *arguments],
                cwd=self.work,
                env=environment | settings | (env or {}),
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=timeout,
                creationflags=NO_WINDOW,
                check=False,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise SourceError(f"O Git não respondeu: {exc}") from exc
        if result.returncode:
            lines = result.stderr.decode("utf-8", "replace").strip().splitlines() or ["sem detalhes"]
            raise SourceError(f"Git: {lines[-1][:300]}")
        return result.stdout.decode("utf-8", "replace")

    def prepare(self) -> None:
        self.work.mkdir(parents=True, exist_ok=True)
        if not (self.repo / "HEAD").is_file():
            self._git("init", "-q")

    def _keep(self, commit: str) -> str:
        """Name the commit, so that Git never throws it away."""
        self._git("update-ref", f"refs/taskfy/{commit}", commit)
        return commit

    # The source the improvements start from

    def import_zip(self, archive: Path, message: str, parent: str = "") -> str:
        with tempfile.TemporaryDirectory(prefix="taskfy-fonte-") as temp:
            with zipfile.ZipFile(archive) as file:
                file.extractall(temp)
            return self._import(Path(temp), message, parent)

    def _import(self, folder: Path, message: str, parent: str) -> str:
        """Save a folder as a commit. Line endings become the same, or two copies would differ in every line."""
        for path in folder.rglob("*"):
            if path.is_file() and b"\0" not in (content := path.read_bytes()) and b"\r\n" in content:
                path.write_bytes(content.replace(b"\r\n", b"\n"))
        with tempfile.TemporaryDirectory(prefix="taskfy-indice-") as temp:
            env = {"GIT_WORK_TREE": str(folder), "GIT_INDEX_FILE": str(Path(temp) / "index")}
            self._git("--work-tree", str(folder), "add", "-A", "-f", str(folder), env=env)
            tree = self._git("write-tree", env=env).strip()
        parents = ["-p", parent] if parent else []
        return self._keep(self._git("commit-tree", tree, *parents, "-m", message).strip())

    def fetch(self, address: str, parent: str) -> tuple[str, str]:
        """Download the newest source of the user's repository. Returns its version and a commit of it."""
        if not re.match(r"https://[\w.-]+/[\w./-]+$", address) and not Path(address).is_dir():
            raise SourceError("Use um endereço https do repositório.")
        self._git("fetch", "-q", "--depth", "1", "--no-tags", address, "HEAD", timeout=FETCH_SECONDS, online=True)
        found = self._git("rev-parse", "FETCH_HEAD").strip()
        with tempfile.TemporaryDirectory(prefix="taskfy-remoto-") as temp:
            self.export(found, Path(temp), *SOURCE_FOLDERS, *SOURCE_FILES)
            version = read_version(Path(temp))
            return version, self._import(Path(temp), f"Versão {version} do repositório", parent)

    # Making a change

    def start(self, commit: str) -> None:
        self._git("checkout", "-q", "-f", "--detach", commit)
        self._git("clean", "-q", "-f", "-d", "-x")

    def merge(self, commit: str) -> bool:
        """Join another commit to the current one. False when both changed the same lines."""
        try:
            self._git("merge", "-q", "--no-commit", "--no-ff", commit)
        except SourceError:
            self._git("reset", "-q", "--hard")
            return False
        return True

    def apply(self, commit: str) -> bool:
        """Repeat a change over the current commit."""
        try:
            self._git("cherry-pick", "--no-commit", commit)
        except SourceError:
            self._git("reset", "-q", "--hard")
            return False
        return True

    def changes(self) -> list[Change]:
        # Also what .gitignore hides: the tests would load it.
        self._git("add", "-A", "-f")
        listing = self._git("diff", "--cached", "--no-renames", "--name-status", "-z").split("\0")
        found = []
        for status, path in zip(listing[::2], listing[1::2], strict=False):
            before = None if status == "A" else self._git("show", f"HEAD:{path}")
            file = self.work / path
            after = None if status == "D" else file.read_bytes().decode("utf-8", "replace")
            found.append(Change(path, before, after))
        return found

    def sweep(self) -> None:
        """Remove what the tests left behind. The change itself is already in the index."""
        self._git("clean", "-q", "-f", "-d", "-x")

    def lines(self, commit: str, path: str) -> int:
        """How many lines a file of the code has, or 0 when it does not exist."""
        try:
            return len(self._git("show", f"{commit}:{path}").splitlines())
        except SourceError:
            return 0

    def undo(self, paths: list[str]) -> None:
        for path in paths:
            self._git("reset", "-q", "HEAD", "--", path)
            try:
                self._git("checkout", "-q", "HEAD", "--", path)
            except SourceError:
                (self.work / path).unlink(missing_ok=True)  # It did not exist before.

    def diff(self) -> tuple[str, int, int]:
        """The text of the changes, and how many lines were added and removed."""
        counts = [line.split("\t") for line in self._git("diff", "--cached", "--numstat").splitlines()]
        added, removed = (sum(int(row[index]) for row in counts if row[index].isdigit()) for index in (0, 1))
        return self._git("diff", "--cached"), added, removed

    def commit(self, message: str) -> str:
        self._git("commit", "-q", "--no-verify", "-m", message)
        return self._keep(self._git("rev-parse", "HEAD").strip())

    def export(self, commit: str, target: Path, *paths: str) -> None:
        present = set(self._git("ls-tree", "--name-only", commit).splitlines())
        with tempfile.TemporaryDirectory(prefix="taskfy-exportar-") as temp:
            archive = Path(temp) / "versao.zip"
            self._git("archive", "--format=zip", "-o", str(archive), commit, *(p for p in paths if p in present))
            with zipfile.ZipFile(archive) as file:
                file.extractall(target)

    def same(self, one: str, other: str, *paths: str) -> bool:
        return not self._git("diff", "--name-only", one, other, "--", *paths).strip()


def read_version(folder: Path) -> str:
    try:
        text = (folder / "pyproject.toml").read_text(encoding="utf-8")
    except OSError:
        text = ""
    found = re.search(r'^version\s*=\s*"([\d.]+)"', text, re.M)
    if not found:
        raise SourceError("Este repositório não tem o Taskfy.")
    return found[1]


def number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split(".") if part.isdecimal())
