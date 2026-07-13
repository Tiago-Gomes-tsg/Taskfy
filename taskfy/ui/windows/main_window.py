from __future__ import annotations

import logging

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer
from PySide6.QtGui import QCloseEvent, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

from taskfy.ui.audio_controller import AudioController
from taskfy.ui.components.command_palette import CommandPalette
from taskfy.ui.components.loading_overlay import LoadingOverlay
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.sidebar import Sidebar
from taskfy.ui.icons.icon_loader import svg_path
from taskfy.ui.motion import ButtonMotionFilter
from taskfy.ui.pages.account_page import AccountPage
from taskfy.ui.pages.backup_page import BackupPage
from taskfy.ui.pages.bookshelf_page import BookshelfPage
from taskfy.ui.pages.conversation_page import ConversationPage
from taskfy.ui.pages.dashboard_page import DashboardPage
from taskfy.ui.pages.flashcards_page import FlashcardsPage
from taskfy.ui.pages.focus_page import FocusPage
from taskfy.ui.pages.gemini_page import GeminiPage
from taskfy.ui.pages.integrations_page import CalendarPage
from taskfy.ui.pages.music_page import MusicPage
from taskfy.ui.pages.quiz_page import QuizPage
from taskfy.ui.pages.reports_page import ReportsPage
from taskfy.ui.pages.settings_page import SettingsPage
from taskfy.ui.pages.task_workspace_page import TaskWorkspacePage
from taskfy.ui.pages.trash_page import TrashPage
from taskfy.ui.themes.theme import DARK_TOKENS, LIGHT_TOKENS, qss
from taskfy.ui.tray.system_tray import SystemTray

