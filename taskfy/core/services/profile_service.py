from __future__ import annotations

import shutil
from pathlib import Path

from taskfy.core.file_validation import (
    MAX_PROFILE_NAME_LENGTH,
    clean_limited_text,
    validate_profile_photo,
)
from taskfy.core.models.entities import LocalProfile
from taskfy.core.repositories.profile_repository import ProfileRepository


class ProfileService:
    def __init__(self, profiles: ProfileRepository, profile_images_dir: Path):
        self.profiles = profiles
        self.profile_images_dir = profile_images_dir
        self.profile_images_dir.mkdir(parents=True, exist_ok=True)

    def get_profile(self) -> LocalProfile:
        return self.profiles.get()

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
            changes["name"] = clean_name or "Usuário Taskfy"
        if theme_preference is not None:
            changes["theme_preference"] = theme_preference
        if privacy_mode is not None:
            changes["privacy_mode"] = privacy_mode
        if photo_source is not None:
            photo_source = validate_profile_photo(photo_source)
            target = self.profile_images_dir / f"profile{photo_source.suffix.lower() or '.png'}"
            shutil.copy2(photo_source, target)
            changes["photo_path"] = str(target)
        return self.profiles.update(**changes)
