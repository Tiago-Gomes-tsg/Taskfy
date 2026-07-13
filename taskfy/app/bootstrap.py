from __future__ import annotations

from dataclasses import dataclass

from taskfy.app.config import AppConfig
from taskfy.app.logging_config import configure_logging
from taskfy.core.analytics.analytics_service import AnalyticsService
from taskfy.core.backup.backup_service import BackupService
from taskfy.core.database.connection import initialize_database
from taskfy.core.notifications.notification_service import NotificationService
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.backup_repository import BackupRepository
from taskfy.core.repositories.book_repository import BookRepository
from taskfy.core.repositories.category_repository import CategoryRepository
from taskfy.core.repositories.flashcard_repository import FlashcardRepository
from taskfy.core.repositories.focus_repository import FocusRepository
from taskfy.core.repositories.notification_repository import NotificationRepository
from taskfy.core.repositories.priority_repository import PriorityRepository
from taskfy.core.repositories.profile_repository import ProfileRepository
from taskfy.core.repositories.settings_repository import SettingsRepository
from taskfy.core.repositories.subtask_repository import SubtaskRepository
from taskfy.core.repositories.task_book_link_repository import TaskBookLinkRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.repositories.task_template_repository import TaskTemplateRepository
from taskfy.core.security.secrets import SecretStore
from taskfy.core.services.book_service import BookService
from taskfy.core.services.category_service import CategoryService
from taskfy.core.services.export_service import ExportService
from taskfy.core.services.flashcard_service import FlashcardService
from taskfy.core.services.focus_service import FocusService
from taskfy.core.services.gamification_service import GamificationService
from taskfy.core.services.priority_service import PriorityService
from taskfy.core.services.profile_service import ProfileService
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.services.task_service import TaskService
from taskfy.core.services.task_template_service import TaskTemplateService
from taskfy.integrations.gemini.gemini_service import GeminiService
from taskfy.integrations.google.auth_service import GoogleAuthService
from taskfy.integrations.google.calendar_service import GoogleCalendarService
from taskfy.integrations.google.drive_service import GoogleDriveService
from taskfy.integrations.google.gmail_service import GmailService


@dataclass
class Services:
    config: AppConfig
    task_service: TaskService
    task_template_service: TaskTemplateService
    category_service: CategoryService
    priority_service: PriorityService
    focus_service: FocusService
    analytics_service: AnalyticsService
    notification_service: NotificationService
    backup_service: BackupService
    book_service: BookService
    flashcard_service: FlashcardService
    gamification_service: GamificationService
    export_service: ExportService
    settings_service: SettingsService
    profile_service: ProfileService
    google_auth: GoogleAuthService
    google_calendar: GoogleCalendarService
    google_drive: GoogleDriveService
    gmail: GmailService
    gemini: GeminiService


def build_services(config: AppConfig | None = None) -> Services:
    config = config or AppConfig.load()
    config.ensure_dirs()
    configure_logging(config)
    initialize_database(config.db_path, seed_sample_data=config.seed_sample_data)

    task_repo = TaskRepository(config.db_path)
    category_repo = CategoryRepository(config.db_path)
    priority_repo = PriorityRepository(config.db_path)
    focus_repo = FocusRepository(config.db_path)
    settings_repo = SettingsRepository(config.db_path)
    backup_repo = BackupRepository(config.db_path)
    book_repo = BookRepository(config.db_path)
    flashcard_repo = FlashcardRepository(config.db_path)
    notification_repo = NotificationRepository(config.db_path)
    activity_repo = ActivityRepository(config.db_path)
    profile_repo = ProfileRepository(config.db_path)
    subtask_repo = SubtaskRepository(config.db_path)
    task_book_link_repo = TaskBookLinkRepository(config.db_path)
    task_template_repo = TaskTemplateRepository(config.db_path)

    secret_store = SecretStore(config.secrets_dir)
    settings_service = SettingsService(settings_repo, secret_store)
    profile_service = ProfileService(profile_repo, config.profile_images_dir)
    task_service = TaskService(
        task_repo,
        category_repo,
        priority_repo,
        subtask_repo,
        task_book_link_repo,
        activity_repo,
    )
    task_template_service = TaskTemplateService(task_template_repo)
    category_service = CategoryService(category_repo, activity_repo)
    priority_service = PriorityService(priority_repo, activity_repo)
    focus_service = FocusService(focus_repo, task_repo, activity_repo)
    analytics_service = AnalyticsService(task_repo, focus_repo, category_repo, priority_repo)
    notification_service = NotificationService(notification_repo, task_repo, settings_repo)
    backup_service = BackupService(config, backup_repo, activity_repo)
    book_service = BookService(book_repo, activity_repo, config.books_dir)
    flashcard_service = FlashcardService(flashcard_repo, activity_repo)
    gamification_service = GamificationService(
        analytics_service, task_repo, focus_repo, book_repo, flashcard_repo
    )
    export_service = ExportService(task_repo)

    google_auth = GoogleAuthService(settings_service, config.google_client_secret, config.secrets_dir)
    google_calendar = GoogleCalendarService(google_auth, task_repo)
    google_drive = GoogleDriveService(google_auth)
    gmail = GmailService(google_auth)
    gemini = GeminiService(settings_service)

    return Services(
        config=config,
        task_service=task_service,
        task_template_service=task_template_service,
        category_service=category_service,
        priority_service=priority_service,
        focus_service=focus_service,
        analytics_service=analytics_service,
        notification_service=notification_service,
        backup_service=backup_service,
        book_service=book_service,
        flashcard_service=flashcard_service,
        gamification_service=gamification_service,
        export_service=export_service,
        settings_service=settings_service,
        profile_service=profile_service,
        google_auth=google_auth,
        google_calendar=google_calendar,
        google_drive=google_drive,
        gmail=gmail,
        gemini=gemini,
    )
