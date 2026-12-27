from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
import zlib
from contextlib import closing
from pathlib import Path, PurePosixPath, PureWindowsPath

from taskfy.app.config import AppConfig
from taskfy.core.backup import address_keys, intake
from taskfy.core.database.connection import close_connections, connection_scope
from taskfy.core.errors import ValidationError
from taskfy.core.file_validation import is_far
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.backup_repository import BackupRepository
from taskfy.core.shared_notes import SharedNotes
from taskfy.core.time_utils import local_now, local_today, utc_now_iso

DATABASE_ENTRY = "database/taskfy.sqlite3"
# Folders of the data directory that go into a backup, by their name inside the zip.
FOLDERS = ("attachments", "profile", "books", "music", "flashcards")
NOTES = "notes"  # The notes and their pictures, from the folder that the person chose.
DAILY_PREFIX = "diario-"
SAFETY_PREFIX = "antes-de-restaurar-"
UPDATE_PREFIX = "antes-de-melhorar-"
MOST_ENTRIES = 200_000


class BackupService:
    DAILY_COPIES = 7
    SAFETY_COPIES = 3
    UPDATE_COPIES = 5

    def __init__(self, config: AppConfig, backups: BackupRepository, activity: ActivityRepository, notes: SharedNotes | None = None):
        self.notes = notes
        self.config = config
        self.backups = backups
        self.activity = activity
        self.automatic_dir = config.backups_dir / "automaticos"

    def create_local_backup(self, target_dir: Path | None = None) -> Path:
        target_dir = target_dir or self.config.backups_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        backup_path = target_dir / f"taskfy-backup-{self._timestamp()}.zip"
        manifest = {
            "created_at": utc_now_iso(),
            "app": "Taskfy",
            "contains": ["database", *FOLDERS, NOTES, "exportable_settings"],
            "excludes": ["tokens", "api_keys", "logs", "secret_key"],
        }

        try:
            with (
                tempfile.TemporaryDirectory(prefix="taskfy-backup-") as temp,
                zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as archive,
            ):
                snapshot = Path(temp) / "taskfy.sqlite3"
                self._snapshot(snapshot)
                address_keys.take_out(snapshot)
                archive.write(snapshot, DATABASE_ENTRY)
                for name in FOLDERS:
                    self._write_tree(archive, self._folder(name), name)
                for path, content in self.notes.export() if self.notes else ():
                    if isinstance(content, str):
                        archive.writestr(f"{NOTES}/{path}", content)
                    else:
                        archive.write(content, f"{NOTES}/{path}")
                archive.writestr("manifest.json", json.dumps(manifest, indent=2))
        except BaseException:
            # A half-written zip looks like a good backup, so never leave one behind.
            backup_path.unlink(missing_ok=True)
            raise

        self.backups.create(
            str(backup_path),
            "local",
            backup_path.stat().st_size,
            self.checksum(backup_path),
            "ok",
            "Backup local criado.",
        )
        self.activity.record("backup_created", "backup", details=str(backup_path))
        return backup_path

    def create_daily_copy(self) -> Path | None:
        """Copy the database once a day. Returns None when today's copy already exists."""
        target = self.automatic_dir / f"{DAILY_PREFIX}{local_today().isoformat()}.sqlite3"
        if target.exists():
            return None
        self._snapshot(target)
        self._keep_newest(DAILY_PREFIX, self.DAILY_COPIES)
        return target

    def create_update_copy(self) -> Path:
        """Copy the database before Taskfy changes its own version."""
        target = self.automatic_dir / f"{UPDATE_PREFIX}{self._timestamp()}.sqlite3"
        self._snapshot(target)
        self._keep_newest(UPDATE_PREFIX, self.UPDATE_COPIES)
        return target

    def list_automatic_copies(self) -> list[Path]:
        return sorted(
            self.automatic_dir.glob("*.sqlite3"), key=lambda path: path.stat().st_mtime, reverse=True
        )

    def restore_backup(self, backup_file: Path) -> Path:
        """Replace the current data with a backup (.zip) or an automatic copy (.sqlite3).

        The current database is copied first, and the path of that copy is returned.
        Files that exist now and are not in the backup are kept.
        """
        if not backup_file.is_file():
            raise ValidationError("Arquivo de backup não encontrado.")
        with tempfile.TemporaryDirectory(prefix="taskfy-restore-") as temp:
            root = Path(temp)
            database = self._unpack(backup_file, root)
            self._check_database(database)
            # Everything that can fail happens before the data of now is touched.
            fresh = root / "novo.sqlite3"
            try:
                intake.copy_rows(database, fresh)
                intake.keep_ours(fresh, self.config.db_path)
                address_keys.put_back(fresh, [self.config.db_path, *self.list_automatic_copies()])
            except (sqlite3.Error, ValueError, TypeError) as exc:
                raise ValidationError("O banco de dados deste backup está danificado.") from exc

            history = self.backups.list_recent(limit=1000)
            safety_copy = self.automatic_dir / f"{SAFETY_PREFIX}{self._timestamp()}.sqlite3"
            self._snapshot(safety_copy)
            for name in FOLDERS:
                if (root / name).is_dir():
                    shutil.copytree(root / name, self._folder(name), dirs_exist_ok=True)
            self._relocate_paths(fresh)
            close_connections(fresh)
            with (
                closing(sqlite3.connect(fresh)) as source,
                closing(sqlite3.connect(self.config.db_path)) as live,
            ):
                source.backup(live)
            if self.notes and (root / NOTES).is_dir():
                self.notes.bring_back(root / NOTES, self.config.data_dir / "notas")

        self.backups.add_missing(history)
        self._keep_newest(SAFETY_PREFIX, self.SAFETY_COPIES)
        self.activity.record("backup_restored", "backup", details=str(backup_file))
        return safety_copy

    def list_history(self):
        return self.backups.list_recent()

    def checksum(self, path: Path) -> str:
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()

    def _timestamp(self) -> str:
        return f"{local_now():%Y-%m-%d_%H-%M-%S-%f}"

    def _folder(self, name: str) -> Path:
        return {
            "attachments": self.config.attachments_dir,
            "profile": self.config.profile_images_dir,
            "books": self.config.books_dir,
            "music": self.config.music_dir,
            "flashcards": self.config.flashcards_dir,
        }[name]

    def _snapshot(self, target: Path) -> None:
        """Copy the live database, including what is still only in its write-ahead log."""
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_suffix(".parcial")
        partial.unlink(missing_ok=True)
        with (
            closing(sqlite3.connect(self.config.db_path)) as live,
            closing(sqlite3.connect(partial)) as copy,
        ):
            live.backup(copy)
            copy.execute("PRAGMA journal_mode = DELETE")
        partial.replace(target)

    def _keep_newest(self, prefix: str, count: int) -> None:
        for old in sorted(self.automatic_dir.glob(f"{prefix}*.sqlite3"), reverse=True)[count:]:
            old.unlink(missing_ok=True)

    def _unpack(self, backup_file: Path, root: Path) -> Path:
        database = root / "database" / "taskfy.sqlite3"
        if backup_file.suffix.lower() == ".sqlite3":
            database.parent.mkdir()
            shutil.copyfile(backup_file, database)
            return database
        try:
            with zipfile.ZipFile(backup_file) as archive:
                if DATABASE_ENTRY not in archive.namelist():
                    raise ValidationError("Este arquivo não é um backup do Taskfy.")
                wanted = [
                    name
                    for name in archive.namelist()
                    if name == DATABASE_ENTRY or PurePosixPath(name).parts[:1] in [(f,) for f in (*FOLDERS, NOTES)]
                ]
                size = sum(archive.getinfo(name).file_size for name in wanted)
                # Once here and once in the folder of the data.
                if len(wanted) > MOST_ENTRIES or size * 2 > shutil.disk_usage(root).free:
                    raise ValidationError("Este backup não cabe no espaço livre deste computador.")
                archive.extractall(root, members=wanted)
        except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError, zlib.error) as exc:
            raise ValidationError("Não foi possível ler este arquivo de backup.") from exc
        return database

    def _check_database(self, path: Path) -> None:
        try:
            with closing(sqlite3.connect(path)) as connection:
                healthy = connection.execute("PRAGMA quick_check").fetchone()[0] == "ok"
                connection.execute("SELECT id, title, status FROM tasks LIMIT 1").fetchone()
        except sqlite3.DatabaseError as exc:
            raise ValidationError("O banco de dados deste backup está danificado.") from exc
        if not healthy:
            raise ValidationError("O banco de dados deste backup está danificado.")

    def _relocate_paths(self, database: Path) -> None:
        """Point stored paths at this data folder, for a backup made on another computer or user.

        Any other path only stays when this computer already had it. The file could name a program, or another computer.
        """
        columns = (
            ("tasks", "image_path"), ("local_profile", "photo_path"), ("books", "file_path"),
            ("task_attachments", "file_path"),
        )  # fmt: skip
        with connection_scope(self.config.db_path) as now:
            known = {
                str(row[0])
                for table, column in (*columns, ("anime_series", "url"))
                for row in now.execute(f"SELECT {column} FROM {table} WHERE {column} IS NOT NULL")
            }
            row = now.execute("SELECT value FROM app_settings WHERE key = 'audio.playlist'").fetchone()
            songs = _read_list(row["value"]) if row else []
        with connection_scope(database) as connection:
            for table, column in columns:
                rows = connection.execute(
                    f"SELECT id, {column} AS path FROM {table} WHERE {column} IS NOT NULL"
                ).fetchall()
                for row in rows:
                    stored = str(row["path"])
                    moved = self._relocated(stored)
                    if not moved:
                        online = table == "books" and stored.startswith(("https://", "http://"))
                        moved = stored if online or stored in known else intake.bare_name(stored)
                    if moved != row["path"]:
                        connection.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (moved, row["id"]))
            for row in connection.execute("SELECT id, url FROM anime_series WHERE kind = 'folder'").fetchall():
                if is_far(str(row["url"])) and row["url"] not in known:
                    connection.execute(
                        "UPDATE anime_series SET url = ? WHERE id = ?",
                        (f"{intake.bare_name(str(row['url']))} ({row['id']})", row["id"]),
                    )
            row = connection.execute(
                "SELECT value FROM app_settings WHERE key = 'audio.playlist'"
            ).fetchone()
            if row:
                stored = _read_list(row["value"])
                playlist = [self._relocated(path) or (path if path in songs else "") for path in stored]
                playlist = [path for path in playlist if path]
                connection.execute(
                    "UPDATE app_settings SET value = ? WHERE key = 'audio.playlist'",
                    (json.dumps(playlist, ensure_ascii=False),),
                )

    def _relocated(self, stored: str) -> str:
        """Where the file is in the folders of Taskfy, or nothing."""
        parts = PureWindowsPath(stored).parts if "\\" in stored else PurePosixPath(stored).parts
        for index in range(len(parts) - 2, -1, -1):
            if parts[index] in FOLDERS:
                folder = self._folder(parts[index]).resolve()
                if any(part == ".." or ":" in part for part in parts[index + 1 :]):
                    continue
                candidate = folder.joinpath(*parts[index + 1 :]).resolve()
                if candidate.is_relative_to(folder) and candidate.is_file():
                    return str(candidate)
        return ""

    def _write_tree(self, archive: zipfile.ZipFile, root: Path, prefix: str) -> None:
        for path in root.rglob("*") if root.exists() else ():
            if path.is_file():
                archive.write(path, (Path(prefix) / path.relative_to(root)).as_posix())


def _read_list(text: str) -> list[str]:
    try:
        found = json.loads(text)
    except ValueError:
        return []
    return [str(item) for item in found] if isinstance(found, list) else []
