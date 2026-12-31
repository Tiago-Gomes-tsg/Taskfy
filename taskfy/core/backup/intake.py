"""What comes in from a backup file, which may have been made by someone else.

Only the rows of the tables that Taskfy has are taken, into a database made here. A trigger or a view of the file never
comes along. What decides who may use this computer, which programs open and where passwords go stays as it is here.
"""

from __future__ import annotations

import re
import sqlite3
from contextlib import closing
from pathlib import Path, PureWindowsPath

from taskfy.core.database.connection import close_connections, connection_scope, initialize_database

# Settings of this computer, and not of the person. The end of a name with a dot is any setting that begins with it.
OF_THIS_COMPUTER = (
    "security.openhack_path", "home.address", "obs.port", "phone.clip", "remote.share", "google.free",
    "google.client_secret_path", "agent.remote", "agent.vault", "agent.claude_ready", "agent.trusted", "agent.hermes.", "agent.offer.", "agent.local.",
    "notes.",
    "accounts.", "control.", "privacy.", "runtime.start_with_windows", "link.name", "link.folders", "link.enabled", "link.port",
)  # fmt: skip
FTS = "notebook_passages"
_NEVER = ("backup_history", "google_account", "google_sync_state")  # They tell what this computer did.


def is_of_this_computer(key: str) -> bool:
    return any(key.startswith(name) if name.endswith(".") else key == name for name in OF_THIS_COMPUTER)


def bare_name(path: str) -> str:
    return PureWindowsPath(path.replace("/", "\\")).name or "arquivo"


def copy_rows(source: Path, fresh: Path) -> None:
    """Create `fresh` and put there what `source` has. Raises sqlite3.Error when it cannot be read."""
    initialize_database(fresh, seed_sample_data=False)
    close_connections(fresh)
    with closing(sqlite3.connect(fresh)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA foreign_keys = OFF")
        ours = [
            name
            for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
            if not name.startswith(("sqlite_", f"{FTS}_"))
        ]
        db.execute("ATTACH ? AS old", (str(source),))
        theirs = dict(db.execute("SELECT name, sql FROM old.sqlite_master WHERE type = 'table'"))
        with db:
            for table in ours:
                db.execute(f"DELETE FROM main.{table}")
                kind = r"CREATE VIRTUAL TABLE.*USING\s+fts5\b" if table == FTS else r"CREATE TABLE\b"
                if table in _NEVER or not re.match(kind, theirs.get(table) or "", re.IGNORECASE | re.DOTALL):
                    continue
                known = {row[1] for row in db.execute(f"PRAGMA old.table_info({table})")}
                columns = [row[1] for row in db.execute(f"PRAGMA main.table_info({table})") if row[1] in known]
                if table == FTS:
                    columns.insert(0, "rowid")
                names = ", ".join(columns)
                db.execute(f"INSERT OR IGNORE INTO main.{table} ({names}) SELECT {names} FROM old.{table}")
            # The number of a deleted row is not given again.
            if "sqlite_sequence" in theirs:
                db.execute("DELETE FROM main.sqlite_sequence")
                db.executemany(
                    "INSERT INTO main.sqlite_sequence (name, seq) VALUES (?, ?)",
                    [
                        (name, seq)
                        for name, seq in db.execute("SELECT name, seq FROM old.sqlite_sequence").fetchall()
                        if name in ours and isinstance(seq, int)
                    ],
                )
            for table, rowid, *_ in db.execute("PRAGMA main.foreign_key_check").fetchall():
                db.execute(f"DELETE FROM main.{table} WHERE rowid = ?", (rowid,))
        db.execute("DETACH old")
    initialize_database(fresh, seed_sample_data=False)
    close_connections(fresh)


def keep_ours(fresh: Path, live: Path) -> None:
    """What stays as it is in this computer, whatever the file says."""
    with connection_scope(live) as now:
        settings = [tuple(row) for row in now.execute("SELECT key, value, updated_at FROM app_settings")]
        account = [tuple(row) for row in now.execute("SELECT * FROM google_account")]
        folders = {tuple(row) for row in now.execute("SELECT name, folder FROM agent_projects")}
        # What was written in the notes is in the files of the backup, and this table tells what this computer has.
        columns = [row["name"] for row in now.execute("PRAGMA table_info(notes)")]
        notes = [tuple(row[name] for name in columns) for row in now.execute("SELECT * FROM notes")]
        lock = now.execute("SELECT * FROM money_lock WHERE secret != ''").fetchall()
        threads = {tuple(row) for row in now.execute("SELECT engine, session_id, mode FROM agent_threads")}
    with connection_scope(fresh) as db:
        for row in db.execute("SELECT key FROM app_settings").fetchall():
            if is_of_this_computer(str(row["key"])):
                db.execute("DELETE FROM app_settings WHERE key = ?", (row["key"],))
        db.executemany(
            "INSERT OR REPLACE INTO app_settings (key, value, updated_at) VALUES (?, ?, ?)",
            [row for row in settings if is_of_this_computer(row[0])],
        )
        # An older backup does not take away the password of Finanças.
        for row in lock:
            db.execute("INSERT OR REPLACE INTO money_lock VALUES (?, ?, ?, ?, ?)", tuple(row))
        db.execute("DELETE FROM notes")
        db.executemany(f"INSERT INTO notes ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", notes)
        db.executemany(f"INSERT INTO google_account VALUES ({', '.join('?' * 7)})", account)
        for row in db.execute("SELECT id, name, folder FROM agent_projects").fetchall():
            if (row["name"], row["folder"]) not in folders:
                db.execute("UPDATE agent_projects SET folder = '' WHERE id = ?", (row["id"],))
        for row in db.execute("SELECT id, engine, session_id, mode FROM agent_threads").fetchall():
            if (row["engine"], row["session_id"], row["mode"]) not in threads:
                db.execute("UPDATE agent_threads SET session_id = '', mode = 'ask' WHERE id = ?", (row["id"],))
    close_connections(fresh)
