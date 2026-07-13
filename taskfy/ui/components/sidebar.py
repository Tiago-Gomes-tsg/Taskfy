from __future__ import annotations

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from taskfy.ui.components.ambient_player import AmbientPlayer
from taskfy.ui.effects import apply_cartoon_shadow
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.image_utils import circular_pixmap

SIDEBAR_STRUCTURE = [
    ("page", "dashboard", "Dashboard", "dashboard"),
    (
        "group",
        "organizar",
        "Organização",
        "tasks",
        [
            ("tasks", "Tarefas", "tasks"),
            ("conversation", "Conversa", "chat"),
            ("calendar", "Calendário", "calendar"),
            ("focus", "Foco", "timer"),
            ("music", "Musica", "music"),
            ("bookshelf", "Estante Virtual", "book"),
            ("flashcards", "Flashcards", "book"),
            ("quiz", "Quizzes", "check"),
            ("reports", "Relatórios", "reports"),
        ],
    ),
    (
        "group",
        "sistema",
        "Sistema",
        "settings",
        [
            ("account", "Conta", "profile"),
            ("gemini", "IA Gemini", "ai"),
            ("backup", "Backup", "backup"),
            ("trash", "Lixeira", "delete"),
            ("settings", "Configurações", "settings"),
        ],
    ),
]


