"""Pairing with a one-time code.

Both sides prove that they know the code, and each proof includes the certificates that were seen.
Somebody in the middle of the connection would show another certificate, and the proofs would differ.
The code has 60 random bits, so it cannot be found by trying during the minutes it is valid.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from dataclasses import dataclass

from taskfy.link.errors import LinkError

ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
CODE_LENGTH = 12
VALID_SECONDS = 10 * 60
# The code has 60 bits, so even this many guesses are nothing. Fewer would let anyone in the network cancel it.
MAX_FAILURES = 50


def clean_code(text: str) -> str:
    return "".join(char for char in text.upper() if char in ALPHABET)


def show_code(code: str) -> str:
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


def proof(
    code: str, side: str, server_cert: str, client_cert: str, client_id: str, nonce: str
) -> str:
    text = "|".join(("taskfy-pair-1", side, server_cert, client_cert, client_id, nonce))
    return hmac.new(code.encode(), text.encode(), hashlib.sha256).hexdigest()


@dataclass
class _Offer:
    code: str
    expires: float
    failures: int = 0


class PairingDesk:
    """Holds the code that is on the screen. There is at most one, and it works once."""

    def __init__(self):
        self._offer: _Offer | None = None
        self._lock = threading.Lock()

    def open(self) -> str:
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        with self._lock:
            self._offer = _Offer(code, time.monotonic() + VALID_SECONDS)
        return code

    def close(self) -> None:
        with self._lock:
            self._offer = None

    def is_open(self) -> bool:
        with self._lock:
            return bool(self._offer and time.monotonic() < self._offer.expires)

    def accept(
        self, given: str, server_cert: str, client_cert: str, client_id: str, nonce: str
    ) -> str:
        """Check the proof of the other device and return ours. The code stops working."""
        with self._lock:
            offer = self._offer
            if not offer or time.monotonic() >= offer.expires:
                self._offer = None
                raise LinkError("Não há um código aberto. Gere um novo no outro aparelho.", 403)
            parts = (server_cert, client_cert, client_id, nonce)
            if not hmac.compare_digest(
                proof(offer.code, "client", *parts).encode(), given.encode()
            ):
                offer.failures += 1
                if offer.failures >= MAX_FAILURES:
                    self._offer = None
                raise LinkError("Código incorreto. Confira e tente de novo.", 403)
            self._offer = None
            return proof(offer.code, "server", *parts)
