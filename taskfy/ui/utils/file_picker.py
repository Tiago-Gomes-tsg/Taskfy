from __future__ import annotations

from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QWidget

from taskfy.core.file_validation import (
    ALLOWED_AUDIO_EXTENSIONS,
    ALLOWED_BOOK_EXTENSIONS,
    ALLOWED_PROFILE_PHOTO_EXTENSIONS,
    ALLOWED_TASK_IMAGE_EXTENSIONS,
)


def _filter(label: str, extensions: set[str]) -> str:
    patterns = " ".join(f"*{extension}" for extension in sorted(extensions))
    return f"{label} ({patterns})"


def pick_profile_photo(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Selecionar foto de perfil",
        str(Path.home()),
        _filter("Imagens", ALLOWED_PROFILE_PHOTO_EXTENSIONS),
    )
    return Path(path) if path else None


def pick_task_image(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Selecionar imagem da tarefa",
        str(Path.home()),
        _filter("Imagens", ALLOWED_TASK_IMAGE_EXTENSIONS),
    )
    return Path(path) if path else None


def pick_audio_files(parent: QWidget) -> list[Path]:
    paths, _selected = QFileDialog.getOpenFileNames(
        parent,
        "Adicionar músicas",
        str(Path.home()),
        _filter("Áudio", ALLOWED_AUDIO_EXTENSIONS),
    )
    return [Path(path) for path in paths]


def pick_audio_folder(parent: QWidget) -> list[Path]:
    path = QFileDialog.getExistingDirectory(parent, "Adicionar uma pasta de músicas", str(Path.home()))
    return audio_files([Path(path)]) if path else []


def audio_files(paths: list[Path]) -> list[Path]:
    """The given files plus the music inside the given folders."""
    found: list[Path] = []
    for path in paths:
        if path.is_dir():
            inside = (item for item in path.rglob("*") if item.suffix.lower() in ALLOWED_AUDIO_EXTENSIONS)
            found += sorted(item for item in inside if item.is_file())
        else:
            found.append(path)
    return found


def pick_card_file(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent, "Importar cartões", str(Path.home()), "Cartões em texto (*.csv *.txt *.tsv)"
    )
    return Path(path) if path else None


def pick_notebook_files(parent: QWidget) -> list[Path]:
    paths, _selected = QFileDialog.getOpenFileNames(
        parent, "Adicionar fontes", str(Path.home()), "Textos (*.pdf *.epub *.docx *.txt *.md)"
    )
    return [Path(path) for path in paths]


def pick_book_file(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Importar livro ou mangá",
        str(Path.home()),
        _filter("Livros", ALLOWED_BOOK_EXTENSIONS),
    )
    return Path(path) if path else None


def pick_book_files(parent: QWidget) -> list[Path]:
    paths, _selected = QFileDialog.getOpenFileNames(
        parent, "Importar livros ou quadrinhos", str(Path.home()), _filter("Livros e quadrinhos", ALLOWED_BOOK_EXTENSIONS)
    )
    return [Path(path) for path in paths]


def pick_book_folder(parent: QWidget) -> Path | None:
    path = QFileDialog.getExistingDirectory(parent, "Importar uma pasta de livros ou quadrinhos", str(Path.home()))
    return Path(path) if path else None


def pick_google_oauth_client(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Importar OAuth Client JSON do Google",
        str(Path.home()),
        "Google OAuth Client (*.json)",
    )
    return Path(path) if path else None


def pick_backup_file(parent: QWidget, folder: Path) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Escolher backup para restaurar",
        str(folder),
        "Backup do Taskfy (*.zip *.sqlite3)",
    )
    return Path(path) if path else None


def pick_folder(parent: QWidget, title: str, folder: Path) -> Path | None:
    path = QFileDialog.getExistingDirectory(parent, title, str(folder))
    return Path(path) if path else None


def pick_any_files(parent: QWidget, title: str) -> list[Path]:
    paths, _selected = QFileDialog.getOpenFileNames(parent, title, str(Path.home()))
    return [Path(path) for path in paths]


def pick_any_file(parent: QWidget, title: str) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(parent, title, str(Path.home()))
    return Path(path) if path else None


def pick_files(parent: QWidget, title: str, extensions: set[str], *, several: bool = True) -> list[Path]:
    choose = QFileDialog.getOpenFileNames if several else QFileDialog.getOpenFileName
    found, _selected = choose(parent, title, str(Path.home()), _filter("Arquivos", extensions))
    return [Path(path) for path in ([found] if isinstance(found, str) else found) if path]
