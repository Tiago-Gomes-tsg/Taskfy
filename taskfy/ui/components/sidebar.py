from __future__ import annotations

import json

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget

from taskfy import __version__
from taskfy.ui import motion
from taskfy.ui.components.ambient_player import AmbientPlayer
from taskfy.ui.components.side_blocks import BESIDE, BLOCKS, USUAL, SideBlock, make_block
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    label,
    open_modal,
    scroll_column,
)
from taskfy.ui.dialogs.sidebar_dialog import SidebarDialog
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.image_utils import circular_pixmap
from taskfy.ui.motion import Button

NAVIGATION = [
    (
        "Dia a dia",
        [
            ("dashboard", "Hoje", "home"),
            ("agent", "Agente", "agent"),
            ("tasks", "Tarefas", "tasks"),
            ("calendar", "Calendário", "calendar"),
            ("google", "Agenda e e-mails", "google"),
            ("focus", "Foco", "timer"),
            ("gym", "Academia", "dumbbell"),
            ("money", "Finanças", "wallet"),
            ("github", "GitHub", "branch"),
            ("routines", "Rotinas", "routine"),
            ("reports", "Relatórios", "reports"),
            ("world", "Mundo", "globe"),
        ],
    ),
    (
        "Estudo",
        [
            ("schedule", "Cronograma", "schedule"),
            ("study", "Estudar", "cards"),
            ("notes", "Notas", "note"),
            ("notebooks", "Cadernos", "notebook"),
            ("bookshelf", "Estante", "book"),
            ("cyber", "Cibersegurança", "terminal"),
        ],
    ),
    (
        "Lazer",
        [
            ("music", "Música", "music"),
            ("spotify", "Spotify", "headphones"),
            ("games", "Jogos", "gamepad"),
            ("anime", "Anime", "tv"),
            ("wallpapers", "Papéis de parede", "image"),
        ],
    ),
    (
        "Conexão",
        [
            ("files", "Arquivos", "folder"),
            ("devices", "Aparelhos", "devices"),
            ("remote", "Tela remota", "tv"),
            ("phone", "Celular", "phone"),
            ("live", "Discord e OBS", "broadcast"),
            ("home", "Casa", "lamp"),
        ],
    ),
    (
        "Sistema",
        [
            ("workshop", "Oficina", "convert"),
            ("tools", "Ferramentas", "tools"),
            ("care", "Manutenção", "drive"),
            ("camera", "Câmera", "camera"),
            ("security", "Segurança", "shield"),
            ("evolution", "Autoevolução", "evolution"),
            ("account", "Conta", "profile"),
            ("backup", "Backup", "backup"),
            ("trash", "Lixeira", "delete"),
            ("settings", "Configurações", "settings"),
        ],
    ),
]


GROUP_ICONS = {
    "Dia a dia": "calendar",
    "Estudo": "notebook",
    "Lazer": "gamepad",
    "Conexão": "devices",
    "Sistema": "settings",
}
SETTING = "ui.sidebar"
STANDARD = {
    "pinned": ["dashboard", "agent", "tasks", "calendar", "focus"],
    "blocks": ["music"],
    "follow": True,
    "compact": False,
}
WIDE, NARROW = 232, 76
BLOCKS_SHARE = 0.42  # Of the height. With more blocks than that, they scroll, and the pages stay in sight.
UNFOLD_MS = 140


def read_choice(text: str | None) -> dict:
    """What the user chose for the sidebar. Whatever is missing or no longer exists gets the standard."""
    try:
        saved = json.loads(text or "{}")
    except ValueError:
        saved = {}
    if not isinstance(saved, dict):
        saved = {}
    choice = {key: saved.get(key, value) for key, value in STANDARD.items()}
    pages = [key for _title, entries in NAVIGATION for key, _text, _icon in entries]
    for name, known in (("pinned", pages), ("blocks", list(BLOCKS))):
        chosen = choice[name] if isinstance(choice[name], list) else STANDARD[name]
        choice[name] = [key for key in known if key in chosen]
    for name in ("follow", "compact"):
        choice[name] = bool(choice[name])
    return choice


