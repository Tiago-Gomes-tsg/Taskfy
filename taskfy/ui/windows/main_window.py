from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation
from PySide6.QtGui import QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QWidget,
)

from taskfy.ui.components.command_palette import CommandPalette
from taskfy.ui.components.loading_overlay import LoadingOverlay
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.sidebar import Sidebar
from taskfy.ui.icons.icon_loader import svg_path
from taskfy.ui.motion import ButtonMotionFilter
from taskfy.ui.pages.account_page import AccountPage
from taskfy.ui.pages.backup_page import BackupPage
from taskfy.ui.pages.conversation_page import ConversationPage
from taskfy.ui.pages.dashboard_page import DashboardPage
from taskfy.ui.pages.focus_page import FocusPage
from taskfy.ui.pages.gemini_page import GeminiPage
from taskfy.ui.pages.integrations_page import CalendarPage
from taskfy.ui.pages.reports_page import ReportsPage
from taskfy.ui.pages.settings_page import SettingsPage
from taskfy.ui.pages.task_workspace_page import TaskWorkspacePage
from taskfy.ui.themes.theme import DARK_TOKENS, LIGHT_TOKENS, qss


class MainWindow(QMainWindow):
    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.pages: dict[str, QWidget] = {}
        self.motion_filter = ButtonMotionFilter(self)
        self.setWindowTitle("Taskfy")
        self.setWindowIcon(QIcon(str(svg_path("app_icon"))))
        self.resize(1366, 768)
        self.setMinimumSize(1024, 640)
        self._build()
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
        self.sidebar = Sidebar(self.services)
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
        self._add_page("reports", ReportsPage(self.services))
        self._add_page("account", AccountPage(self.services))
        self._add_page("gemini", GeminiPage(self.services))
        self._add_page("backup", BackupPage(self.services))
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
        elif command in {"dashboard", "tasks", "focus", "settings"}:
            self.show_page(command)
        elif command == "google":
            self.show_page("account")
        elif command == "backup":
            self.show_page("backup")
            self.pages["backup"].create_backup()

    def show_loading(self, message: str = "Carregando...") -> LoadingOverlay:
        overlay = LoadingOverlay(self.centralWidget(), message)
        overlay.show()
        return overlay

    def _install_button_motion(self) -> None:
        self.motion_filter.enabled = self.services.settings_service.get_bool("ui.motion", True)

    def _repolish(self) -> None:
        style = self.style()
        for widget in [self, *self.findChildren(QWidget)]:
            style.unpolish(widget)
            style.polish(widget)
            widget.update()
