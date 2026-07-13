from __future__ import annotations

import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from taskfy.app.config import AppConfig
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.backup_repository import BackupRepository
from taskfy.core.time_utils import utc_now_iso


class BackupService:
    EXCLUDED_PARTS = {"logs", "secrets", "tokens", "__pycache__"}

    def __init__(self, config: AppConfig, backups: BackupRepository, activity: ActivityRepository):
        self.config = config
        self.backups = backups
        self.activity = activity

    def create_local_backup(self, target_dir: Path | None = None) -> Path:
        target_dir = target_dir or self.config.backups_dir
        target_dir.mkdir(parents=True, exist_ok=True)
        timestamp = utc_now_iso().replace(":", "-")
        backup_path = target_dir / f"taskfy-backup-{timestamp}.zip"

        manifest = {
            "created_at": utc_now_iso(),
            "app": "Taskfy",
            "contains": ["database", "attachments", "profile", "books", "music", "flashcards", "exportable_settings"],
            "excludes": ["tokens", "api_keys", "logs", "secret_key"],
        }

        with zipfile.ZipFile(backup_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            if self.config.db_path.exists():
                archive.write(self.config.db_path, "database/taskfy.sqlite3")
            self._write_tree(archive, self.config.attachments_dir, "attachments")
            self._write_tree(archive, self.config.profile_images_dir, "profile")
            self._write_tree(archive, self.config.books_dir, "books")
            self._write_tree(archive, self.config.music_dir, "music")
            self._write_tree(archive, self.config.flashcards_dir, "flashcards")
            archive.writestr("manifest.json", json.dumps(manifest, indent=2))

        checksum = self.checksum(backup_path)
        self.backups.create(
            str(backup_path),
            "local",
            backup_path.stat().st_size,
            checksum,
            "ok",
            "Backup local criado.",
        )
        self.activity.record("backup_created", "backup", details=str(backup_path))
        return backup_path

    def restore_backup(self, backup_file: Path, target_data_dir: Path | None = None) -> None:
        target = target_data_dir or self.config.data_dir
        if not backup_file.exists():
            raise FileNotFoundError(backup_file)
        temp_dir = target / "_restore_tmp"
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        temp_dir.mkdir(parents=True)
        try:
            with zipfile.ZipFile(backup_file) as archive:
                archive.extractall(temp_dir)
            database = temp_dir / "database" / "taskfy.sqlite3"
            if database.exists():
                shutil.copy2(database, self.config.db_path)
            for folder_name in ("attachments", "profile", "books", "music", "flashcards"):
                source = temp_dir / folder_name
                destination = target / folder_name
                if source.exists():
                    destination.mkdir(parents=True, exist_ok=True)
                    for item in source.rglob("*"):
                        if item.is_file():
                            relative = item.relative_to(source)
                            (destination / relative).parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(item, destination / relative)
            self.activity.record("backup_restored", "backup", details=str(backup_file))
        finally:
            if temp_dir.exists():
                shutil.rmtree(temp_dir)

    def list_history(self):
        return self.backups.list_recent()

    def checksum(self, path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as file:
            for chunk in iter(lambda: file.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _write_tree(self, archive: zipfile.ZipFile, root: Path, arc_prefix: str) -> None:
        if not root.exists():
            return
        for path in root.rglob("*"):
            if not path.is_file():
                continue
            if any(part in self.EXCLUDED_PARTS for part in path.parts):
                continue
            archive.write(path, str(Path(arc_prefix) / path.relative_to(root)))
