"""The key with which a device signs what it does on the screen of another computer, when it has the full access.

The helper of the other computer (`packaging/acesso/TaskfyAcesso.cs`) checks the signature. Nothing in between, not even
the Taskfy of that computer, can make a click or a key of its own. There is one key for each computer.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import time

SECRET = "remote.full_key."
_SIZE = 32


def is_point(text: str) -> bool:
    """Whether it has the form of a public key: the two numbers of a point, 32 bytes each, in base64."""
    try:
        return len(base64.b64decode(text, validate=True)) == 2 * _SIZE
    except (binascii.Error, ValueError):
        return False


def number_of(point: str) -> str:
    """What the person compares between the two devices. The same rule is in `TaskfyAcesso.cs` and in `assinatura.js`."""
    value = int.from_bytes(hashlib.sha256(base64.b64decode(point)).digest()[:8], "big") % 10**12
    text = f"{value:012}"
    return " ".join(text[at : at + 3] for at in range(0, 12, 3))


class SigningKey:
    def __init__(self, settings, device_id: str):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        saved = settings.get_secret(SECRET + device_id)
        if saved:
            self._key = serialization.load_pem_private_key(saved.encode(), None)
        else:
            self._key = ec.generate_private_key(ec.SECP256R1())
            pem = self._key.private_bytes(
                serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            )
            settings.set_secret(SECRET + device_id, pem.decode())
        numbers = self._key.public_key().public_numbers()
        self.point = base64.b64encode(numbers.x.to_bytes(_SIZE, "big") + numbers.y.to_bytes(_SIZE, "big")).decode()
        self._count = 0

    def sign(self, challenge: str, text: str) -> dict:
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec, utils

        self._count = max(self._count + 1, time.time_ns() // 1_000_000)
        message = f"taskfy-acesso-1\n{challenge}\n{self._count}\n{text}".encode()
        r, s = utils.decode_dss_signature(self._key.sign(message, ec.ECDSA(hashes.SHA256())))
        sign = base64.b64encode(r.to_bytes(_SIZE, "big") + s.to_bytes(_SIZE, "big")).decode()
        return {"count": self._count, "text": text, "sign": sign}
