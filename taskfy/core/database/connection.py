from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from taskfy.core.database.schema import (
    DEFAULT_CATEGORIES,
    DEFAULT_PRIORITIES,
    DEFAULT_TEMPLATES,
    SCHEMA_SQL,
)
from taskfy.core.time_utils import utc_now_iso


def connect(db_path: Path) -> sqlite3.Connection:
    if str(db_path) != ":memory:":
        db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


@contextmanager
def connection_scope(db_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(db_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(db_path: Path) -> None:
    with connection_scope(db_path) as connection:
        connection.executescript(SCHEMA_SQL)
        _seed_defaults(connection)


def _seed_defaults(connection: sqlite3.Connection) -> None:
    now = utc_now_iso()
    profile_exists = connection.execute("SELECT 1 FROM local_profile WHERE id = 1").fetchone()
    if not profile_exists:
        connection.execute(
            """
            INSERT INTO local_profile (id, name, theme_preference, created_at, updated_at)
            VALUES (1, 'Usuário Taskfy', 'dark', ?, ?)
            """,
            (now, now),
        )

    category_count = connection.execute("SELECT COUNT(*) AS count FROM categories").fetchone()["count"]
    if category_count == 0:
        for position, (name, color, icon_name) in enumerate(DEFAULT_CATEGORIES):
            connection.execute(
                """
                INSERT INTO categories (name, color, icon_name, position, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, color, icon_name, position, now, now),
            )

    priority_count = connection.execute("SELECT COUNT(*) AS count FROM priorities").fetchone()["count"]
    if priority_count == 0:
        for position, (name, color, weight, description, icon_name) in enumerate(DEFAULT_PRIORITIES):
            connection.execute(
                """
                INSERT INTO priorities
                    (name, color, weight, description, icon_name, position, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (name, color, weight, description, icon_name, position, now, now),
            )

    template_count = connection.execute("SELECT COUNT(*) AS count FROM task_templates").fetchone()["count"]
    if template_count == 0:
        for name, title, description, estimated_minutes in DEFAULT_TEMPLATES:
            connection.execute(
                """
                INSERT INTO task_templates
                    (name, title, description, estimated_minutes, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (name, title, description, estimated_minutes, now, now),
            )
