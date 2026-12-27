"""The pages of the main window, each one built when it is first opened."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from importlib import import_module

from PySide6.QtWidgets import QWidget

# Module and class of each page. Importing one also loads what only it uses, such as OpenCV for the camera.
# The names are text, so PyInstaller finds the modules through packaging/pyinstaller_taskfy.spec.
PAGES = {
    "dashboard": ("dashboard_page", "DashboardPage"),
    "world": ("world_page", "WorldPage"),
    "agent": ("agent_page", "AgentPage"),
    "tasks": ("task_workspace_page", "TaskWorkspacePage"),
    "calendar": ("calendar_page", "CalendarPage"),
    "google": ("google_page", "GooglePage"),
    "schedule": ("schedule_page", "SchedulePage"),
    "focus": ("focus_page", "FocusPage"),
    "gym": ("gym_page", "GymPage"),
    "money": ("money_page", "MoneyPage"),
    "github": ("github_page", "GithubPage"),
    "routines": ("routines_page", "RoutinesPage"),
    "reports": ("reports_page", "ReportsPage"),
    "bookshelf": ("bookshelf_page", "BookshelfPage"),
    "study": ("study_page", "StudyPage"),
    "cyber": ("cyber_page", "CyberPage"),
    "notebooks": ("notebooks_page", "NotebooksPage"),
    "notes": ("notes_page", "NotesPage"),
    "music": ("music_page", "MusicPage"),
    "spotify": ("spotify_page", "SpotifyPage"),
    "games": ("games_page", "GamesPage"),
    "anime": ("anime_page", "AnimePage"),
    "wallpapers": ("wallpapers_page", "WallpapersPage"),
    "workshop": ("workshop_page", "WorkshopPage"),
    "files": ("files_page", "FilesPage"),
    "live": ("live_page", "LivePage"),
    "home": ("home_page", "HomePage"),
    "devices": ("devices_page", "DevicesPage"),
    "remote": ("remote_page", "RemotePage"),
    "phone": ("phone_page", "PhonePage"),
    "tools": ("tools_page", "ToolsPage"),
    "care": ("care_page", "CarePage"),
    "camera": ("camera_page", "CameraPage"),
    "security": ("security_page", "SecurityPage"),
    "account": ("account_page", "AccountPage"),
    "evolution": ("evolution_page", "EvolutionPage"),
    "backup": ("backup_page", "BackupPage"),
    "trash": ("trash_page", "TrashPage"),
    "settings": ("settings_page", "SettingsPage"),
}


class PageMap(Mapping):
    """Works like a dict of pages. Reading a page builds it; `open` looks without building."""

    def __init__(self, services, extras: dict[str, tuple], built: Callable[[str, QWidget], None]):
        self._services = services
        self._extras = extras
        self._tell = built
        self._built: dict[str, QWidget] = {}

    def __getitem__(self, key: str) -> QWidget:
        if key not in self._built:
            module, name = PAGES[key]
            page = getattr(import_module(f"taskfy.ui.pages.{module}"), name)
            self._built[key] = page(self._services, *self._extras.get(key, ()))
            self._tell(key, self._built[key])
        return self._built[key]

    def open(self, key: str) -> QWidget | None:
        """The page, or None when nobody opened it yet."""
        return self._built.get(key)

    def __contains__(self, key: object) -> bool:
        return key in PAGES

    def __iter__(self) -> Iterator[str]:
        return iter(PAGES)

    def __len__(self) -> int:
        return len(PAGES)


def load_modules() -> None:
    """Meant for a thread. The camera is left out: its libraries take 50 MB that few sessions need."""
    for key, (module, _name) in PAGES.items():
        if key != "camera":
            import_module(f"taskfy.ui.pages.{module}")