class Sidebar(QFrame):
    navigation_requested = Signal(str)

    def __init__(self, services, audio_controller=None, parent=None):
        super().__init__(parent)
        self.services = services
        self.audio_controller = audio_controller
        self.buttons: dict[str, QPushButton] = {}
        self.button_labels: dict[str, str] = {}
        self.group_buttons: list[tuple[QPushButton, str]] = []
        self.group_bodies: dict[str, QFrame] = {}
        self.group_expanded: dict[str, bool] = {"organizar": True, "sistema": True}
        self.setObjectName("Sidebar")
        self.setMinimumWidth(270)
        self.setMaximumWidth(270)
        self._build()

    def _build(self) -> None:
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(15, 18, 15, 18)
        self.layout.setSpacing(10)

        logo_box = QFrame()
        logo_box.setObjectName("LogoBox")
        apply_cartoon_shadow(logo_box, offset=4)
        header = QHBoxLayout(logo_box)
        header.setContentsMargins(10, 8, 10, 8)
        self.logo = QLabel("Taskfy")
        self.logo.setStyleSheet("font-size: 24px; font-weight: 700; color: #050407; background: transparent;")
        header.addWidget(self.logo, 1)
        self.layout.addWidget(logo_box)

        self._build_profile()
        self.layout.addSpacing(8)
        self._build_navigation()
        self.ambient_player = AmbientPlayer(self.services, controller=self.audio_controller)
        self.layout.addWidget(self.ambient_player)
        self.refresh_profile()

    def _build_profile(self) -> None:
        profile = self.services.profile_service.get_profile()
        self.profile_pill = QFrame()
        self.profile_pill.setObjectName("Pill")
        self.profile_pill.setMinimumHeight(102)
        profile_layout = QVBoxLayout(self.profile_pill)
        profile_layout.setContentsMargins(12, 10, 12, 10)
        profile_layout.setSpacing(5)
        self.avatar_label = QLabel()
        self.avatar_label.setFixedSize(54, 54)
        self.avatar_label.setStyleSheet("background: #FFF2D8; border: 3px solid #050407; border-radius: 27px;")
        self.profile_label = QLabel(profile.name)
        self.profile_label.setStyleSheet("font-weight: 700; background: transparent;")
        self.profile_label.setWordWrap(True)
        self.google_status = QLabel(self._google_text())
        self.google_status.setObjectName("Muted")
        self.google_status.setWordWrap(True)
        self.gamification_label = QLabel()
        self.gamification_label.setObjectName("Muted")
        self.gamification_label.setWordWrap(True)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        profile_layout.addWidget(self.avatar_label)
        profile_layout.addWidget(self.profile_label)
        profile_layout.addWidget(self.google_status)
        profile_layout.addWidget(self.gamification_label)
        profile_layout.addWidget(self.progress)
        self.layout.addWidget(self.profile_pill)

    def _build_navigation(self) -> None:
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_content = QWidget()
        self.nav_layout = QVBoxLayout(self.nav_content)
        self.nav_layout.setContentsMargins(0, 0, 0, 0)
        self.nav_layout.setSpacing(10)

        for entry in SIDEBAR_STRUCTURE:
            if entry[0] == "page":
                _kind, key, label, icon_name = entry
                self._add_nav_button(self.nav_layout, key, label, icon_name)
            else:
                _kind, group_key, label, icon_name, children = entry
                self._add_group(group_key, label, icon_name, children)

        self.nav_layout.addStretch(1)
        self.nav_scroll.setWidget(self.nav_content)
        self.layout.addWidget(self.nav_scroll, 1)

    def _add_nav_button(self, layout: QVBoxLayout, key: str, label: str, icon_name: str) -> QPushButton:
        button = QPushButton(label)
        button.setProperty("buttonRole", "nav")
        button.setIcon(icon(icon_name))
        button.setIconSize(QSize(20, 20))
        button.setCheckable(True)
        button.setToolTip(label)
        button.clicked.connect(lambda checked=False, k=key: self.navigation_requested.emit(k))
        layout.addWidget(button)
        self.buttons[key] = button
        self.button_labels[key] = label
        return button

    def _add_group(self, group_key: str, label: str, icon_name: str, children: list[tuple[str, str, str]]) -> None:
        group_button = QPushButton(label)
        group_button.setProperty("buttonRole", "group")
        group_button.setIcon(icon(icon_name))
        group_button.setIconSize(QSize(20, 20))
        group_button.setToolTip(label)
        group_button.clicked.connect(lambda checked=False, k=group_key: self.toggle_group(k))
        self.nav_layout.addWidget(group_button)
        self.group_buttons.append((group_button, label))

        body = QFrame()
        body.setObjectName("SubNav")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 0, 0, 0)
        body_layout.setSpacing(8)
        for key, child_label, child_icon in children:
            self._add_nav_button(body_layout, key, child_label, child_icon)
        self.nav_layout.addWidget(body)
        self.group_bodies[group_key] = body
        body.setMaximumHeight(body.sizeHint().height())

    def _google_text(self) -> str:
        if self.services.profile_service.get_profile().privacy_mode:
            return "Dados pessoais ocultos"
        if self.services.google_auth.is_connected():
            return f"Google conectado: {self.services.google_auth.connected_email() or ''}".strip()
        status = self.services.google_auth.status()
        if status == "error":
            return "Google: erro de autenticação"
        return "Google desconectado"

    def refresh_profile(self) -> None:
        profile = self.services.profile_service.get_profile()
        avatar = circular_pixmap(None if profile.privacy_mode else profile.photo_path, 54)
        if avatar.isNull():
            if profile.privacy_mode:
                self.avatar_label.setText("P")
            else:
                self.avatar_label.setText(profile.name[:1].upper() if profile.name else "T")
            self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            self.avatar_label.setText("")
            self.avatar_label.setPixmap(avatar)
        self.profile_label.setText("Perfil privado" if profile.privacy_mode else profile.name)
        self.google_status.setText(self._google_text())
        gamification = self.services.gamification_service.snapshot()
        streaks = gamification.get("streaks", {})
        current_streak = max(streaks.values()) if streaks else 0
        self.gamification_label.setText(
            f"Nivel {gamification['level']} | {gamification['xp']} XP | streak {current_streak}d"
        )
        self.progress.setValue(int(gamification.get("xp_to_next_percent", 0)))
        self.progress.setFormat(f"{gamification.get('xp_into_level', 0)}/100 XP")

    def set_active(self, key: str) -> None:
        for item_key, button in self.buttons.items():
            button.setChecked(item_key == key)
            if item_key == key:
                self._pulse(button)

    def toggle_group(self, group_key: str) -> None:
        body = self.group_bodies[group_key]
        expanded = not self.group_expanded.get(group_key, True)
        self.group_expanded[group_key] = expanded
        target = body.sizeHint().height() if expanded else 0
        body.setVisible(True)
        animation = QPropertyAnimation(body, b"maximumHeight", self)
        animation.setStartValue(body.maximumHeight() if body.maximumHeight() > 0 else body.height())
        animation.setEndValue(target)
        animation.setDuration(180)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.finished.connect(lambda: body.setVisible(expanded))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)

    def _pulse(self, button: QPushButton) -> None:
        animation = QPropertyAnimation(button, b"minimumHeight", self)
        animation.setStartValue(34)
        animation.setEndValue(44)
        animation.setDuration(110)
        animation.setEasingCurve(QEasingCurve.Type.OutBack)
        animation.finished.connect(lambda: button.setMinimumHeight(0))
        animation.start(QPropertyAnimation.DeletionPolicy.DeleteWhenStopped)
