from __future__ import annotations

import json

from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso

KEPT = 200


class SecurityRepository(BaseRepository):
    """The scans that were made, with what was declared about each target."""

    def add(self, kind: str, target: str, basis: str, note: str, result: object) -> None:
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO security_scans (kind, target, basis, note, result, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (kind, target, basis, note, json.dumps(result, ensure_ascii=False), utc_now_iso()),
            )
            connection.execute(
                "DELETE FROM security_scans WHERE id NOT IN (SELECT id FROM security_scans ORDER BY id DESC LIMIT ?)",
                (KEPT,),
            )

    def recent(self, limit: int = 30) -> list[dict]:
        with self.scope() as connection:
            rows = connection.execute("SELECT * FROM security_scans ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(row), "result": json.loads(row["result"])} for row in rows]

    def latest(self, kind: str, target: str) -> dict | None:
        with self.scope() as connection:
            row = connection.execute(
                "SELECT * FROM security_scans WHERE kind = ? AND target = ? ORDER BY id DESC LIMIT 1", (kind, target)
            ).fetchone()
        return {**dict(row), "result": json.loads(row["result"])} if row else None

    def steps(self, kind: str) -> set[str]:
        with self.scope() as connection:
            rows = connection.execute(
                "SELECT key FROM study_steps WHERE done = 1 AND key LIKE ?", (f"{kind}:%",)
            ).fetchall()
        return {row["key"].partition(":")[2] for row in rows}

    def set_steps(self, kind: str, keys: set[str], done: bool = True) -> None:
        """A step that is undone stays, so that the other devices undo it too."""
        with self.scope() as connection:
            connection.executemany(
                "INSERT INTO study_steps (key, done, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET done = excluded.done, updated_at = excluded.updated_at",
                [(f"{kind}:{key}", int(done), utc_now_iso()) for key in sorted(keys)],
            )

    def clear(self) -> None:
        with self.scope() as connection:
            connection.execute("DELETE FROM security_scans")
