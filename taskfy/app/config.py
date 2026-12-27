from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

from taskfy.core.security.secrets import only_mine

APP_NAME = "Taskfy"


def _default_data_dir() -> Path:
    if override := os.getenv("TASKFY_DATA_DIR"):
        return Path(override).expanduser().resolve()

    if sys.platform.startswith("win"):
        root = Path(os.getenv("APPDATA", Path.home() / "AppData" / "Roaming"))
        return root / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    return Path(os.getenv("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "taskfy"


@dataclass(frozen=True)
class AppConfig:
    data_dir: Path
    db_path: Path
    logs_dir: Path
    backups_dir: Path
    attachments_dir: Path
    profile_images_dir: Path
    music_dir: Path
    books_dir: Path
    flashcards_dir: Path
    secrets_dir: Path
    google_client_secret: Path | None
    seed_sample_data: bool = True
    log_level: str = "INFO"

    @property
    def camera_dir(self) -> Path:
        """Photos and videos. They stay out of the backup and are not shared with other devices."""
        return self.data_dir / "camera"

    @classmethod
    def load(cls) -> AppConfig:
        data_dir = _default_data_dir()
        google_secret = os.getenv("TASKFY_GOOGLE_CLIENT_SECRET")
        return cls(
            data_dir=data_dir,
            db_path=data_dir / "taskfy.sqlite3",
            logs_dir=data_dir / "logs",
            backups_dir=data_dir / "backups",
            attachments_dir=data_dir / "attachments",
            profile_images_dir=data_dir / "profile",
            music_dir=data_dir / "music",
            books_dir=data_dir / "books",
            flashcards_dir=data_dir / "flashcards",
            secrets_dir=data_dir / "secrets",
            google_client_secret=Path(google_secret).expanduser() if google_secret else None,
            seed_sample_data=os.getenv("TASKFY_SEED_SAMPLE_DATA", "true").lower()
            in {"1", "true", "yes", "on"},
            log_level=os.getenv("TASKFY_LOG_LEVEL", "INFO"),
        )

    @classmethod
    def for_testing(cls, root: Path) -> AppConfig:
        data_dir = root / "taskfy-data"
        return cls(
            data_dir=data_dir,
            db_path=data_dir / "taskfy.sqlite3",
            logs_dir=data_dir / "logs",
            backups_dir=data_dir / "backups",
            attachments_dir=data_dir / "attachments",
            profile_images_dir=data_dir / "profile",
            music_dir=data_dir / "music",
            books_dir=data_dir / "books",
            flashcards_dir=data_dir / "flashcards",
            secrets_dir=data_dir / "secrets",
            google_client_secret=None,
            seed_sample_data=False,
            log_level="DEBUG",
        )

    def ensure_dirs(self) -> None:
        for path in (
            self.data_dir,
            self.logs_dir,
            self.backups_dir,
            self.attachments_dir,
            self.profile_images_dir,
            self.music_dir,
            self.books_dir,
            self.books_dir / "epubs",
            self.books_dir / "pdfs",
            self.books_dir / "covers",
            self.books_dir / "extracted",
            self.flashcards_dir,
            self.secrets_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        only_mine(self.data_dir)


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]
