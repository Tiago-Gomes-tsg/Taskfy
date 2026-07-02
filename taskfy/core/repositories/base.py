from __future__ import annotations

from pathlib import Path

from taskfy.core.database.connection import connection_scope


class BaseRepository:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    def scope(self):
        return connection_scope(self.db_path)
