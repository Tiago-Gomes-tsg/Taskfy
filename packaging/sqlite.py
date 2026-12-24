"""The SQLite that goes inside the program.

Python for Windows still brings 3.50.4, which can in rare cases damage a database in WAL mode, the mode Taskfy uses:
https://sqlite.org/wal.html#walresetbug
"""

import hashlib
import io
import urllib.request
import zipfile
from pathlib import Path

VERSION = "3.55.0"
URL = "https://sqlite.org/2026/sqlite-dll-win-x64-3550000.zip"
SHA3 = "5f7a30b2c16df8173222e9f2d32713ee894c0b8bc71e378d5880043ed3820a14"


def library(folder: Path) -> Path:
    """The path of the official sqlite3.dll. It is downloaded once, and only the expected file is accepted."""
    kept = folder / URL.rsplit("/", 1)[1]
    data = kept.read_bytes() if kept.is_file() else b""
    if hashlib.sha3_256(data).hexdigest() != SHA3:
        with urllib.request.urlopen(URL, timeout=60) as reply:
            data = reply.read(10_000_000)
        if hashlib.sha3_256(data).hexdigest() != SHA3:
            raise RuntimeError("The SQLite download is not the expected file.")
        folder.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(data)
    target = folder / "sqlite3.dll"
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        found = package.read("sqlite3.dll")
    if not target.is_file() or target.read_bytes() != found:
        target.write_bytes(found)
    return target
