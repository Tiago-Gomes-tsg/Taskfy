"""An Obsidian vault: a folder of Markdown notes. Obsidian does not need to be open or installed."""

from __future__ import annotations

import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from taskfy.core.errors import NotFoundError, ValidationError
from taskfy.core.text import fold

NOTE_LIMIT = 200_000


def known_vaults() -> list[Path]:
    """The vaults this computer's Obsidian already opened."""
    settings = Path(os.getenv("APPDATA", "")) / "obsidian" / "obsidian.json"
    try:
        vaults = json.loads(settings.read_text(encoding="utf-8")).get("vaults", {}).values()
        return [path for vault in vaults if (path := Path(str(vault.get("path", "")))).is_dir()]
    except (OSError, ValueError, AttributeError):
        return []


class Vault:
    def __init__(self, folder: Path):
        self.folder = folder.resolve()
        if not self.folder.is_dir():
            raise ValidationError("A pasta de notas do Obsidian não foi encontrada.")

    @classmethod
    def create(cls, folder: Path) -> Vault:
        """Obsidian recognises a vault by its '.obsidian' folder."""
        (folder / ".obsidian").mkdir(parents=True, exist_ok=True)
        return cls(folder)

    def notes(self) -> list[Path]:
        """Paths relative to the vault, newest first. Hidden folders hold settings and trash."""
        found = []
        for root, folders, files in os.walk(self.folder):
            folders[:] = [name for name in folders if not name.startswith(".")]
            found += [Path(root, name) for name in files if name.lower().endswith(".md")]
        found.sort(key=lambda path: path.stat().st_mtime, reverse=True)
        return [path.relative_to(self.folder) for path in found]

    def search(self, text: str, limit: int = 20) -> list[tuple[str, str]]:
        """Notes with every word in the name or in the text, and the first line that matches."""
        words = fold(text).split()
        found = []
        for note in self.notes():
            if len(found) >= limit:
                break
            content = self._load(self.folder / note)
            name = fold(note.as_posix())
            folded = fold(content)
            if all(word in name or word in folded for word in words):
                lines = [line.strip() for line in content.splitlines() if line.strip()]
                line = next((item for item in lines if any(word in fold(item) for word in words)), "")
                found.append((note.as_posix(), (line or (lines[0] if lines else ""))[:200]))
        return found

    def read(self, name: str) -> str:
        path = self._path(name)
        if not path.is_file():
            raise NotFoundError(f"Nota não encontrada: {name}")
        return self._load(path)[:NOTE_LIMIT]

    def write(self, name: str, text: str, mode: str = "criar") -> str:
        """`mode` is criar, acrescentar or substituir. Replacing keeps the old note in the vault's trash."""
        path = self._path(name)
        exists = path.exists()
        if mode == "criar" and exists:
            raise ValidationError(f"A nota {name} já existe. Use acrescentar ou substituir.")
        if mode not in {"criar", "acrescentar", "substituir"}:
            raise ValidationError(f"Modo inválido: {mode}")
        path.parent.mkdir(parents=True, exist_ok=True)
        if mode == "acrescentar" and exists:
            before = self._load(path)
            text = f"{before}{'' if before.endswith(chr(10)) or not before else chr(10)}{text}"
        elif mode == "substituir" and exists:
            trash = self.folder / ".trash"
            trash.mkdir(exist_ok=True)
            shutil.copy2(path, trash / f"{path.stem} {datetime.now():%Y-%m-%d %H%M%S%f}.md")
        path.write_text(text, encoding="utf-8")
        return path.relative_to(self.folder).as_posix()

    def _path(self, name: str) -> Path:
        name = name.strip().replace("\\", "/")
        if not name:
            raise ValidationError("Informe o nome da nota.")
        path = (self.folder / (name if name.lower().endswith(".md") else f"{name}.md")).resolve()
        if not path.is_relative_to(self.folder):
            raise ValidationError("A nota precisa ficar dentro da pasta do Obsidian.")
        relative = path.relative_to(self.folder)
        if any(part.startswith(".") for part in relative.parts) or ":" in relative.as_posix():
            raise ValidationError("Nome de nota inválido.")
        return path

    @staticmethod
    def _load(path: Path) -> str:
        try:
            return path.read_text(encoding="utf-8-sig", errors="replace")
        except OSError:
            return ""
