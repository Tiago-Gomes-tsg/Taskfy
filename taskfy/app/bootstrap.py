from __future__ import annotations

from dataclasses import dataclass

from taskfy.app.config import AppConfig
from taskfy.app.logging_config import configure_logging
from taskfy.core.analytics.analytics_service import AnalyticsService
from taskfy.core.backup.backup_service import BackupService
from taskfy.core.database.connection import initialize_database
from taskfy.core.notifications.notification_service import NotificationService
from taskfy.core.repositories.achievement_repository import AchievementRepository
from taskfy.core.repositories.activity_repository import ActivityRepository
from taskfy.core.repositories.agent_repository import AgentRepository
from taskfy.core.repositories.anime_repository import AnimeRepository
from taskfy.core.repositories.backup_repository import BackupRepository
from taskfy.core.repositories.body_repository import BodyRepository
from taskfy.core.repositories.book_repository import BookRepository
from taskfy.core.repositories.category_repository import CategoryRepository
from taskfy.core.repositories.flashcard_repository import FlashcardRepository
from taskfy.core.repositories.focus_repository import FocusRepository
from taskfy.core.repositories.gym_repository import GymRepository
from taskfy.core.repositories.material_repository import MaterialRepository
from taskfy.core.repositories.money_lock_repository import MoneyLockRepository
from taskfy.core.repositories.money_repository import MoneyRepository
from taskfy.core.repositories.notebook_repository import NotebookRepository
from taskfy.core.repositories.notification_repository import NotificationRepository
from taskfy.core.repositories.priority_repository import PriorityRepository
from taskfy.core.repositories.profile_repository import ProfileRepository
from taskfy.core.repositories.reading_repository import ReadingRepositoryStore
from taskfy.core.repositories.security_repository import SecurityRepository
from taskfy.core.repositories.settings_repository import SettingsRepository
from taskfy.core.repositories.study_repository import StudyRepository
from taskfy.core.repositories.study_review_repository import StudyReviewRepository
from taskfy.core.repositories.subtask_repository import SubtaskRepository
from taskfy.core.repositories.task_book_link_repository import TaskBookLinkRepository
from taskfy.core.repositories.task_repository import TaskRepository
from taskfy.core.repositories.task_template_repository import TaskTemplateRepository
from taskfy.core.repositories.voice_repository import VoiceRepository
from taskfy.core.security.secrets import SecretStore
from taskfy.core.services import extension_remote
from taskfy.core.services.achievement_service import AchievementService
from taskfy.core.services.agent_service import AgentService
from taskfy.core.services.anime_service import AnimeService
from taskfy.core.services.body_service import BodyService
from taskfy.core.services.book_service import BookService
from taskfy.core.services.briefing_service import BriefingService
from taskfy.core.services.cardio_service import CardioService
from taskfy.core.services.care_service import CareService
from taskfy.core.services.category_service import CategoryService
from taskfy.core.services.discord_service import DiscordService
from taskfy.core.services.export_service import ExportService
from taskfy.core.services.extension_service import ExtensionService
from taskfy.core.services.flashcard_service import FlashcardService
from taskfy.core.services.focus_service import FocusService
from taskfy.core.services.gamification_service import GamificationService
from taskfy.core.services.github_service import GithubService
from taskfy.core.services.gym_report import GymReport
from taskfy.core.services.gym_service import GymService
from taskfy.core.services.home_service import HomeService
from taskfy.core.services.homework_service import HomeworkService
from taskfy.core.services.material_service import MaterialService
from taskfy.core.services.money_lock import MoneyLock
from taskfy.core.services.money_service import MoneyService
from taskfy.core.services.notebook_service import NotebookService
from taskfy.core.services.obs_service import ObsService
from taskfy.core.services.priority_service import PriorityService
from taskfy.core.services.profile_service import ProfileService
from taskfy.core.services.rates_service import RatesService
from taskfy.core.services.reading_service import ReadingService
from taskfy.core.services.routine_service import RoutineService
from taskfy.core.services.schedule_service import ScheduleService
from taskfy.core.services.security_service import SecurityService
from taskfy.core.services.settings_service import SettingsService
from taskfy.core.services.spotify_service import SpotifyService
from taskfy.core.services.steam_service import SteamService
from taskfy.core.services.study_review import StudyReview
from taskfy.core.services.task_service import TaskService
from taskfy.core.services.task_template_service import TaskTemplateService
from taskfy.core.services.tools_service import ToolsService
from taskfy.core.services.voice_service import VoiceService
from taskfy.core.services.wallpaper_service import WallpaperService
from taskfy.core.services.workout_days import WorkoutDays
from taskfy.core.services.workout_end import WorkoutEnd
from taskfy.core.services.workout_tasks import WorkoutTasks
from taskfy.core.services.workshop_service import WorkshopService
from taskfy.core.services.world_service import WorldService
from taskfy.core.services.worth_service import WorthService
from taskfy.core.shared_notes import SharedNotes
from taskfy.integrations.google.auth_service import GoogleAuthService
from taskfy.integrations.google.calendar_service import GoogleCalendarService
from taskfy.integrations.google.drive_service import GoogleDriveService
from taskfy.integrations.google.gmail_service import GmailService
from taskfy.link.accounts import AccountSharing
from taskfy.link.library import SharedFolder
from taskfy.link.service import LinkService
from taskfy_evolution.engine import Engine as EvolutionEngine
from taskfy_evolution.engine import Host
from taskfy_evolution.runtime import evolution_dir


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
    shared_notes: SharedNotes
    briefing_service: BriefingService
    book_service: BookService
    reading_service: ReadingService
    anime_service: AnimeService
    agent_service: AgentService
    flashcard_service: FlashcardService
    notebook_service: NotebookService
    gamification_service: GamificationService
    gym_service: GymService
    workout_tasks: WorkoutTasks
    workout_days: WorkoutDays
    workout_end: WorkoutEnd
    cardio_service: CardioService
    achievement_service: AchievementService
    material_service: MaterialService
    homework_service: HomeworkService
    study_review: StudyReview
    body_service: BodyService
    gym_report: GymReport
    schedule_service: ScheduleService
    money_service: MoneyService
    money_lock: MoneyLock
    worth_service: WorthService
    rates_service: RatesService
    github_service: GithubService
    export_service: ExportService
    workshop_service: WorkshopService
    tools_service: ToolsService
    care_service: CareService
    routine_service: RoutineService
    obs_service: ObsService
    discord_service: DiscordService
    home_service: HomeService
    security_service: SecurityService
    world_service: WorldService
    settings_service: SettingsService
    steam_service: SteamService
    wallpaper_service: WallpaperService
    voice_service: VoiceService
    spotify_service: SpotifyService
    profile_service: ProfileService
    google_auth: GoogleAuthService
    google_calendar: GoogleCalendarService
    google_drive: GoogleDriveService
    gmail: GmailService
    link: LinkService
    accounts: AccountSharing
    evolution: EvolutionEngine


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
        config.attachments_dir,
    )
    task_template_service = TaskTemplateService(task_template_repo)
    category_service = CategoryService(category_repo, activity_repo)
    priority_service = PriorityService(priority_repo, activity_repo)
    focus_service = FocusService(focus_repo, task_repo, activity_repo, task_service)
    analytics_service = AnalyticsService(task_repo, focus_repo, category_repo, priority_repo)
    notification_service = NotificationService(notification_repo, task_repo, settings_repo)
    book_service = BookService(book_repo, activity_repo, config.books_dir)
    reading_service = ReadingService(
        ReadingRepositoryStore(config.db_path), book_repo, book_service, settings_service,
        ExtensionService(settings_service, config.data_dir),
    )
    anime_service = AnimeService(AnimeRepository(config.db_path), settings_service)
    agent_service = AgentService(
        AgentRepository(config.db_path), settings_service, config.data_dir / "agente", config.data_dir
    )
    shared_notes = SharedNotes(config.db_path, settings_service, agent_service.vault, agent_service.use_vault)
    backup_service = BackupService(config, backup_repo, activity_repo, shared_notes)
    flashcard_service = FlashcardService(flashcard_repo, activity_repo)
    gamification_service = GamificationService(
        analytics_service, task_repo, focus_repo, book_repo, flashcard_repo
    )
    export_service = ExportService(task_repo)

    google_auth = GoogleAuthService(settings_service, config.google_client_secret, config.secrets_dir)
    google_calendar = GoogleCalendarService(google_auth, task_repo)
    google_drive = GoogleDriveService(google_auth)
    gmail = GmailService(google_auth)
    link = LinkService(
        config.data_dir,
        config.db_path,
        settings_service,
        lambda: [
            SharedFolder(config.books_dir / "epubs", "Estante"),
            SharedFolder(config.books_dir / "pdfs", "Estante"),
            SharedFolder(config.books_dir / "comics", "Estante"),
            SharedFolder(config.music_dir, "Músicas"),
            *(SharedFolder(path, "Estante") for path in book_service.files_elsewhere()),
        ],
        book_service.titles_by_path,
        notes=shared_notes,
        person=profile_service.owner,
    )
    agent_service.places.connect(link)
    extension_remote.connect(reading_service.extensions, link)
    tools_service = ToolsService(settings_service)
    tools_service.connect(link)
    workshop_service = WorkshopService(config.data_dir / "programs", settings_service)
    achievement_service = AchievementService(AchievementRepository(config.db_path))
    body_service = BodyService(BodyRepository(config.db_path))
    gym_service = GymService(GymRepository(config.db_path), achievement_service)
    money_service = MoneyService(MoneyRepository(config.db_path))
    money_lock = MoneyLock(MoneyLockRepository(config.db_path))
    world_service = WorldService(settings_service, config.data_dir / "mundo")
    security_service = SecurityService(
        SecurityRepository(config.db_path), settings_service, flashcard_service, config.data_dir / "scripts"
    )

    wallpaper_service = WallpaperService()
    obs_service, discord_service = ObsService(settings_service), DiscordService(settings_service)
    home_service = HomeService(settings_service)
    notebook_service = NotebookService(NotebookRepository(config.db_path), book_service, agent_service, agent_service.vault)
    material_repo, voice_folder = MaterialRepository(config.db_path), config.data_dir / "voz"
    material_service = MaterialService(
        material_repo, settings_service, notebook_service, link, voice_folder, config.data_dir / "transcricoes"
    )
    homework_service = HomeworkService(material_repo, task_service, notebook_service)
    study_review = StudyReview(StudyReviewRepository(config.db_path), homework_service, material_service)
    study_review.measure(achievement_service)
    agent_service.kept_from_ai = material_service.kept_from_ai
    workout_tasks = WorkoutTasks(task_service, gym_service)
    schedule_service = ScheduleService(StudyRepository(config.db_path), task_service, gym_service, notebook_service)
    notification_service.quiet = schedule_service.task_ids
    homework_service.free_slots = schedule_service.free_slots
    github_service = GithubService(settings_service)
    steam_service = SteamService(settings_service, config.data_dir / "steam-biblioteca.json")
    spotify_service = SpotifyService(settings_service)
    accounts = AccountSharing(
        link, settings_service, github=github_service, steam=steam_service, agent=agent_service, home=home_service, world=world_service,
        reading=reading_service, anime=anime_service, google=google_auth, spotify=spotify_service, discord=discord_service,
    )  # fmt: skip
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
        shared_notes=shared_notes,
        briefing_service=BriefingService(
            tasks=task_service,
            gym=gym_service,
            money=money_service,
            money_lock=money_lock,
            cards=flashcard_service,
            books=book_service,
            security=security_service,
            profile=profile_service,
            world=world_service,
            settings=settings_service,
            google_calendar=google_calendar,
            gmail=gmail,
        ),
        book_service=book_service,
        reading_service=reading_service,
        anime_service=anime_service,
        agent_service=agent_service,
        flashcard_service=flashcard_service,
        notebook_service=notebook_service,
        material_service=material_service,
        homework_service=homework_service,
        study_review=study_review,
        gamification_service=gamification_service,
        gym_service=gym_service,
        workout_tasks=workout_tasks,
        workout_days=WorkoutDays(gym_service, schedule_service, workout_tasks),
        workout_end=WorkoutEnd(gym_service, workout_tasks),
        cardio_service=CardioService(gym_service, settings_service),
        achievement_service=achievement_service,
        body_service=body_service,
        gym_report=GymReport(gym_service, body_service),
        schedule_service=schedule_service,
        money_service=money_service,
        money_lock=money_lock,
        worth_service=WorthService(money_service.money),
        rates_service=RatesService(settings_service),
        github_service=github_service,
        export_service=export_service,
        workshop_service=workshop_service,
        tools_service=tools_service,
        care_service=CareService(settings_service, config.data_dir),
        security_service=security_service,
        world_service=world_service,
        settings_service=settings_service,
        steam_service=steam_service,
        wallpaper_service=wallpaper_service,
        routine_service=RoutineService(
            settings=settings_service,
            wallpapers=wallpaper_service,
            obs=obs_service,
            discord=discord_service,
            home=home_service,
        ),
        obs_service=obs_service,
        discord_service=discord_service,
        home_service=home_service,
        voice_service=VoiceService(voice_folder, settings_service, VoiceRepository(config.db_path)),
        spotify_service=spotify_service,
        profile_service=profile_service,
        google_auth=google_auth,
        google_calendar=google_calendar,
        google_drive=google_drive,
        gmail=gmail,
        link=link,
        accounts=accounts,
        evolution=EvolutionEngine(
            evolution_dir(config.data_dir),
            Host(
                claude=agent_service.claude_program,
                blocked=agent_service.why_blocked,
                spent=lambda item: agent_service.agents.add_usage(
                    None, "claude", item.model, item.input, item.output, item.cached, item.cost_usd
                ),
                copy_data=backup_service.create_update_copy,
                logs=config.logs_dir,
                program_updates=workshop_service.named_updates,
                update_program=workshop_service.install,
            ),
        ),
    )
