from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

-- Every synchronized item, also those this device cannot show, so that it can pass them on.
CREATE TABLE IF NOT EXISTS records (
    uid TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    data TEXT NOT NULL,
    version TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    seq INTEGER NOT NULL,
    pending INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_records_seq ON records(seq);
CREATE INDEX IF NOT EXISTS idx_records_pending ON records(pending);

-- Which row of the Taskfy database each record is, and how that row looked after the last sync.
CREATE TABLE IF NOT EXISTS local_rows (
    kind TEXT NOT NULL,
    local_id TEXT NOT NULL,
    uid TEXT NOT NULL UNIQUE,
    data TEXT NOT NULL,
    PRIMARY KEY (kind, local_id)
);

CREATE TABLE IF NOT EXISTS peers (
    device_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    addresses TEXT NOT NULL DEFAULT '[]',
    port INTEGER NOT NULL DEFAULT 0,
    paired_at TEXT NOT NULL,
    last_seen TEXT,
    epoch TEXT NOT NULL DEFAULT '',
    received_seq INTEGER NOT NULL DEFAULT 0,
    sent_seq INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS removed_devices (device_id TEXT PRIMARY KEY, removed_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS files (
    device_id TEXT NOT NULL,
    file_id TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    name TEXT NOT NULL,
    title TEXT NOT NULL,
    kind TEXT NOT NULL,
    folder TEXT NOT NULL DEFAULT '',
    size INTEGER NOT NULL,
    modified REAL NOT NULL,
    path TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (device_id, file_id)
);
CREATE INDEX IF NOT EXISTS idx_files_sha ON files(sha256);
"""


@dataclass(frozen=True)
class Peer:
    device_id: str
    name: str
    kind: str
    fingerprint: str
    addresses: list[str]
    port: int
    paired_at: str
    last_seen: str | None
    epoch: str
    received_seq: int
    sent_seq: int


class LinkStore:
    """Database of the connection. It is separate from the user's data and stays out of backups."""

    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        with self.scope() as db:
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO meta VALUES ('epoch', ?)", (uuid4().hex,))
            # What was deleted for good keeps no content.
            db.execute("UPDATE records SET data = '{}' WHERE deleted = 1 AND data != '{}'")

    @contextmanager
    def scope(self) -> Iterator[sqlite3.Connection]:
        with self.lock, closing(sqlite3.connect(self.path, timeout=15)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA journal_mode = WAL")
            with db:
                yield db

    def peers(self) -> list[Peer]:
        with self.scope() as db:
            return [
                _peer(row) for row in db.execute("SELECT * FROM peers ORDER BY paired_at, name")
            ]

    def peer(self, device_id: str) -> Peer | None:
        with self.scope() as db:
            row = db.execute("SELECT * FROM peers WHERE device_id = ?", (device_id,)).fetchone()
        return _peer(row) if row else None

    def save_peer(self, device_id: str, **values) -> None:
        """Create or change a paired device."""
        if "addresses" in values:
            values["addresses"] = json.dumps(values["addresses"])
        names = ", ".join(["device_id", *values])
        marks = ", ".join("?" * (len(values) + 1))
        updates = ", ".join(f"{name} = excluded.{name}" for name in values)
        with self.scope() as db:
            if db.execute("SELECT 1 FROM peers WHERE device_id = ?", (device_id,)).fetchone():
                sets = ", ".join(f"{name} = ?" for name in values)
                db.execute(
                    f"UPDATE peers SET {sets} WHERE device_id = ?", (*values.values(), device_id)
                )
            elif "fingerprint" in values:  # News of a device that has just been removed do not bring it back.
                db.execute(
                    f"INSERT INTO peers ({names}) VALUES ({marks}) "
                    f"ON CONFLICT(device_id) DO UPDATE SET {updates}",
                    (device_id, *values.values()),
                )

    def remove_peer(self, device_id: str, removed_at: str) -> None:
        with self.scope() as db:
            db.execute("DELETE FROM peers WHERE device_id = ?", (device_id,))
            db.execute("DELETE FROM files WHERE device_id = ?", (device_id,))
            db.execute(
                "INSERT OR REPLACE INTO removed_devices VALUES (?, ?)", (device_id, removed_at)
            )

    def brought(self) -> dict[str, str]:
        """Who brought each device to this computer. Empty is the person, here. One from before this was kept is absent."""
        with self.scope() as db:
            return json.loads(get_meta(db, "brought", "{}"))

    def set_brought(self, device_id: str, teller: str | None) -> None:
        """None forgets it."""
        with self.scope() as db:
            known = json.loads(get_meta(db, "brought", "{}"))
            known.pop(device_id, None)
            if teller is not None:
                known[device_id] = teller
            set_meta(db, "brought", json.dumps(known))

    def removed(self) -> dict[str, str]:
        with self.scope() as db:
            return dict(tuple(row) for row in db.execute("SELECT * FROM removed_devices"))

    def allow_again(self, device_id: str) -> None:
        with self.scope() as db:
            db.execute("DELETE FROM removed_devices WHERE device_id = ?", (device_id,))


def get_meta(db: sqlite3.Connection, key: str, default: str = "") -> str:
    row = db.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_meta(db: sqlite3.Connection, key: str, value: object) -> None:
    db.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, str(value)))


def _peer(row: sqlite3.Row) -> Peer:
    data = dict(row)
    data["addresses"] = json.loads(data["addresses"])
    return Peer(**data)
