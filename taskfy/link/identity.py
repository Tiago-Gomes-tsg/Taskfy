from __future__ import annotations

import hashlib
import json
import socket
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from taskfy.core.security.secrets import SecretStore

SECRET_NAME = "link.identity"


@dataclass(frozen=True)
class Identity:
    """Who this device is. It never goes into a backup, so a restored copy is another device."""

    device_id: str
    fingerprint: str
    cert_path: Path
    key_path: Path


def fingerprint_of(der: bytes) -> str:
    return hashlib.sha256(der).hexdigest()


def default_name() -> str:
    return socket.gethostname() or "Computador"


def load_identity(secrets_dir: Path, secrets: SecretStore) -> Identity:
    cert_path = secrets_dir / "link-cert.pem"
    key_path = secrets_dir / "link-key.pem"
    raw = secrets.get_secret(SECRET_NAME)
    if raw and cert_path.exists() and key_path.exists():
        data = json.loads(raw)
        return Identity(data["device_id"], data["fingerprint"], cert_path, key_path)

    device_id = uuid.uuid4().hex
    fingerprint = _create_certificate(device_id, cert_path, key_path)
    secrets.set_secret(
        SECRET_NAME, json.dumps({"device_id": device_id, "fingerprint": fingerprint})
    )
    return Identity(device_id, fingerprint, cert_path, key_path)


def _create_certificate(device_id: str, cert_path: Path, key_path: Path) -> str:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"taskfy-{device_id[:12]}")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        # Devices compare the fingerprint, not the dates, but a wrong clock must not break TLS.
        .not_valid_before(now - timedelta(days=365))
        .not_valid_after(now + timedelta(days=365 * 30))
        .sign(key, hashes.SHA256())
    )
    key_path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return fingerprint_of(cert.public_bytes(serialization.Encoding.DER))
