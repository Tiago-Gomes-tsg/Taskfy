from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
import unicodedata

from taskfy.core.errors import ValidationError
from taskfy.core.repositories.money_lock_repository import MoneyLockRepository

ROUNDS = 600_000
MOST_ROUNDS = 5_000_000  # What another device sends may not freeze this one.
SHORTEST, LONGEST = 4, 64
FREE_TRIES, WAIT = 5, 30  # Wrong ones in a row, and then seconds of wait for each other.
LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # Without the ones that look alike.
KEPT = re.compile(r"pbkdf2\$([1-9][0-9]{0,7})\$([0-9a-f]{32})\$([0-9a-f]{64})")
AI_REFUSED = (
    "Finanças está bloqueada com senha, e a IA não lê nem muda nada nela. "
    "Só a pessoa abre, na página Finanças. Não peça a senha."
)


class MoneyLock:
    """The optional password of Finanças. The same rules are in celular/src/bloqueio.js.

    Only hashes are kept, and they go to the other devices of the person. It closes the screens and the AI, and does not
    encrypt the database.
    """

    def __init__(self, kept: MoneyLockRepository):
        self.kept = kept
        self._opened = ""  # The hash that was in use when it was opened. A new password closes it again.
        self._wrong, self._until = 0, 0.0

    def on(self) -> bool:
        return bool(self.kept.get()[0])

    def is_open(self) -> bool:
        secret = self.kept.get()[0]
        return not secret or secret == self._opened

    def close(self) -> None:
        self._opened = ""

    def open(self, password: str) -> None:
        secret = self.kept.get()[0]
        if secret:
            self._check(_plain(password), secret, "Senha incorreta.")
            self._opened = secret

    def turn_on(self, password: str, again: str) -> str:
        """Returns the recovery code, that is shown only now."""
        if self.on():
            raise ValidationError("O bloqueio já está ligado.")
        return self._keep(password, again)

    def change(self, current: str, password: str, again: str) -> str:
        """Returns a new recovery code. The one from before stops working."""
        _check_new(password, again)
        self.open(current)
        return self._keep(password, again)

    def turn_off(self, current: str) -> None:
        self.open(current)
        self.kept.save("", "")

    def recover(self, code: str) -> None:
        """Turn it off with the code. Nothing of Finanças is erased."""
        recovery = self.kept.get()[1]
        self._check(_bare(code), recovery, "Este código não é o da senha atual.")
        self.kept.save("", "")

    def _keep(self, password: str, again: str) -> str:
        _check_new(password, again)
        code = "".join(secrets.choice(LETTERS) for _index in range(16))
        secret = _hash(_plain(password))
        self.kept.save(secret, _hash(code))
        self._opened = secret
        return "-".join(code[start : start + 4] for start in range(0, 16, 4))

    def _check(self, text: str, kept: str, problem: str) -> None:
        if (left := self._until - time.monotonic()) > 0:
            raise ValidationError(f"Muitas tentativas. Espere {int(left) + 1} segundos.")
        if not _same(text, kept):
            self._wrong += 1
            if self._wrong >= FREE_TRIES:
                self._until = time.monotonic() + WAIT
            raise ValidationError(problem)
        self._wrong = 0


def _plain(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def _bare(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", code.upper())


def _check_new(password: str, again: str) -> None:
    if not SHORTEST <= len(_plain(password)) <= LONGEST:
        raise ValidationError(f"Use uma senha de {SHORTEST} a {LONGEST} caracteres.")
    if password != again:
        raise ValidationError("As duas senhas não são iguais.")


def _hash(text: str, rounds: int = ROUNDS, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return f"pbkdf2${rounds}${salt.hex()}${hashlib.pbkdf2_hmac('sha256', text.encode(), salt, rounds).hex()}"


def _same(text: str, kept: str) -> bool:
    found = KEPT.fullmatch(kept)
    if not found or int(found[1]) > MOST_ROUNDS:
        return False
    return hmac.compare_digest(_hash(text, int(found[1]), bytes.fromhex(found[2])), kept)
