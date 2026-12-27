from __future__ import annotations

import getpass
import shutil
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


class ProfileService:
    def __init__(self, profiles: ProfileRepository, profile_images_dir: Path):
        self.profiles = profiles
        self.profile_images_dir = profile_images_dir
        self.profile_images_dir.mkdir(parents=True, exist_ok=True)

    def get_profile(self) -> LocalProfile:
        return self.profiles.get()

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
            changes["photo_path"] = str(self._store_profile_photo(photo_source))
        return self.profiles.update(**changes)

    def remove_profile_photo(self) -> LocalProfile:
        profile = self.get_profile()
        if profile.photo_path:
            self._remove_internal_photo(Path(profile.photo_path))
        return self.profiles.update(photo_path=None)

    def _store_profile_photo(self, photo_source: Path) -> Path:
        source = validate_profile_photo(photo_source)
        profile_dir = self.profile_images_dir.resolve()
        if source.parent == profile_dir:
            return source

        suffix = source.suffix.lower() or ".png"
        target = self.profile_images_dir / f"profile-{uuid4().hex}{suffix}"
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
