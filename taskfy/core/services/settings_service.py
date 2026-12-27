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

    def get_int(self, key: str, default: int) -> int:
        return self.settings.get_int(key, default)

    def set_bool(self, key: str, value: bool) -> None:
        self.settings.set(key, "true" if value else "false")

    def set_secret(self, name: str, value: str) -> None:
        self.secrets.set_secret(name, value)

    def get_secret(self, name: str) -> str | None:
        return self.secrets.get_secret(name)

    def set_secret_of(self, name: str, address: str, value: str) -> None:
        """Keep a password together with the only address that may receive it."""
        self.set_secret(name, f"{address}\n{value}")

    def get_secret_of(self, name: str, address: str) -> str:
        """Empty when what is kept belongs to another address. What older versions kept has no address in it."""
        owner, mark, value = (self.get_secret(name) or "").partition("\n")
        if not mark:
            return owner
        return value if owner == address else ""

    def delete_secret(self, name: str) -> None:
        self.secrets.delete_secret(name)
