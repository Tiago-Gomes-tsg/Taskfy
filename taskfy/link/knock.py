"""Pairing without a code, for devices on the same network: one asks and the owner of the other allows.

The new device sends the hash of a random value, receives a random value of ours and only then shows its own.
Both screens show a number made of the two values and the two certificates. Somebody in the middle of the
connection has to choose before seeing the values of the others, so the numbers on the screens would differ.
"""

from __future__ import annotations

import hashlib
import ipaddress
import secrets
import threading
import time
from dataclasses import dataclass

from taskfy.link.errors import LinkError

VALID_SECONDS = 2 * 60
# A device that gave up stops asking for the answer.
SILENT_SECONDS = 10
# After a refusal, so that nobody insists until a click by mistake.
QUIET_SECONDS = 60
# Each request is a new number. Without a limit, someone in the middle would ask until two of them were the same, and
# any device of the network would keep opening the question on the screen.
COUNT_SECONDS = 5 * 60
MOST_ASKS = 20
MOST_ASKS_EACH = 6


def commitment(nonce: str) -> str:
    return hashlib.sha256(nonce.encode()).hexdigest()


def shared_number(
    server_cert: str, client_cert: str, client_id: str, client_nonce: str, server_nonce: str
) -> str:
    text = "|".join(
        ("taskfy-knock-1", server_cert, client_cert, client_id, client_nonce, server_nonce)
    )
    value = int(hashlib.sha256(text.encode()).hexdigest(), 16) % 1_000_000
    return f"{value:06}"


def is_near(address: str) -> bool:
    try:
        found = ipaddress.ip_address(address)
    except ValueError:
        return False
    return found.is_loopback or found.is_private


@dataclass
class Knock:
    ticket: str
    device_id: str
    certificate: str
    about: dict
    commitment: str
    nonce: str
    started: float
    heard: float
    number: str = ""
    allowed: bool = False

    def alive(self) -> bool:
        now = time.monotonic()
        return now - self.started < VALID_SECONDS and now - self.heard < SILENT_SECONDS


class Door:
    """Holds the one device that is asking to enter."""

    def __init__(self):
        self._knock: Knock | None = None
        self._refused = ""
        self._quiet_until = 0.0
        self._asked: list[tuple[float, str]] = []
        self._lock = threading.Lock()

    def begin(
        self, device_id: str, certificate: str, about: dict, promise: str, address: str = ""
    ) -> Knock:
        now = time.monotonic()
        with self._lock:
            if now < self._quiet_until:
                raise LinkError("O computador recusou há pouco. Espere um minuto ou use um código.", 429)
            if self._knock and self._knock.alive() and self._knock.device_id != device_id:
                raise LinkError("Outro aparelho está pedindo para entrar. Tente em instantes.", 429)
            self._asked = [item for item in self._asked if now - item[0] < COUNT_SECONDS]
            from_there = sum(known == address for _when, known in self._asked)
            if len(self._asked) >= MOST_ASKS or from_there >= MOST_ASKS_EACH:
                raise LinkError("Foram pedidos demais. Espere cinco minutos ou use um código.", 429)
            self._asked.append((now, address))
            self._knock = Knock(
                secrets.token_urlsafe(32), device_id, certificate, about, promise,
                secrets.token_hex(16), now, now,
            )  # fmt: skip
            self._refused = ""
            return self._knock

    def reveal(self, ticket: str, nonce: str, server_cert: str) -> Knock:
        with self._lock:
            knock = self._find(ticket)
            if knock.number or not secrets.compare_digest(
                commitment(nonce).encode(), knock.commitment.encode()
            ):
                self._knock = None
                raise LinkError("Pedido inválido.", 403)
            knock.number = shared_number(
                server_cert, knock.certificate, knock.device_id, nonce, knock.nonce
            )
            return knock

    def collect(self, ticket: str) -> Knock | None:
        """The request, once it was allowed. It works once."""
        with self._lock:
            knock = self._find(ticket)
            knock.heard = time.monotonic()
            if not knock.allowed:
                return None
            self._knock = None
            return knock

    def _find(self, ticket: str) -> Knock:
        given = ticket.encode()
        if self._refused and secrets.compare_digest(self._refused.encode(), given):
            raise LinkError("O pedido foi recusado no computador.", 403)
        knock = self._knock
        if not knock or not secrets.compare_digest(knock.ticket.encode(), given):
            raise LinkError("O pedido não vale mais. Tente de novo.", 410)
        if not knock.alive():
            self._knock = None
            raise LinkError("O pedido não vale mais. Tente de novo.", 410)
        return knock

    def waiting(self) -> Knock | None:
        """The device whose number can be shown to the owner."""
        with self._lock:
            knock = self._knock
            return knock if knock and knock.number and not knock.allowed and knock.alive() else None

    def answer(self, ticket: str, allowed: bool) -> bool:
        with self._lock:
            knock = self._knock
            if not allowed:  # Also for a request that a newer one replaced: the person said no to the device.
                self._quiet_until = time.monotonic() + QUIET_SECONDS
                if knock and not knock.allowed:
                    self._knock, self._refused = None, knock.ticket
                return bool(knock and knock.ticket == ticket)
            if not knock or knock.ticket != ticket or not knock.number or not knock.alive():
                return False
            knock.allowed = True
            self._asked.clear()
            return True

    def close(self) -> None:
        with self._lock:
            self._knock = None
