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


def pick_book_file(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Importar EPUB ou PDF",
        str(Path.home()),
        _filter("Livros", ALLOWED_BOOK_EXTENSIONS),
    )
    return Path(path) if path else None


def pick_google_oauth_client(parent: QWidget) -> Path | None:
    path, _selected = QFileDialog.getOpenFileName(
        parent,
        "Importar OAuth Client JSON do Google",
        str(Path.home()),
        "Google OAuth Client (*.json)",
    )
    return Path(path) if path else None
