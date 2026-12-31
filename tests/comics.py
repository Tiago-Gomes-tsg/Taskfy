"""Small comics made by hand, because no free program writes RAR."""

import struct
import zlib
from pathlib import Path


def make_rar(path: Path, files: dict[str, bytes], *, locked: bool = False) -> Path:
    """A RAR 4 whose files are only stored."""
    parts = [b"Rar!\x1a\x07\x00", _block(0x73, 0, bytes(6))]
    for name, data in files.items():
        raw = name.encode("ascii")
        fields = struct.pack("<IIBIIBBHI", len(data), len(data), 2, zlib.crc32(data), 0x5A21_0000, 20, 0x30, len(raw), 0x20)
        parts += [_block(0x74, 0x8000 | (0x04 if locked else 0), fields + raw), data]
    path.write_bytes(b"".join([*parts, _block(0x7B, 0x4000, b"")]))
    return path


def _block(kind: int, flags: int, fields: bytes) -> bytes:
    head = struct.pack("<BHH", kind, flags, 7 + len(fields)) + fields
    return struct.pack("<H", zlib.crc32(head) & 0xFFFF) + head
