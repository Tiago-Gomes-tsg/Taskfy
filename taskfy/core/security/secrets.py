from __future__ import annotations

import base64
import logging
import os
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path

from taskfy.core.errors import SecretStorageError
from taskfy.core.security import windows_lock

logger = logging.getLogger(__name__)


def write_private(path: Path, content: bytes) -> None:
    """Replace the file at once, so that a power cut never leaves half of a key."""
    fresh = path.with_name(f"{path.name}.{os.getpid()}.novo")
    fresh.unlink(missing_ok=True)
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600), "wb") as file:
        file.write(content)
        file.flush()
        os.fsync(file.fileno())
    fresh.replace(path)


def only_mine(path: Path) -> None:
    """In Linux and macOS a folder is open to the other users of the computer. In Windows the profile already is not."""
    if os.name == "posix":
        with suppress(OSError):
            os.chmod(path, 0o700 if path.is_dir() else 0o600)


def free_name(path: Path) -> Path:
    found, number = path, 2
    while found.exists():
        found = path.with_name(f"{path.name}-{number}")
        number += 1
    return found


class SecretStore:
    """Store secrets in encrypted local files, with optional keyring support."""

    SERVICE = "Taskfy"

    def __init__(self, secrets_dir: Path):
        self.secrets_dir = secrets_dir
        self.secrets_dir.mkdir(parents=True, exist_ok=True)
        only_mine(self.secrets_dir)
        self._cipher = None

    def set_secret(self, name: str, value: str) -> None:
        self._set_file_secret(name, value)
        if self._use_keyring() and self._set_keyring(name, value):
            # So that it is also deleted from there when the variable is not set any more.
            self._keyring_mark(name).touch()
            self._delete_file_secret(name)

    def get_secret(self, name: str) -> str | None:
        file_value = self._get_file_secret(name)
        if file_value:
            return file_value
        if self._use_keyring():
            return self._get_keyring(name)
        return None

    def delete_secret(self, name: str) -> None:
        self._delete_file_secret(name)
        mark = self._keyring_mark(name)
        if self._use_keyring() or mark.exists():
            try:
                import keyring
                from keyring.errors import PasswordDeleteError

                with suppress(PasswordDeleteError):
                    keyring.delete_password(self.SERVICE, name)
                kept = keyring.get_password(self.SERVICE, name)
            except Exception as exc:
                raise SecretStorageError("Não consegui apagar esta senha do cofre do sistema.") from exc
            if kept:
                raise SecretStorageError("O cofre do sistema não deixou apagar esta senha.")
            mark.unlink(missing_ok=True)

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

        if self._cipher is None:
            self._cipher = Fernet(self._key(Fernet.generate_key))
        return self._cipher

    def _key(self, new: Callable[[], bytes]) -> bytes:
        """The key of every other file here. It is locked to this Windows user, so a copy of the folder opens nothing."""
        path = self.secrets_dir / "taskfy_secret.key"
        if path.exists():
            kept = path.read_text("ascii").strip()
            try:
                key, *older = windows_lock.unlock(kept).encode().split()
            except SecretStorageError:
                # Data of another computer or user. The file stays aside, in case it goes back there.
                logger.warning("As senhas guardadas são de outro usuário do Windows e não abrem aqui.")
                path.replace(free_name(path.with_name("taskfy_secret.key.outro-usuario")))
            else:
                if windows_lock.lock_needed(kept):
                    key, older = new(), [key]
                    self._keep_key(path, b" ".join([key, *older]))
                if older:
                    self._change_key(key, older)
                    self._keep_key(path, key)
                return key
        key = new()
        self._keep_key(path, key)
        return key

    def _change_key(self, key: bytes, older: list[bytes]) -> None:
        """Both keys are kept until the last file is ready, so a power cut in the middle loses nothing."""
        from cryptography.fernet import Fernet, InvalidToken, MultiFernet

        both = MultiFernet([Fernet(item) for item in (key, *older)])
        for path in self.secrets_dir.glob("*.secret"):
            with suppress(InvalidToken):  # Written with the key of another computer.
                write_private(path, both.rotate(path.read_bytes()))

    @staticmethod
    def _keep_key(path: Path, key: bytes) -> None:
        locked = windows_lock.lock(key.decode())
        if windows_lock.unlock(locked).encode() != key:
            raise SecretStorageError("O Windows não conseguiu proteger a chave das senhas.")
        write_private(path, locked.encode("ascii"))

    def _secret_path(self, name: str) -> Path:
        safe = base64.urlsafe_b64encode(name.encode("utf-8")).decode("ascii")
        return self.secrets_dir / f"{safe}.secret"

    def _keyring_mark(self, name: str) -> Path:
        return self._secret_path(name).with_suffix(".cofre")

    def _set_file_secret(self, name: str, value: str) -> None:
        encrypted = self._fernet().encrypt(value.encode("utf-8"))
        write_private(self._secret_path(name), encrypted)

    def _get_file_secret(self, name: str) -> str | None:
        path = self._secret_path(name)
        if not path.exists():
            return None
        from cryptography.fernet import InvalidToken

        try:
            return self._fernet().decrypt(path.read_bytes()).decode("utf-8")
        except InvalidToken:
            return None  # Written with the key of another computer or user.

    def _delete_file_secret(self, name: str) -> None:
        path = self._secret_path(name)
        if path.exists():
            path.unlink()