class GroupButton(Button):
    """The name of a group of pages, with an arrow that tells whether it is open."""

    def __init__(self, title: str):
        super().__init__(title)
        self.open = False

    def set_open(self, opened: bool) -> None:
        self.open = opened
        self.setAccessibleDescription("Aberto" if opened else "Fechado")
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        if self.text():
            painter = QPainter(self)
            place = QRect(self.width() - 24, (self.height() - 14) // 2, 14, 14)
            icon("down" if self.open else "right", "muted").paint(painter, place)


class Sidebar(QFrame):
    navigation_requested = Signal(str)
    task_requested = Signal(int)
    book_requested = Signal(int)
    review_requested = Signal()
    data_changed = Signal()

    def __init__(self, services, audio_controller, agent_state, parent=None):
        super().__init__(parent)
        self.services = services
        self.agent_state = agent_state
        self.choice = read_choice(services.settings_service.get(SETTING))
        self.buttons: dict[str, QPushButton] = {}
        self.groups: dict[str, tuple[GroupButton, QWidget]] = {}
        self.blocks: dict[str, SideBlock] = {}
        self.active = "dashboard"
        self.setObjectName("Sidebar")

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 10)
        root.setSpacing(8)
        root.addWidget(self._build_profile())
        self.navigation, self.pages_column = scroll_column(margins=(0, 0, 0, 0))
        self.pages_column.setSpacing(0)
        root.addWidget(self.navigation, 1)
        self.blocks_area, self.blocks_column = scroll_column(margins=(0, 0, 0, 0))
        self.blocks_area.widget().installEventFilter(self)
        root.addWidget(self.blocks_area)
        self.ambient_player = AmbientPlayer(services, controller=audio_controller)
        root.addWidget(self.ambient_player)
        self.customize_button = button("", self.customize, "edit", tooltip="Personalizar a barra lateral")
        self.narrow_button = button("", self._change_width, "sidebar")
        self.footer = QHBoxLayout()
        self.footer.addWidget(self.customize_button)
        self.footer.addStretch(1)
        self.version = label(__version__, "Muted", wrap=False)
        self.version.setToolTip(f"Versão do Taskfy: {__version__}")
        self.version.setAccessibleName(f"Versão do Taskfy: {__version__}")
        self.footer.addWidget(self.version, 0, Qt.AlignmentFlag.AlignCenter)
        self.footer.addStretch(1)
        self.footer.addWidget(self.narrow_button)
        root.addLayout(self.footer)
        # Without music, the space goes to the list of pages.
        audio_controller.playlist_changed.connect(self._show_player)
        self._arrange()
        self.refresh_profile()

    def _build_profile(self) -> QPushButton:
        # The labels let the mouse through, so the whole block works as one button.
        profile = QPushButton()
        profile.setObjectName("ProfileButton")
        profile.setToolTip("Abrir conta")
        profile.setAccessibleName("Abrir conta")
        profile.setFixedHeight(58)
        profile.clicked.connect(lambda: self.navigation_requested.emit("account"))
        self.avatar_label = QLabel()
        self.avatar_label.setObjectName("Avatar")
        self.avatar_label.setFixedSize(38, 38)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.profile_label = ElidedLabel("", "TaskTitle")
        self.gamification_label = ElidedLabel("", "Muted")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addStretch(1)
        texts.addWidget(self.profile_label)
        texts.addWidget(self.gamification_label)
        texts.addStretch(1)
        layout = QHBoxLayout(profile)
        layout.setContentsMargins(3, 5, 3, 5)
        layout.setSpacing(10)
        layout.addWidget(self.avatar_label)
        layout.addLayout(texts, 1)
        for widget in (self.avatar_label, self.profile_label, self.gamification_label):
            widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        return profile

    # What the user chose

    def _arrange(self) -> None:
        """Build the list of pages again, after a choice."""
        narrow = self.choice["compact"]
        self.setFixedWidth(NARROW if narrow else WIDE)
        self.profile_label.setVisible(not narrow)
        self.gamification_label.setVisible(not narrow)
        self.footer.setDirection(QHBoxLayout.Direction.TopToBottom if narrow else QHBoxLayout.Direction.LeftToRight)
        tip = "Alargar a barra" if narrow else "Estreitar a barra"
        self.narrow_button.setToolTip(tip)
        self.narrow_button.setAccessibleName(tip)
        clear_layout(self.pages_column)
        self.buttons, self.groups = {}, {}
        pinned = self.choice["pinned"]
        for _title, entries in NAVIGATION:
            for key, text, icon_name in entries:
                if key in pinned:
                    self.pages_column.addWidget(self._page_button(key, text, icon_name))
        if pinned:
            self.pages_column.addSpacing(8)
        for title, entries in NAVIGATION:
            if inside := [entry for entry in entries if entry[0] not in pinned]:
                self._add_group(title, inside)
        self.pages_column.addStretch(1)
        self._show_player()
        self.set_active(self.active)

    def _page_button(self, key: str, text: str, icon_name: str) -> Button:
        item = self._nav(Button(text), icon_name)
        item.setCheckable(True)
        item.clicked.connect(lambda _checked=False: self._navigate(key))
        item.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        item.customContextMenuRequested.connect(lambda place: self._page_menu(key, item.mapToGlobal(place)))
        self.buttons[key] = item
        return item

    def _nav(self, item: Button, icon_name: str) -> Button:
        item.setProperty("buttonRole", "nav")
        item.setIcon(icon(icon_name))
        item.setIconSize(QSize(17, 17))
        if self.choice["compact"]:
            item.setToolTip(item.text())
            item.setAccessibleName(item.text())
            item.setText("")
        return item

    def _add_group(self, title: str, entries: list) -> None:
        head = self._nav(GroupButton(title), GROUP_ICONS[title])
        head.clicked.connect(lambda _checked=False: self._unfold(title))
        holder = QWidget()
        column = QVBoxLayout(holder)
        column.setContentsMargins(0 if self.choice["compact"] else 14, 0, 0, 4)
        column.setSpacing(0)
        for entry in entries:
            column.addWidget(self._page_button(*entry))
        holder.hide()
        self.groups[title] = (head, holder)
        self.pages_column.addWidget(head)
        self.pages_column.addWidget(holder)

    def _unfold(self, title: str) -> None:
        """A click opens the group and closes the others. On the open one, it closes it."""
        head, holder = self.groups[title]
        self._open_group("" if head.open else title)
        if not head.open or not motion.on():
            return
        height = holder.sizeHint().height()

        def step(value: float) -> None:
            holder.setMaximumHeight(round(height * value))

        def done() -> None:
            holder.setMaximumHeight(16_777_215)
            self.navigation.ensureWidgetVisible(holder, 0, 0)

        step(0.0)
        motion.tween(holder, UNFOLD_MS, step, done)

    def _open_group(self, wanted: str) -> None:
        for title, (head, holder) in self.groups.items():
            head.set_open(title == wanted)
            holder.setVisible(title == wanted)

    def _page_menu(self, key: str, place: QPoint) -> None:
        pinned = key in self.choice["pinned"]
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        text = "Guardar no grupo" if pinned else "Deixar sempre à vista"
        menu.addAction(icon("down" if pinned else "star"), text, lambda: self.pin(key, not pinned))
        menu.addAction(icon("edit"), "Personalizar a barra lateral", self.customize)
        menu.popup(place)

    def pin(self, key: str, wanted: bool) -> None:
        pinned = [item for item in self.choice["pinned"] if item != key]
        self.choose(self.choice | {"pinned": [*pinned, key] if wanted else pinned})

    def _change_width(self) -> None:
        self.choose(self.choice | {"compact": not self.choice["compact"]})

    def choose(self, choice: dict) -> None:
        self.choice = read_choice(json.dumps(choice))
        self.services.settings_service.set(SETTING, json.dumps(self.choice))
        # The button that asked for this may be one of those that are about to go.
        QTimer.singleShot(0, self, self._arrange)

    def customize(self) -> None:
        dialog = SidebarDialog(NAVIGATION, self.choice, STANDARD)
        overlay = open_modal(self, dialog)

        def save(choice: dict) -> None:
            overlay.close()
            self.choose(choice)

        dialog.cancelled.connect(overlay.close)
        dialog.submitted.connect(save)

    # Blocks

    def _show_player(self) -> None:
        wanted = "music" in self.choice["blocks"] and not self.choice["compact"]
        self.ambient_player.setVisible(wanted and bool(self.ambient_player.controller.playlist))

    def wanted_blocks(self) -> list[str]:
        """The chosen blocks, one that helps on the open page, and the focus while it is running."""
        if self.choice["compact"]:
            return []
        wanted = {key for key in self.choice["blocks"] if key != "music"}
        if self.choice["follow"]:
            wanted.add(BESIDE.get(self.active, USUAL))
            if self.active != "focus" and self.services.focus_service.active_session():
                wanted.add("focus")
        return [key for key in BLOCKS if key in wanted]

    def _show_blocks(self) -> None:
        wanted = self.wanted_blocks()
        for key in wanted:
            if key not in self.blocks:
                self.blocks[key] = block = make_block(key, self.services, self.agent_state)
                block.page_requested.connect(self.navigation_requested)
                block.task_requested.connect(self.task_requested)
                block.book_requested.connect(self.book_requested)
                block.review_requested.connect(self.review_requested)
                block.changed.connect(self.data_changed)
                place = sum(1 for other in BLOCKS if other in self.blocks and list(BLOCKS).index(other) < list(BLOCKS).index(key))
                self.blocks_column.insertWidget(place, block)
        for key, block in self.blocks.items():
            if key in wanted:
                block.refresh()
            block.setVisible(key in wanted)
        self._fit_blocks()

    def _fit_blocks(self) -> None:
        shown = any(not block.isHidden() for block in self.blocks.values())
        self.blocks_area.setVisible(shown)
        if shown:
            self.blocks_column.activate()
            needed = self.blocks_area.widget().sizeHint().height()
            self.blocks_area.setFixedHeight(min(needed, round(self.height() * BLOCKS_SHARE)))

    def eventFilter(self, _watched, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.LayoutRequest:  # A block, or the theme, changed its size.
            self._fit_blocks()
        return False

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_blocks()

    # The open page and the data

    def _navigate(self, key: str) -> None:
        # Clicking the current page would uncheck its button.
        self.buttons[key].setChecked(True)
        self.navigation_requested.emit(key)

    def refresh_profile(self) -> None:
        profile = self.services.profile_service.get_profile()
        avatar = circular_pixmap(None if profile.privacy_mode else profile.photo_path, 38)
        if avatar.isNull():
            self.avatar_label.setText("P" if profile.privacy_mode else (profile.name[:1].upper() or "T"))
        else:
            self.avatar_label.setPixmap(avatar)
        self.profile_label.setText("Perfil privado" if profile.privacy_mode else profile.name)
        data = self.services.gamification_service.snapshot()
        streak = max(data["streaks"].values(), default=0)
        text = f"Nível {data['level']}"
        if streak:
            text += f"  ·  {streak} dia{'s' if streak > 1 else ''}"
        self.gamification_label.setText(text)
        self._show_blocks()

    def set_active(self, key: str) -> None:
        self.active = key
        for item_key, item in self.buttons.items():
            item.setChecked(item_key == key)
        home = next((title for title, (_head, holder) in self.groups.items() if holder.isAncestorOf(self.buttons[key])), "")
        self._open_group(home)
        self._show_blocks()
        # An open group may be longer than the window.
        QTimer.singleShot(0, self, self._show_active)

    def _show_active(self) -> None:
        self.navigation.widget().layout().activate()
        self.navigation.ensureWidgetVisible(self.buttons[self.active], 0, 40)
