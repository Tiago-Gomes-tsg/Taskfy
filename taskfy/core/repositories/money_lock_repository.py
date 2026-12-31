from __future__ import annotations

from taskfy.core.repositories.base import BaseRepository
from taskfy.core.time_utils import utc_now_iso


class MoneyLockRepository(BaseRepository):
    """The hashes of the password of Finanças and of its recovery code. Empty when there is no password."""

    def get(self) -> tuple[str, str]:
        with self.scope() as connection:
            row = connection.execute("SELECT secret, recovery FROM money_lock").fetchone()
        return tuple(row) if row else ("", "")

    def save(self, secret: str, recovery: str) -> None:
        now = utc_now_iso()
        with self.scope() as connection:
            connection.execute(
                "INSERT INTO money_lock (id, secret, recovery, created_at, updated_at) VALUES (1, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET secret = excluded.secret, recovery = excluded.recovery, "
                "updated_at = excluded.updated_at",
                (secret, recovery, now, now),
            )