logger = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.pages: dict[str, QWidget] = {}
        self.audio_controller = AudioController(self.services, self)
        self.motion_filter = ButtonMotionFilter(self)
        self.force_quit = False
        self.tray: SystemTray | None = None
        self.notification_timer = QTimer(self)
        self.notification_timer.setInterval(60_000)
        self.notification_timer.timeout.connect(self.scan_local_notifications)
        self.setWindowTitle("Taskfy")
        self.setWindowIcon(QIcon(str(svg_path("app_icon"))))
        self.resize(1366, 768)
        self.setMinimumSize(1024, 640)
        self._build()
        self._build_system_tray()
        self.notification_timer.start()
        self.apply_theme()
        QApplication.instance().installEventFilter(self.motion_filter)
        self._install_button_motion()
        self.show_page("dashboard")
        QShortcut(QKeySequence("Ctrl+K"), self).activated.connect(self.quick_command)

    def _build(self) -> None:
        shell = QWidget()
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = Sidebar(self.services, self.audio_controller)
        self.sidebar.navigation_requested.connect(self.show_page)
        layout.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(shell)

        self._add_page("dashboard", DashboardPage(self.services))
        tasks = TaskWorkspacePage(self.services)
        tasks.focus_requested.connect(self.open_focus_for_task)
        self._add_page("tasks", tasks)
        self._add_page("conversation", ConversationPage(self.services))
        self._add_page("calendar", CalendarPage(self.services))
        self._add_page("focus", FocusPage(self.services))
        self._add_page("music", MusicPage(self.services, self.audio_controller))
        self._add_page("bookshelf", BookshelfPage(self.services))
        self._add_page("flashcards", FlashcardsPage(self.services))
        self._add_page("quiz", QuizPage(self.services))
        self._add_page("reports", ReportsPage(self.services))
        self._add_page("account", AccountPage(self.services))
        self._add_page("gemini", GeminiPage(self.services))
        self._add_page("backup", BackupPage(self.services))
        self._add_page("trash", TrashPage(self.services))
        self._add_page("settings", SettingsPage(self.services))

        for page in self.pages.values():
            signal = getattr(page, "data_changed", None)
            if signal:
                signal.connect(self.refresh_all)

    def _add_page(self, key: str, page: QWidget) -> None:
        self.pages[key] = page
        self.stack.addWidget(page)

    def apply_theme(self) -> None:
        preference = self.services.profile_service.get_profile().theme_preference
        if preference == "system":
            palette = QApplication.instance().palette()
            is_light = palette.window().color().lightness() >= 128
            tokens = dict(LIGHT_TOKENS if is_light else DARK_TOKENS)
        else:
            tokens = dict(LIGHT_TOKENS if preference == "light" else DARK_TOKENS)
        accent = self.services.settings_service.get("ui.accent")
        if accent:
            tokens["primary"] = accent
        self.setStyleSheet(qss(tokens))
        self._repolish()

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        page = self.pages[key]
        self.stack.setCurrentWidget(page)
        self.sidebar.set_active(key)
        refresh = getattr(page, "refresh", None)
        if refresh:
            refresh()
        self._fade(page)

    def refresh_all(self) -> None:
        self.sidebar.refresh_profile()
        self.apply_theme()
        for page in self.pages.values():
            refresh = getattr(page, "refresh", None)
            if refresh:
                refresh()
        self._install_button_motion()
        self._sync_runtime_preferences()

    def _fade(self, page: QWidget) -> None:
        effect = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(effect)
        animation = QPropertyAnimation(effect, b"opacity", page)
        animation.setStartValue(0.65)
        animation.setEndValue(1.0)
        animation.setDuration(220)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda: page.setGraphicsEffect(None))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def open_focus_for_task(self, task_id: int) -> None:
        focus_page = self.pages["focus"]
        focus_page.refresh()
        focus_page.focus_task(task_id)
        self.show_page("focus")

    def quick_command(self) -> None:
        actions = [
            ("create_task", "Criar tarefa"),
            ("dashboard", "Ir para Dashboard"),
            ("tasks", "Ir para Tarefas"),
            ("focus", "Ir para Foco"),
            ("music", "Abrir Musica"),
            ("bookshelf", "Abrir Estante"),
            ("flashcards", "Abrir Flashcards"),
            ("quiz", "Abrir Quizzes"),
            ("google", "Conectar Google"),
            ("backup", "Fazer backup"),
            ("settings", "Abrir configuracoes"),
        ]
        palette = CommandPalette(actions, self)
        overlay = ModalOverlay(palette, self.centralWidget())
        palette.command_requested.connect(lambda command: self._run_command(command, overlay))
        overlay.show()

    def _run_command(self, command: str, overlay: ModalOverlay) -> None:
        overlay.close()
        if command == "create_task":
            self.show_page("tasks")
            self.pages["tasks"].create_task()
        elif command in {
            "dashboard",
            "tasks",
            "focus",
            "settings",
            "music",
            "bookshelf",
            "flashcards",
            "quiz",
        }:
            self.show_page(command)
        elif command == "google":
            self.show_page("account")
        elif command == "backup":
            self.show_page("backup")
            self.pages["backup"].create_backup()

    def _build_system_tray(self) -> None:
        self.tray = SystemTray(
            self,
            open_window=self.open_from_tray,
            create_task=self.create_task_from_tray,
            toggle_focus=self.toggle_focus_from_tray,
            toggle_music=self.toggle_music_from_tray,
            next_music=self.next_music_from_tray,
            create_backup=self.backup_from_tray,
            quit_app=self.quit_from_tray,
        )
        self._sync_runtime_preferences()

    def _sync_runtime_preferences(self) -> None:
        keep_running = self.services.settings_service.get_bool("runtime.keep_running_on_close", False)
        app = QApplication.instance()
        app.setQuitOnLastWindowClosed(not keep_running)
        if self.tray and self.tray.available():
            self.tray.setVisible(keep_running)

    def scan_local_notifications(self) -> None:
        if not self.services.settings_service.get_bool("runtime.background_notifications", True):
            return
        try:
            created = self.services.notification_service.scan_deadlines()
        except Exception:
            logger.warning("Falha ao verificar notificacoes locais.", exc_info=True)
            return
        if not created or not self.tray or not self.tray.available() or not self.tray.isVisible():
            return
        first = created[0]
        self.tray.showMessage(first.title, first.body, QSystemTrayIcon.MessageIcon.Information, 5000)

    def should_start_minimized(self) -> bool:
        return (
            self.services.settings_service.get_bool("runtime.keep_running_on_close", False)
            and self.services.settings_service.get_bool("runtime.start_minimized", False)
            and bool(self.tray and self.tray.available())
        )

    def start_minimized_to_tray(self) -> None:
        self.hide()
        if self.tray:
            self.tray.show_background_message()

    def open_from_tray(self) -> None:
        self.show()
        self.raise_()
        self.activateWindow()

    def create_task_from_tray(self) -> None:
        self.open_from_tray()
        self.show_page("tasks")
        self.pages["tasks"].create_task()

    def toggle_focus_from_tray(self) -> None:
        focus_page = self.pages["focus"]
        focus_page.refresh()
        active = self.services.focus_service.active_session()
        if active and active.state == "running":
            focus_page.pause()
        elif active and active.state == "paused":
            focus_page.resume()
        else:
            focus_page.start()
        if self.tray and self.services.settings_service.get_bool("runtime.background_notifications", True):
            self.tray.showMessage(
                "Foco",
                "Estado do foco atualizado.",
                QSystemTrayIcon.MessageIcon.Information,
                2500,
            )

    def toggle_music_from_tray(self) -> None:
        playing = self.audio_controller.toggle_playback()
        if self.tray and self.services.settings_service.get_bool("runtime.background_notifications", True):
            message = "Musica tocando." if playing else "Musica pausada ou sem playlist."
            self.tray.showMessage("Musica", message, QSystemTrayIcon.MessageIcon.Information, 2500)

    def next_music_from_tray(self) -> None:
        self.audio_controller.next_track()

    def backup_from_tray(self) -> None:
        self.open_from_tray()
        self.show_page("backup")
        self.pages["backup"].create_backup()

    def quit_from_tray(self) -> None:
        self.force_quit = True
        if self.tray:
            self.tray.hide()
        QApplication.instance().quit()

    def show_loading(self, message: str = "Carregando...") -> LoadingOverlay:
        overlay = LoadingOverlay(self.centralWidget(), message)
        overlay.show()
        return overlay

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        keep_running = self.services.settings_service.get_bool("runtime.keep_running_on_close", False)
        if keep_running and not self.force_quit and self.tray and self.tray.available():
            event.ignore()
            self.hide()
            if self.services.settings_service.get_bool("runtime.background_notifications", True):
                self.tray.show_background_message()
            return
        event.accept()

    def _install_button_motion(self) -> None:
        self.motion_filter.enabled = self.services.settings_service.get_bool("ui.motion", True)

    def _repolish(self) -> None:
        style = self.style()
        for widget in [self, *self.findChildren(QWidget)]:
            style.unpolish(widget)
            style.polish(widget)
            widget.update()
