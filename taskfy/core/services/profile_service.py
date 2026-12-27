from __future__ import annotations

import getpass
import hashlib
import shutil
from base64 import b64decode, b64encode
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import (
    MAX_PROFILE_NAME_LENGTH,
    clean_limited_text,
    validate_profile_photo,
)
from taskfy.core.models.entities import LocalProfile
from taskfy.core.repositories.profile_repository import ProfileRepository

UNNAMED = "Usuário Taskfy"
PHOTO_SIDE = 384
BIG_FILE = 1_000_000
MAX_PHOTO = 200_000  # characters. The same limit is in celular/src/perfil.js.


class ProfileService:
    def __init__(self, profiles: ProfileRepository, profile_images_dir: Path):
        self.profiles = profiles
        self.profile_images_dir = profile_images_dir
        self.profile_images_dir.mkdir(parents=True, exist_ok=True)

    def get_profile(self) -> LocalProfile:
        """The photo may have arrived from another device, as text. Here it becomes a file again."""
        profile = self.profiles.get()
        path = Path(profile.photo_path) if profile.photo_path else None
        if profile.photo is None:  # Of a version that did not send it to the other devices.
            if not path or not (small := _small_photo(path)):
                return profile
            try:
                stored = self._store_profile_photo(path, small)
            except ValidationError:
                return profile
            self._remove_internal_photo(path)
            return self.profiles.update(photo=small, photo_path=str(stored))
        if not profile.photo:
            if not path:
                return profile
            self._remove_internal_photo(path)
            return self.profiles.update(photo_path=None)
        if path and path.name.startswith(_mark(profile.photo)) and path.is_file():
            return profile
        if not _read_photo(profile.photo):
            return profile
        try:
            stored = self._store_small(profile.photo)
        except OSError:
            return profile
        if path:
            self._remove_internal_photo(path)
        return self.profiles.update(photo_path=str(stored))

    def owner(self) -> str:
        """Whose Taskfy this is: the name in the profile or, while it has none, the one of the account of the system."""
        name = " ".join(self.get_profile().name.split())
        if name and name != UNNAMED:
            return name
        try:
            return getpass.getuser()
        except (OSError, KeyError, ImportError):
            return ""

    def update_profile(
        self,
        *,
        name: str | None = None,
        theme_preference: str | None = None,
        privacy_mode: bool | None = None,
        photo_source: Path | None = None,
    ) -> LocalProfile:
        changes: dict[str, object] = {}
        if name is not None:
            clean_name = clean_limited_text(name, MAX_PROFILE_NAME_LENGTH, "um nome para o perfil")
            changes["name"] = clean_name or UNNAMED
        if theme_preference is not None:
            changes["theme_preference"] = theme_preference
        if privacy_mode is not None:
            changes["privacy_mode"] = privacy_mode
        if photo_source is not None:
            source = validate_profile_photo(photo_source)
            if not (small := _small_photo(source)):
                raise ValidationError("Foto de perfil: não foi possível ler a imagem.")
            if source.stat().st_size > BIG_FILE:  # The photo of a phone would be read whole at every drawing.
                stored = self._store_small(small)
            else:
                stored = self._store_profile_photo(source, small)
            changes |= {"photo": small, "photo_path": str(stored)}
        return self.profiles.update(**changes)

    def remove_profile_photo(self) -> LocalProfile:
        profile = self.get_profile()
        if profile.photo_path:
            self._remove_internal_photo(Path(profile.photo_path))
        return self.profiles.update(photo="", photo_path=None)

    def _store_small(self, small: str) -> Path:
        stored = self.profile_images_dir / f"{_mark(small)}{uuid4().hex[:12]}.jpg"
        stored.write_bytes(b64decode(small))
        return stored

    def _store_profile_photo(self, source: Path, small: str) -> Path:
        suffix = source.suffix.lower() or ".png"
        target = self.profile_images_dir / f"{_mark(small)}{uuid4().hex[:12]}{suffix}"
        try:
            with source.open("rb") as source_file, target.open("xb") as target_file:
                shutil.copyfileobj(source_file, target_file)
        except OSError as exc:
            raise ValidationError(
                "Não foi possível salvar a foto de perfil. Feche o arquivo em outros programas e tente novamente."
            ) from exc
        return target

    def _remove_internal_photo(self, photo_path: Path) -> None:
        try:
            resolved = photo_path.expanduser().resolve()
            profile_dir = self.profile_images_dir.resolve()
        except OSError:
            return
        if resolved.parent != profile_dir:
            return
        with suppress(OSError):
            resolved.unlink(missing_ok=True)


def _mark(small: str) -> str:
    """Starts the name of the file, and tells whether it is still the photo that the devices share."""
    return f"profile-{hashlib.sha256(small.encode()).hexdigest()[:16]}-"


def _small_photo(path: Path) -> str:
    """A JPEG in base64 without what the camera wrote in the file, such as the place. Empty when it cannot be read."""
    from PySide6.QtCore import QBuffer, QIODevice, Qt
    from PySide6.QtGui import QImage, QPainter

    from taskfy.ui.image_utils import read_picture

    image = read_picture(path)
    if image.isNull():
        return ""
    if max(image.width(), image.height()) > PHOTO_SIDE:
        image = image.scaled(
            PHOTO_SIDE, PHOTO_SIDE, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
        )
    plain = QImage(image.size(), QImage.Format.Format_RGB32)
    plain.fill(Qt.GlobalColor.white)  # Where it was transparent.
    painter = QPainter(plain)
    painter.drawImage(0, 0, image)
    painter.end()
    for quality in (82, 60, 40):
        buffer = QBuffer()
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        plain.save(buffer, "JPG", quality)
        text = b64encode(bytes(buffer.data())).decode("ascii")
        if len(text) <= MAX_PHOTO:
            return text
    return ""


def _read_photo(small: str) -> bytes:
    """Empty for what is not a photo: any device of the group can write in this column."""
    from taskfy.ui.image_utils import read_image

    if len(small) > MAX_PHOTO:
        return b""
    try:
        content = b64decode(small, validate=True)
    except ValueError:
        return b""
    return b"" if read_image(content, ("jpeg",)).isNull() else content
