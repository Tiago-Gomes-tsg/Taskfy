"""Finds, checks and unpacks the official Windows packages of the ArtCraft programs."""

from __future__ import annotations

import hashlib
import platform
import re
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path

from taskfy.core.errors import ValidationError
from taskfy.integrations.catalogs import client

GITHUB = "https://github.com/storytold"
SUMS_LIMIT = 1024 * 1024
MAX_UNPACKED = 4 * 1024**3


def latest(key: str) -> str:
    """The newest stable version. GitHub answers by redirecting to its page, so no API limit applies."""
    _page, address = client.get(f"{GITHUB}/{key}/releases/latest")
    match = re.search(r"/releases/tag/v(\d+(?:\.\d+)+)$", address)
    if not match:
        raise ValidationError("Não encontrei uma versão pronta deste programa.")
    return match.group(1)


def package_name(key: str, version: str) -> str:
    system = "arm64" if platform.machine().lower() in {"arm64", "aarch64"} else "x64"
    return f"{key}-{version}-windows-{system}-portable.zip"


def download(key: str, version: str, target: Path, progress: Callable[[int], object]) -> None:
    """Save the package, and accept it only when it matches the checksum its authors published."""
    name = package_name(key, version)
    base = f"{GITHUB}/{key}/releases/download/v{version}"
    listing, _address = client.get(f"{base}/SHA256SUMS.txt", limit=SUMS_LIMIT)
    expected = _checksum(listing.decode("utf-8", "replace"), name)
    client.download(f"{base}/{name}", target, progress=progress)
    with target.open("rb") as file:
        found = hashlib.file_digest(file, "sha256").hexdigest()
    if found != expected:
        raise ValidationError("O arquivo baixado não confere com o original. Nada foi instalado.")


def _checksum(listing: str, name: str) -> str:
    for line in listing.splitlines():
        digest, _space, file_name = line.strip().partition(" ")
        if file_name.strip().lstrip("*") == name and re.fullmatch(r"[0-9a-fA-F]{64}", digest):
            return digest.lower()
    raise ValidationError("Não encontrei a conferência de segurança deste programa. Nada foi instalado.")


def unpack(package: Path, folder: Path, key: str) -> None:
    """Unpack into `folder`, with the program itself at the top of it."""
    raw = folder.with_name(f"{folder.name}-zip")
    try:
        with zipfile.ZipFile(package) as archive:
            if sum(item.file_size for item in archive.infolist()) > MAX_UNPACKED:
                raise ValidationError("O pacote é grande demais.")
            archive.extractall(raw)  # drops absolute paths and ".."
        program = next(raw.rglob(f"{key}.exe"), None)
        if program is None:
            raise ValidationError("O pacote não tem o programa esperado.")
        # Without this file the program keeps its settings in the user's folder, where an update does not erase them.
        (program.parent / "portable.txt").unlink(missing_ok=True)
        program.parent.rename(folder)
    except zipfile.BadZipFile as exc:
        raise ValidationError("O pacote baixado está danificado. Tente de novo.") from exc
    finally:
        shutil.rmtree(raw, ignore_errors=True)
