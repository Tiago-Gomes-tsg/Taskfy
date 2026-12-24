from __future__ import annotations

import hashlib
import json
import shutil
import sqlite3
import tempfile
import zipfile
from contextlib import closing
from pathlib import Path, PurePosixPath, PureWindowsPath

from taskfy.app.config import AppConfig
from taskfy.core.database.connection import connection_scope, initialize_database
from taskfy.core.errors import ValidationError
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.backup_repository import BackupRepository
from taskfy.core.time_utils import local_now, local_today, utc_now_iso

DATABASE_ENTRY = "database/taskfy.sqlite3"
# Folders of the data directory that go into a backup, by their name inside the zip.
FOLDERS = ("attachments", "profile", "books", "music", "flashcards")
DAILY_PREFIX = "diario-"
SAFETY_PREFIX = "antes-de-restaurar-"
UPDATE_PREFIX = "antes-de-melhorar-"


class BackupService:
    DAILY_COPIES = 7
    SAFETY_COPIES = 3
    UPDATE_COPIES = 5

    def __init__(self, config: AppConfig, backups: BackupRepository, activity: ActivityRepository):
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
            "contains": ["database", *FOLDERS, "exportable_settings"],
            "excludes": ["tokens", "api_keys", "logs", "secret_key"],
        }

        try:
            with (
                tempfile.TemporaryDirectory(prefix="taskfy-backup-") as temp,
                zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as archive,
            ):
                snapshot = Path(temp) / "taskfy.sqlite3"
                self._snapshot(snapshot)
                archive.write(snapshot, DATABASE_ENTRY)
                for name in FOLDERS:
                    self._write_tree(archive, self._folder(name), name)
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

            history = self.backups.list_recent(limit=1000)
            safety_copy = self.automatic_dir / f"{SAFETY_PREFIX}{self._timestamp()}.sqlite3"
            self._snapshot(safety_copy)
            for name in FOLDERS:
                if (root / name).is_dir():
                    shutil.copytree(root / name, self._folder(name), dirs_exist_ok=True)
            with (
                closing(sqlite3.connect(database)) as source,
                closing(sqlite3.connect(self.config.db_path)) as live,
            ):
                source.backup(live)

        initialize_database(self.config.db_path, seed_sample_data=False)
        self._relocate_paths()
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
                    if name == DATABASE_ENTRY or PurePosixPath(name).parts[:1] in [(f,) for f in FOLDERS]
                ]
                archive.extractall(root, members=wanted)
        except (zipfile.BadZipFile, OSError) as exc:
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

    def _relocate_paths(self) -> None:
        """Point stored paths at this data folder, for a backup made on another computer or user."""
        columns = (("tasks", "image_path"), ("local_profile", "photo_path"), ("books", "file_path"))
        with connection_scope(self.config.db_path) as connection:
            for table, column in columns:
                rows = connection.execute(
                    f"SELECT id, {column} AS path FROM {table} WHERE {column} IS NOT NULL"
                ).fetchall()
                for row in rows:
                    moved = self._relocated(row["path"])
                    if moved != row["path"]:
                        connection.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (moved, row["id"]))
            row = connection.execute(
                "SELECT value FROM app_settings WHERE key = 'audio.playlist'"
            ).fetchone()
            if row:
                try:
                    playlist = [self._relocated(str(path)) for path in json.loads(row["value"])]
                except (json.JSONDecodeError, TypeError):
                    return
                connection.execute(
                    "UPDATE app_settings SET value = ? WHERE key = 'audio.playlist'",
                    (json.dumps(playlist, ensure_ascii=False),),
                )

    def _relocated(self, stored: str) -> str:
        parts = PureWindowsPath(stored).parts if "\\" in stored else PurePosixPath(stored).parts
        for index in range(len(parts) - 2, -1, -1):
            if parts[index] in FOLDERS:
                candidate = self._folder(parts[index]).joinpath(*parts[index + 1 :])
                if candidate.is_file():
                    return str(candidate.resolve())
        return stored

    def _write_tree(self, archive: zipfile.ZipFile, root: Path, prefix: str) -> None:
        for path in root.rglob("*") if root.exists() else ():
            if path.is_file():
                archive.write(path, (Path(prefix) / path.relative_to(root)).as_posix())
