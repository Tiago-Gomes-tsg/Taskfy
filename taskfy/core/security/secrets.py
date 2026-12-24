from __future__ import annotations

import base64
import os
from contextlib import suppress
from pathlib import Path

from taskfy.core.errors import SecretStorageError


class SecretStore:
    """Store secrets in encrypted local files, with optional keyring support."""

    SERVICE = "Taskfy"

    def __init__(self, secrets_dir: Path):
        self.secrets_dir = secrets_dir
        self.secrets_dir.mkdir(parents=True, exist_ok=True)

    def set_secret(self, name: str, value: str) -> None:
        self._set_file_secret(name, value)
        if self._use_keyring() and self._set_keyring(name, value):
            self._delete_file_secret(name)

    def get_secret(self, name: str) -> str | None:
        file_value = self._get_file_secret(name)
        if file_value:
            return file_value
        if self._use_keyring():
            return self._get_keyring(name)
        return None

    def delete_secret(self, name: str) -> None:
        if self._use_keyring():
            try:
                import keyring

                keyring.delete_password(self.SERVICE, name)
            except Exception:
                pass
        self._delete_file_secret(name)

    def _use_keyring(self) -> bool:
        return os.getenv("TASKFY_USE_KEYRING", "").lower() in {"1", "true", "yes", "on"}

    def _set_keyring(self, name: str, value: str) -> bool:
        try:
            import keyring

            keyring.set_password(self.SERVICE, name, value)
            return True
        except Exception:
            return False

    def _get_keyring(self, name: str) -> str | None:
        try:
            import keyring

            return keyring.get_password(self.SERVICE, name)
        except Exception:
            return None

    def _fernet(self):
        try:
            from cryptography.fernet import Fernet
        except Exception as exc:
            raise SecretStorageError(
                "Instale cryptography ou configure keyring para salvar dados sensíveis com segurança."
            ) from exc

        key_path = self.secrets_dir / "taskfy_secret.key"
        if key_path.exists():
            key = key_path.read_bytes()
        else:
            key = Fernet.generate_key()
            key_path.write_bytes(key)
            with suppress(OSError):
                os.chmod(key_path, 0o600)
        return Fernet(key)

    def _secret_path(self, name: str) -> Path:
        safe = base64.urlsafe_b64encode(name.encode("utf-8")).decode("ascii")
        return self.secrets_dir / f"{safe}.secret"

    def _set_file_secret(self, name: str, value: str) -> None:
        encrypted = self._fernet().encrypt(value.encode("utf-8"))
        path = self._secret_path(name)
        path.write_bytes(encrypted)
        with suppress(OSError):
            os.chmod(path, 0o600)

    def _get_file_secret(self, name: str) -> str | None:
        path = self._secret_path(name)
        if not path.exists():
            return None
        return self._fernet().decrypt(path.read_bytes()).decode("utf-8")

    def _delete_file_secret(self, name: str) -> None:
        path = self._secret_path(name)
        if path.exists():
            path.unlink()
