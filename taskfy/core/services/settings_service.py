from __future__ import annotations

from taskfy.core.repositories.settings_repository import SettingsRepository
from taskfy.core.security.secrets import SecretStore


class SettingsService:
    def __init__(self, settings: SettingsRepository, secrets: SecretStore):
        self.settings = settings
        self.secrets = secrets

    def get(self, key: str, default: str | None = None) -> str | None:
        return self.settings.get(key, default)

    def set(self, key: str, value: str) -> None:
        self.settings.set(key, value)

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self.settings.get(key)
        if value is None:
            return default
        return value.lower() in {"1", "true", "yes", "on"}

    def set_bool(self, key: str, value: bool) -> None:
        self.settings.set(key, "true" if value else "false")

    def set_secret(self, name: str, value: str) -> None:
        self.secrets.set_secret(name, value)

    def get_secret(self, name: str) -> str | None:
        return self.secrets.get_secret(name)

    def delete_secret(self, name: str) -> None:
        self.secrets.delete_secret(name)
