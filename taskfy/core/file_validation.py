from __future__ import annotations

from pathlib import Path

from taskfy.core.errors import ValidationError

ALLOWED_PROFILE_PHOTO_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_TASK_IMAGE_EXTENSIONS = ALLOWED_PROFILE_PHOTO_EXTENSIONS | {".bmp"}
ALLOWED_AUDIO_EXTENSIONS = {".mp3", ".mp4", ".m4a", ".wav", ".ogg", ".opus", ".flac", ".aac", ".wma"}
COMIC_ARCHIVES = {".cbz", ".cbr", ".cb7", ".zip", ".rar", ".7z"}
ALLOWED_BOOK_EXTENSIONS = {".epub", ".pdf"} | COMIC_ARCHIVES
VIDEO_EXTENSIONS = {".mkv", ".mp4", ".m4v", ".avi", ".webm", ".mov", ".ts", ".m2ts", ".wmv", ".ogv"}
COMIC_PAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

MAX_TASK_TITLE_LENGTH = 120
MAX_TASK_DESCRIPTION_LENGTH = 2000
MAX_TASK_NOTES_LENGTH = 3000
MAX_TASK_ICON_LENGTH = 32
MAX_COLOR_LENGTH = 7
MAX_PROFILE_NAME_LENGTH = 80
MAX_CATEGORY_NAME_LENGTH = 60
MAX_PRIORITY_NAME_LENGTH = 60
MAX_PRIORITY_DESCRIPTION_LENGTH = 160
MAX_FILE_PATH_LENGTH = 1024

MIN_PROFILE_PHOTO_SIDE = 256
MAX_PROFILE_PHOTO_POINTS = 80_000_000  # The same as MOST_POINTS in image_utils.py.


def is_far(path: str | Path) -> bool:
    """Whether only looking at this path makes Windows talk to another computer, and say who the user is, or to a device."""
    return str(path).replace("\\", "/").startswith("//")


def validate_existing_file(path: Path, allowed_extensions: set[str], label: str) -> Path:
    path = path.expanduser().resolve()
    if len(str(path)) > MAX_FILE_PATH_LENGTH:
        raise ValidationError(f"{label}: o caminho é longo demais.")
    if path.suffix.lower() not in allowed_extensions:
        allowed = ", ".join(sorted(allowed_extensions))
        raise ValidationError(f"{label}: use apenas arquivos {allowed}.")
    if not path.is_file():
        raise ValidationError(f"{label}: arquivo não encontrado.")
    return path


def validate_profile_photo(path: Path) -> Path:
    path = validate_existing_file(path, ALLOWED_PROFILE_PHOTO_EXTENSIONS, "Foto de perfil")
    width, height = image_size(path)
    if width <= 0 or height <= 0:
        raise ValidationError("Foto de perfil: não foi possível ler a imagem.")
    if width < MIN_PROFILE_PHOTO_SIDE or height < MIN_PROFILE_PHOTO_SIDE:
        raise ValidationError("Foto de perfil: use uma imagem de pelo menos 256 x 256 px.")
    if width * height > MAX_PROFILE_PHOTO_POINTS:
        raise ValidationError("Foto de perfil: use uma imagem de até 80 megapixels.")
    return path


def image_size(path: Path) -> tuple[int, int]:
    try:
        from PySide6.QtGui import QImageReader
    except ImportError:
        return (0, 0)
    from taskfy.ui.image_utils import image_format

    # By the content, because the name of the file says nothing of what is in it.
    with path.open("rb") as file:
        kind = image_format(file.read(16))
    if not kind:
        return (0, 0)
    reader = QImageReader(str(path), kind.encode())
    reader.setAutoDetectImageFormat(False)
    size = reader.size()
    if not size.isValid():
        return (0, 0)
    return (size.width(), size.height())


def clean_limited_text(value: object, limit: int, label: str, *, required: bool = False) -> str:
    text = str(value or "").strip()
    if required and not text:
        raise ValidationError(f"Informe {label}.")
    if len(text) > limit:
        raise ValidationError(f"{label} pode ter no máximo {limit} caracteres.")
    return text


def normalize_hex_color(value: str | None, default: str) -> str:
    color = (value or default).strip()
    if not color.startswith("#"):
        color = f"#{color}"
    if len(color) != MAX_COLOR_LENGTH:
        raise ValidationError("A cor precisa estar no formato #RRGGBB.")
    try:
        int(color[1:], 16)
    except ValueError as exc:
        raise ValidationError("A cor precisa estar no formato #RRGGBB.") from exc
    return color.upper()
