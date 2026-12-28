from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError, ValidationError
from taskfy.core.file_validation import is_far
from taskfy.core.models.entities import AgentMessage, AgentProject, AgentThread
from taskfy.core.services.agent_service import ATTACHMENT_LIMIT, FREE, MODES
from taskfy.core.text import fold
from taskfy.core.time_utils import format_moment
from taskfy.integrations.agents.engines import CHATS, ENGINES
from taskfy.integrations.agents.events import Command, PermissionAsked
from taskfy.integrations.agents.limits import name_of, warning
from taskfy.integrations.agents.sessions import Session
from taskfy.integrations.speech.pause import without_call
from taskfy.ui.agent_remote import AgentDoor, RemoteComputer
from taskfy.ui.agent_runner import AgentRunner
from taskfy.ui.agent_state import ERROR, IDLE, LISTENING, SPEAKING, THINKING, WAITING, AgentState
from taskfy.ui.components.agent_eye import AgentEye
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.message_view import AgentText, ErrorText, ToolStep, UserMessage
from taskfy.ui.components.voice_button import VoiceButton
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    filling,
    label,
    last_line,
    open_modal,
    page_layout,
    refills,
    row,
    run_busy,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.motion import Dots
from taskfy.ui.pages.agent_panels import ConnectionsPanel, SpendingPanel
from taskfy.ui.pages.agent_plugins import PluginsPanel
from taskfy.ui.pages.agent_profiles import ProfilesPanel
from taskfy.ui.pages.agent_servers import ServersPanel
from taskfy.ui.pages.deck_panel import show_menu
from taskfy.ui.themes import theme
from taskfy.ui.utils.file_picker import pick_any_files, pick_folder
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

READ_MS = 700  # Before an action can be allowed, so that its card is seen first.
SHOWN = 30  # Messages drawn at first. Long conversations show the rest on request.
LISTED = 6  # Conversations of a project at first, for the same reason.
GROUPS_SETTING = "agent.groups"  # Which projects the person opened and closed in the list.


class Composer(QPlainTextEdit):
    """Enter sends, Shift+Enter breaks the line."""

    submitted = Signal()
    given = Signal(object)  # Files dropped or pasted: (name, path) or (name, bytes).

    def keyPressEvent(self, event) -> None:  # noqa: N802
        enter = event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        if enter and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self.submitted.emit()
            return
        super().keyPressEvent(event)


    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return source.hasImage() or source.hasUrls() or super().canInsertFromMimeData(source)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        # A link to another computer would send it the name and the password proof of who is using Windows.
        files = [Path(url.toLocalFile()) for url in source.urls() if url.isLocalFile() and not url.host()]
        files = [path for path in files if not is_far(path)]
        if files:
            self.given.emit([(path.name, path) for path in files])
        elif source.hasImage() and not source.hasText():
            data = QByteArray()
            buffer = QBuffer(data)
            buffer.open(QIODevice.OpenModeFlag.WriteOnly)
            QImage(source.imageData()).save(buffer, "PNG")
            self.given.emit([("imagem.png", bytes(data))])
        else:
            super().insertFromMimeData(source)


class SessionDialog(QWidget):
    """Conversations with Claude Code that began outside Taskfy, to go on with them here."""

    closed = Signal()
    chosen = Signal(list)

    def __init__(self, sessions: list[Session], place: str, parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedSize(620, 500)
        self.sessions = sessions
        self.wanted: set[str] = set()
        self._filling = False
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar pelo começo da conversa ou pela pasta")
        self.search.setAccessibleName("Buscar conversas")
        self.search.textChanged.connect(self._fill)
        scroll, self.items = scroll_column()
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)
        root.addWidget(label("Trazer conversas", "DialogTitle"))
        root.addWidget(
            label(
                f"São as conversas com o Claude Code feitas {place}, no terminal ou no aplicativo do Claude. O Taskfy"
                " continua em uma cópia, e a original fica como está. As do site claude.ai não ficam no computador e não"
                " podem vir."
            )
        )
        root.addWidget(self.search)
        root.addWidget(scroll, 1)
        self.everything = QCheckBox("Selecionar todas")
        self.everything.clicked.connect(self._choose_all)
        self.bring = button("Trazer", self._bring, "download", primary=True)
        root.addLayout(row(self.everything, 1, button("Fechar", self.closed.emit), self.bring))
        self.initial_focus = self.search
        self._fill()

    def _bring(self) -> None:
        if self.wanted:
            self.chosen.emit([item.id for item in self.sessions if item.id in self.wanted])

    def _found(self) -> list[Session]:
        words = fold(self.search.text()).split()
        return [item for item in self.sessions if all(word in fold(f"{item.title} {item.folder}") for word in words)]

    def _choose_all(self, on: bool) -> None:
        found = {item.id for item in self._found()}
        self.wanted = self.wanted | found if on else self.wanted - found
        self._fill()

    def _choose(self, session_id: str, on: bool) -> None:
        (self.wanted.add if on else self.wanted.discard)(session_id)
        self._count()

    def _count(self) -> None:
        found = {item.id for item in self._found()}
        self.everything.setChecked(bool(found) and found <= self.wanted)
        self.everything.setEnabled(bool(found))
        self.bring.setEnabled(bool(self.wanted))
        self.bring.setText(f"Trazer {len(self.wanted)}" if len(self.wanted) > 1 else "Trazer")

    def _fill(self, *_args) -> None:
        clear_layout(self.items)
        self._count()
        found = self._found()
        for item in found:
            use = QCheckBox()
            use.setAccessibleName(f"Trazer {item.title}")
            use.setChecked(item.id in self.wanted)
            use.toggled.connect(lambda on, chosen=item.id: self._choose(chosen, on))
            when = format_moment(item.updated_at)
            self.items.addWidget(PluginsPanel._line(item.title, when, item.folder, use))
        if not found:
            self.items.addWidget(label("Nada encontrado." if self.sessions else "Nenhuma conversa fora do Taskfy."))
        self.items.addStretch(1)


class CommandDialog(QWidget):
    """Skills and commands of the agent, with a search."""

    closed = Signal()
    chosen = Signal(str)

    def __init__(self, commands: list[Command], parent=None):
        super().__init__(parent)
        self.setObjectName("InlineModal")
        self.setFixedSize(620, 500)
        self.commands = sorted(commands, key=lambda item: item.name)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar skill ou comando")
        self.search.textChanged.connect(self._fill)
        self.search.returnPressed.connect(self._choose_first)
        scroll, self.items = scroll_column()
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)
        root.addWidget(label("Skills e comandos", "DialogTitle"))
        root.addWidget(self.search)
        root.addWidget(scroll, 1)
        root.addLayout(row(1, button("Fechar", self.closed.emit)))
        self.initial_focus = self.search
        self._fill()

    def _found(self) -> list[Command]:
        words = self.search.text().lower().split()
        return [
            item for item in self.commands if all(word in f"{item.name} {item.description}".lower() for word in words)
        ]

    def _fill(self, *_args) -> None:
        clear_layout(self.items)
        found = self._found()
        for item in found:
            frame = QFrame()
            frame.setObjectName("TaskCard")
            texts = QVBoxLayout()
            texts.setSpacing(0)
            texts.addWidget(ElidedLabel(f"/{item.name}", "TaskTitle"))
            texts.addWidget(ElidedLabel(item.description, "Muted"))
            layout = row(texts, button("Usar", lambda name=item.name: self.chosen.emit(name)))
            layout.setStretch(0, 1)
            layout.setContentsMargins(12, 6, 10, 7)
            frame.setLayout(layout)
            self.items.addWidget(frame)
        if not found:
            self.items.addWidget(label("Nada encontrado."))
        self.items.addStretch(1)

    def _choose_first(self) -> None:
        if found := self._found():
            self.chosen.emit(found[0].name)


class PermissionCard(QFrame):
    """What the agent wants to do, in full, and the buttons that allow it or not."""

    answered = Signal(object, str, object)  # PermissionAsked, option id, answers

    def __init__(self, request: PermissionAsked, parent=None):
        super().__init__(parent)
        self.request = request
        self.setObjectName("PermissionCard")
        self.fields: list[tuple[str, list[QCheckBox], QLineEdit]] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 11, 16, 13)
        layout.setSpacing(8)
        self.waiting = label("", "Muted")
        self.waiting.hide()
        self._allow: list[QWidget] = []
        layout.addWidget(label(request.title, "SectionTitle"))
        layout.addWidget(self.waiting)
        if request.detail:
            detail = QPlainTextEdit(request.detail)
            detail.setObjectName("CodeText")
            detail.setReadOnly(True)
            detail.setTabChangesFocus(True)
            detail.setAccessibleName("Detalhes da ação")
            lines = min(9, max(2, request.detail.count("\n") + 1 + len(request.detail) // 110))
            detail.setFixedHeight(lines * detail.fontMetrics().lineSpacing() + 26)
            layout.addWidget(detail)
        if request.questions:
            self._add_questions(layout)
            return
        buttons = row(1)
        # Refusing comes first, so that Tab and a quick Enter do not allow anything by accident.
        for option in sorted(request.options, key=lambda item: item.allow):
            choice = button(
                option.text,
                lambda option_id=option.id: self.answered.emit(request, option_id, None),
                "check" if option.allow else "close",
                primary=option.allow and option is next(item for item in request.options if item.allow),
            )
            if option.allow:
                choice.setEnabled(False)
                self._allow.append(choice)
            buttons.addWidget(choice)
        layout.addLayout(buttons)

    def showEvent(self, event) -> None:  # noqa: N802
        """The second click on the card before this one must not allow what nobody has read."""
        super().showEvent(event)
        QTimer.singleShot(READ_MS, self, self._let_allow)

    def _let_allow(self) -> None:
        for choice in self._allow:
            choice.setEnabled(True)

    def show_waiting(self, count: int) -> None:
        self.waiting.setText("Há mais 1 pedido esperando depois deste." if count == 1 else f"Há mais {count} pedidos esperando depois deste.")
        self.waiting.setVisible(count > 0)

    def _add_questions(self, layout: QVBoxLayout) -> None:
        for question in self.request.questions:
            layout.addWidget(label(question.text, "TaskTitle"))
            boxes = []
            for choice in question.choices:
                box = QCheckBox(choice.replace("&", "&&"))
                box.setProperty("answer", choice)
                boxes.append(box)
                layout.addWidget(box)
            if not question.many:
                for box in boxes:
                    box.toggled.connect(lambda on, me=box, all_=boxes: self._only(me, all_) if on else None)
            other = QLineEdit()
            other.setPlaceholderText("Outra resposta")
            other.setAccessibleName(f"Outra resposta: {question.text}")
            layout.addWidget(other)
            self.fields.append((question.text, boxes, other))
        refuse = button("Não responder", lambda: self.answered.emit(self.request, "deny", None))
        layout.addLayout(row(1, refuse, button("Responder", self._reply, "check", primary=True)))

    @staticmethod
    def _only(chosen: QCheckBox, boxes: list[QCheckBox]) -> None:
        for box in boxes:
            if box is not chosen:
                box.setChecked(False)

    def _reply(self) -> None:
        answers = {}
        for text, boxes, other in self.fields:
            chosen = [box.property("answer") for box in boxes if box.isChecked()]
            if other.text().strip():
                chosen.append(other.text().strip())
            if not chosen:
                toast(self, "Responda todas as perguntas.")
                return
            answers[text] = ", ".join(chosen)
        self.answered.emit(self.request, "allow", answers)


class AgentPage(QWidget):
    """Conversations with AI agents, grouped by project, what they spend and how they connect."""

    data_changed = Signal()
    call_empty = Signal()  # She was called, and nothing was asked.

    def __init__(self, services, state: AgentState | None = None, parent=None):
        super().__init__(parent)
        self.state = state or AgentState(self)
        # These two are of the computer in use, which may be another one of the group.
        self.service = self.local_service = services.agent_service
        self.runner = self.local_runner = AgentRunner(self.service, self)
        self.link = services.link
        self.remotes: dict[str, RemoteComputer] = {}
        self.door = AgentDoor(services, self.local_runner, self)
        self.thread_id: int | None = None
        self.project_id: int | None = None  # Of the conversation that is open or about to start.
        self.engine = ""
        self._agent = ""  # Of the user, for the conversation that is about to start.
        self._mode = "ask"  # For the conversation that is about to start.
        self._light: bool | None = None  # The same. None until the person chooses.
        self._had_text = False  # Whether something was already written in the message box.
        self._opening: int | None = None
        self._views: dict[int, ToolStep] = {}
        self._writing: AgentText | None = None
        self._cards: list[PermissionCard] = []
        self._following = True
        self._aloud = False  # The question was spoken, so the answer is too.
        self._called = False  # She was called by voice, maybe with the window closed.
        self.voice = VoiceButton(services.voice_service)
        self._voice_shown = IDLE  # What the eye was told.
        self._shown_threads: tuple = ()
        self._groups = self._read_groups()
        self._turned = ""  # The list is drawn again, and the keyboard stays on the project that was opened or closed.
        self._whole: set[str] = set()  # Projects that show all their conversations.
        self._listen(True)
        self.local_runner.removed.connect(self._changed_elsewhere)
        # The agent may have created or completed tasks.
        self.local_runner.finished.connect(lambda _thread_id, _by_itself: self.data_changed.emit())
        QApplication.instance().aboutToQuit.connect(self.local_runner.close_all)

        self.tabs = tab_bar(
            (
                ("chat", "Conversas", "agent"),
                ("profiles", "Agentes", "profile"),
                ("plugins", "Plugins", "tools"),
                ("servers", "MCP", "globe"),
                ("spending", "Gastos", "wallet"),
                ("connections", "Conexões", "devices"),
            ),
            self.show_tab,
        )
        self.panels = {
            "chat": self._build_chat(),
            "profiles": ProfilesPanel(self.service.profiles),
            "spending": SpendingPanel(self.service),
            "plugins": PluginsPanel(self.service.plugins),
            "servers": ServersPanel(self.service),
            "connections": ConnectionsPanel(self.service, services.voice_service),
        }
        self.panels["servers"].changed.connect(lambda: self.local_runner.close_idle(engine="claude"))
        self.panels["connections"].reopen.connect(lambda: self.local_runner.close_idle(engine="claude"))
        self.panels["spending"].checked.connect(self.local_runner.tell_limits)
        self.local_runner.limits_changed.connect(self._show_limits)
        self.panels["plugins"].changed.connect(lambda: self.local_runner.close_idle(engine="claude"))
        self.panels["profiles"].changed.connect(lambda: self.local_runner.close_idle(engine="claude"))
        self.panels["profiles"].talk.connect(self.talk_to)
        self.panels["connections"].changed.connect(self._connections_changed)
        self._ahead = QTimer(self)
        self._ahead.setSingleShot(True)
        self._ahead.setInterval(400)  # After the page is drawn, and once for several choices.
        self._ahead.timeout.connect(self._open_ahead)
        self.stack = QStackedWidget()
        for panel in self.panels.values():
            self.stack.addWidget(panel)
        root = page_layout(self, "Agente", *self.tabs.values())
        root.addWidget(self.stack, 1)
        self.new_conversation()

    # Building

    def _build_chat(self) -> QWidget:
        page = QWidget()
        side, side_layout = card()
        side.setFixedWidth(265)
        side_layout.setContentsMargins(12, 12, 8, 12)
        self.computer_combo = self._combo("Computador", self._computer_chosen)
        self.computer_combo.setMaximumWidth(250)
        side_layout.addWidget(self.computer_combo)
        side_layout.addWidget(button("Nova conversa", self.new_conversation, "plus", primary=True))
        self.thread_search = QLineEdit()
        self.thread_search.setPlaceholderText("Buscar conversa")
        self.thread_search.setAccessibleName("Buscar conversa")
        self.thread_search.setClearButtonEnabled(True)
        self.thread_search.textChanged.connect(lambda: self._refresh_threads())
        side_layout.addWidget(self.thread_search)
        self.fold_all = button("Recolher tudo", self._fold_all, "up")
        self.fold_all.setProperty("buttonRole", "nav")
        side_layout.addWidget(self.fold_all)
        scroll, self.threads = scroll_column()
        self.threads.setSpacing(2)
        side_layout.addWidget(scroll, 1)
        self.eye = AgentEye(self.state, line=7)
        self.eye.setFixedHeight(132)
        self.eye.hide()  # The conversation shows it. Before one, the big one is in the middle.
        side_layout.addWidget(self.eye)
        self.limits = label("", "Muted")
        self.limits.setAccessibleName("Limites do seu plano")
        side_layout.addWidget(self.limits)
        side_layout.addWidget(button("Novo projeto", lambda: self.edit_project(None), "folder"))
        side_layout.addWidget(
            button("Trazer conversas", self.show_sessions, "download", tooltip="Continuar aqui conversas do Claude Code")
        )

        self.title = ElidedLabel("", "SectionTitle")
        self.more = button("", self._show_thread_menu, "more", tooltip="Opções da conversa")
        self.engine_combo = self._combo("IA", self._engine_chosen)
        self.model_combo = self._combo("Modelo", self._model_chosen)
        self.agent_combo = self._combo("Agente", self._agent_chosen)
        self.mode_combo = self._combo("Permissões", self._mode_chosen)
        self.light_combo = self._combo("Leve: responde mais rápido e gasta menos. Completa: com skills, plugins, conectores e comandos", self._light_chosen)
        self.light_combo.setAccessibleName("Leve ou completa")
        self.light_combo.addItem("Leve", True)
        self.light_combo.addItem("Completa", False)
        # What the conversation runs on goes beside its title, so nothing is cut in a small window.
        header = row(self.title, self.engine_combo, self.model_combo, self.light_combo, self.more)
        for index, weight in enumerate((3, 2, 2)):
            header.setStretch(index, weight)
        self.scroll, self.messages = scroll_column()
        self.messages.setSpacing(10)
        bar = self.scroll.verticalScrollBar()
        bar.rangeChanged.connect(lambda _low, high: bar.setValue(high) if self._following else None)
        bar.valueChanged.connect(self._scrolled)
        self.permissions = QVBoxLayout()
        self.limit_note = label("", "GroupTitle")
        self.limit_note.setProperty("tone", "danger")
        self.limit_note.setAccessibleName("Aviso do limite do plano")
        self.limit_note.hide()
        self.reserve_button = button("Perguntar para a reserva", self._use_reserve, "branch")
        self.reserve_button.hide()
        self.status = label()
        self.status.setAccessibleName("Situação")
        self.dots = Dots()
        self.composer = Composer()
        self.composer.setFixedHeight(76)
        self.composer.setTabChangesFocus(True)
        self.composer.setAccessibleName("Mensagem")
        self.composer.submitted.connect(self.send)
        self.composer.given.connect(self._attach)
        self.composer.textChanged.connect(self._writing_started)
        self.attach_button = button("", self.pick_attachments, "upload", tooltip="Anexar arquivos")
        self._files: list[tuple[str, str]] = []  # Name and path of what goes with the next message.
        self.files_line = QWidget()
        self.files_layout = row(spacing=6)
        self.files_layout.setContentsMargins(0, 0, 0, 0)
        self.files_line.setLayout(self.files_layout)
        self.files_line.hide()
        self.skills_button = button("", lambda: self.show_commands(), "list", tooltip="Skills e comandos")
        self.send_button = button("Enviar", self.send, "right", primary=True)
        self.stop_button = button("Parar", self._stop, "stop")
        self.voice.heard.connect(self._heard)
        self.voice.changed.connect(self._voice_changed)
        self.voice.speaker.level.connect(self.state.level)
        self.voice.failed.connect(lambda: self.state.show(ERROR, agent=self.engine, source="voice"))
        self.voice_level = QProgressBar()
        self.voice_level.setTextVisible(False)
        self.voice_level.setFixedHeight(6)
        self.voice_level.setAccessibleName("Volume da sua voz")
        self.voice_level.hide()
        for keys, action in (("Ctrl+Space", self._talk), ("Esc", self.voice.cancel)):
            shortcut = QShortcut(QKeySequence(keys), page)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            shortcut.activated.connect(action)
        self.mode_combo.setMinimumWidth(190)
        self.agent_combo.setMinimumWidth(175)
        self.light_combo.setMinimumWidth(120)
        choices = row(self.agent_combo, self.mode_combo, self.skills_button, self.attach_button, 1)
        choices.addWidget(self.voice)
        choices.addWidget(self.stop_button)
        choices.addWidget(self.send_button)

        right = QVBoxLayout()
        right.setSpacing(8)
        right.addLayout(header)
        right.addWidget(self.scroll, 1)
        right.addLayout(self.permissions)
        situation = row(self.dots, self.status, spacing=6)
        situation.setStretch(1, 1)
        right.addLayout(situation)
        right.addLayout(row(self.reserve_button, 1))
        right.addWidget(self.limit_note)
        right.addWidget(self.voice_level)
        right.addWidget(self.files_line)
        right.addWidget(self.composer)
        right.addLayout(choices)
        body = row(side, right, spacing=16)
        body.setStretch(1, 1)
        body.setContentsMargins(0, 0, 0, 0)
        page.setLayout(body)
        return page

    @staticmethod
    def _combo(name: str, chosen) -> QComboBox:
        combo = QComboBox()
        combo.setAccessibleName(name)
        combo.setToolTip(plain_tip(name))
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(5)
        combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        combo.setMaximumWidth(215)
        combo.activated.connect(chosen)
        return combo

    # Navigation

    def refresh(self) -> None:
        self.show_tab(next(key for key, panel in self.panels.items() if panel is self.stack.currentWidget()))

    def show_tab(self, key: str) -> None:
        check_tab(self.tabs, key)
        self.stack.setCurrentWidget(self.panels[key])
        if key != "chat":
            self.panels[key].refresh()
            return
        self._refresh_computers()
        if self.thread_id and not self._thread():
            self.new_conversation()  # Deleted by a restored backup or by another device.
        self._refresh_threads()
        self._refresh_controls()

    def _connections_changed(self) -> None:
        if not self.thread_id:
            self.engine = ""
            self._show_welcome()
        self.data_changed.emit()

    def on_screen(self, thread_id: int) -> bool:
        """Whether the user is looking at this conversation of this computer."""
        here = self.runner is self.local_runner and self.thread_id == thread_id
        return here and self.isVisible() and self.window().isActiveWindow()

    # Computers of the group

    @property
    def remote(self) -> RemoteComputer | None:
        return self.runner if isinstance(self.runner, RemoteComputer) else None

    def _listen(self, on: bool) -> None:
        for signal, slot in (
            (self.runner.message_added, self._message_added),
            (self.runner.message_changed, self._message_changed),
            (self.runner.text_changed, self._text_changed),
            (self.runner.state_changed, self._state_changed),
            (self.runner.finished, self._turn_ended),
            (self.runner.replaced, self._replaced),
        ):
            signal.connect(slot) if on else signal.disconnect(slot)

    def _refresh_computers(self) -> None:
        computers = [device for device in self.link.devices() if device.kind == "computer"]
        current = self.remote.device_id if self.remote else ""
        self.computer_combo.clear()
        self.computer_combo.addItem("Este computador", "")
        for device in computers:
            self.computer_combo.addItem(device.name, device.device_id)
        found = self.computer_combo.findData(current)
        self.computer_combo.setCurrentIndex(max(0, found))
        self.computer_combo.setVisible(bool(computers))
        if found < 0:
            self.use_computer("")

    def _computer_chosen(self) -> None:
        self.use_computer(self.computer_combo.currentData(), self.computer_combo.currentText())

    def use_computer(self, device_id: str, name: str = "") -> None:
        if device_id == (self.remote.device_id if self.remote else ""):
            return
        self._listen(False)
        self._drop_files()  # They were sent to the other computer.
        if self.remote:
            self.remote.close_all()
        if device_id:
            remote = self.remotes.get(device_id)
            if not remote:
                remote = RemoteComputer(self.link, device_id, name, self.isVisible, self)
                remote.loaded.connect(lambda: self._remote_loaded(remote))
                remote.failed.connect(lambda error: toast(self, last_line(error, "O pedido não foi concluído.")))
                self.remotes[device_id] = remote
            self.service = self.runner = remote
        else:
            self.service, self.runner = self.local_service, self.local_runner
        self._listen(True)
        self.new_conversation()
        if self.remote:
            self.remote.watch(None)
            self.remote.open()

    def _remote_loaded(self, remote: RemoteComputer) -> None:
        if remote is not self.remote:
            return
        self._refresh_threads()
        if self.thread_id:
            self._refresh_controls()
        else:
            self._show_welcome()

    def _changed_elsewhere(self) -> None:
        """Another device deleted or renamed something of this computer."""
        if self.remote:
            return
        if self.thread_id and not self._thread():
            self.new_conversation()
        self._refresh_threads()

    # List of conversations

    def _refresh_threads(self) -> None:
        by_project: dict[int | None, list[AgentThread]] = {}
        words = fold(self.thread_search.text()).split()
        projects = self.service.list_projects()
        names = {project.id: project.name for project in projects}
        everything = self.service.list_threads()
        for thread in everything:
            if all(word in fold(f"{thread.title} {names.get(thread.project_id, '')}") for word in words):
                by_project.setdefault(thread.project_id, []).append(thread)
        if words:
            projects = [project for project in projects if project.id in by_project]
        # The one used last comes first, in the list and in each project.
        groups = [(project, by_project.get(project.id, [])) for project in projects]
        if None in by_project:
            groups.append((None, by_project[None]))
        groups.sort(key=lambda group: group[1][0].updated_at if group[1] else group[0].created_at, reverse=True)
        self._keys = [self._group_key(project.id if project else None) for project, _items in groups]
        opened = [bool(words) or self._is_open(key) for key in self._keys]
        self.fold_all.setVisible(len(groups) > 1 and not words)
        self.fold_all.setText("Recolher tudo" if any(opened) else "Abrir tudo")
        self.fold_all.setIcon(icon("up" if any(opened) else "down"))
        latest = everything[0].id if everything else None
        self.thread_search.setVisible(bool(words) or len(everything) > 5)
        # Working agents report many times a second, and most reports do not change this list.
        shown = (
            self.runner,
            theme.color("text"),
            self.thread_id,
            [project for project, _items in groups],
            words,
            opened,
            set(self._whole),
            [
                (item.id, item.title, item.project_id, format_moment(item.updated_at), self._thread_state(item.id))
                for _project, items in groups
                for item in items
            ],
        )
        if shown == self._shown_threads:
            return
        self._shown_threads = shown
        with filling(self.threads):
            clear_layout(self.threads)
            for (project, items), is_open in zip(groups, opened, strict=True):
                self._add_group(project, items, is_open, bool(words), latest)
            if words and not by_project:
                self.threads.addWidget(label("Nenhuma conversa encontrada."))
            self.threads.addStretch(1)

    def _read_groups(self) -> dict[str, bool]:
        try:
            saved = json.loads(self.local_service.settings.get(GROUPS_SETTING) or "{}")
        except ValueError:
            saved = {}
        return {key: value for key, value in saved.items() if isinstance(value, bool)} if isinstance(saved, dict) else {}

    def _group_key(self, project_id: int | None) -> str:
        """Each computer has its own projects."""
        return f"{self.remote.device_id if self.remote else ''}/{project_id or 0}"

    def _is_open(self, key: str) -> bool:
        """Until the person chooses, only the project used last is open."""
        return self._groups.get(key, key == self._keys[0])

    def _fold(self, keys: list[str], is_open: bool) -> None:
        self._groups |= dict.fromkeys(keys, is_open)
        self.local_service.settings.set(GROUPS_SETTING, json.dumps(self._groups))
        self._refresh_threads()

    def _turn(self, key: str, is_open: bool) -> None:
        self._turned = key
        self._fold([key], is_open)
        self._turned = ""

    def _fold_all(self) -> None:
        self._fold(self._keys, not any(map(self._is_open, self._keys)))

    def _show_group(self, project_id: int | None) -> None:
        """A conversation that opens is seen in the list."""
        key = self._group_key(project_id)
        if not self._groups.get(key):
            self._fold([key], True)

    def _show_whole(self, key: str) -> None:
        self._whole.add(key)
        self._refresh_threads()

    def _add_group(
        self, project: AgentProject | None, threads: list[AgentThread], is_open: bool, searching: bool, latest: int | None
    ) -> None:
        name, key = project.name if project else "Sem projeto", self._group_key(project.id if project else None)
        about = f"{len(threads)} conversa{'' if len(threads) == 1 else 's'}" if threads else "Nenhuma conversa"
        if threads and not is_open:
            about += f" · {format_moment(threads[0].updated_at)}"
        states = {self._thread_state(item.id) for item in threads}
        state = next((item for item in ("Sua vez", "Escrevendo") if item in states), "") if not is_open else ""
        title = self._line_button(
            ElidedLabel(name, "TaskTitle"), about, state, lambda: self._turn(key, not is_open), "down" if is_open else "right"
        )
        title.setAccessibleName(f"{name}, {about}, {'aberto' if is_open else 'recolhido'}{f', {state}' if state else ''}")
        title.setEnabled(not searching)  # A search opens every project that has something.
        header = row(title, spacing=2)
        header.setStretch(0, 1)
        if project:
            new = button(
                "", lambda: self.new_conversation(project.id), "plus", tooltip=f"Nova conversa em {project.name}"
            )
            more = button("", lambda: self._show_project_menu(project, more), "more", tooltip=f"Opções de {name}")
            header.addWidget(new)
            header.addWidget(more)
        holder = QWidget()
        header.setContentsMargins(0, 4, 0, 0)
        holder.setLayout(header)
        self.threads.addWidget(holder)
        if key == self._turned:
            title.setFocus()
        if not is_open:
            return
        whole = searching or key in self._whole or len(threads) <= LISTED + 1
        shown = [item for index, item in enumerate(threads) if whole or index < LISTED or item.id == self.thread_id]
        for thread in shown:
            self.threads.addWidget(self._thread_button(thread, thread.id == latest))
        if left := len(threads) - len(shown):
            more_of_it = button(f"Mostrar mais {left}", lambda: self._show_whole(key), "down")
            more_of_it.setProperty("buttonRole", "nav")
            more_of_it.setAccessibleName(f"Mostrar mais {left} conversas de {name}")
            self.threads.addWidget(more_of_it)

    def _thread_state(self, thread_id: int) -> str:
        return "Sua vez" if self.runner.waiting(thread_id) else "Escrevendo" if self.runner.busy(thread_id) else ""

    def _thread_button(self, thread: AgentThread, latest: bool) -> QWidget:
        state, title = self._thread_state(thread.id), ElidedLabel(thread.title)
        when = f"{'Mais recente · ' if latest else ''}{format_moment(thread.updated_at)}"
        chosen = thread.id == self.thread_id
        item = self._line_button(title, when, state, lambda: self.open_thread(thread.id), chosen=chosen)
        item.setAccessibleName(", ".join(filter(None, (thread.title, when, state))))
        return item

    @staticmethod
    def _line_button(title: ElidedLabel, detail: str, state: str, callback, icon_name: str = "", *, chosen: bool = False) -> QPushButton:
        """Two lines of text that work as one button, because what is inside lets the mouse through."""
        item = QPushButton()
        item.setProperty("buttonRole", "nav")
        item.setCheckable(chosen)
        item.setChecked(chosen)
        item.setStyleSheet("QPushButton { min-height: 34px; }")  # The theme sets the height of a line with one text.
        item.clicked.connect(lambda: (item.setChecked(chosen), callback()))
        below = ElidedLabel(detail, "Muted")
        if chosen:
            for part in (title, below):
                part.setStyleSheet(f"color: {theme.color('on_primary')};")
        texts = QVBoxLayout()
        texts.setSpacing(0)
        texts.addWidget(title)
        texts.addWidget(below)
        inside: list[QWidget] = [title, below]
        layout = QHBoxLayout(item)
        layout.setSpacing(6)
        # What belongs to a project starts further in than its name.
        layout.setContentsMargins(4 if icon_name else 26, 0, 8, 0)
        if icon_name:
            arrow = QLabel()
            arrow.setPixmap(icon(icon_name, "muted").pixmap(QSize(16, 16)))
            layout.addWidget(arrow, 0, Qt.AlignmentFlag.AlignVCenter)
            inside.append(arrow)
        layout.addLayout(texts, 1)
        if state:
            badge = label(state, "Badge", wrap=False)
            badge.setProperty("state", "warn" if state == "Sua vez" else "")
            layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
            inside.append(badge)
        for part in inside:
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        return item

    def _show_project_menu(self, project: AgentProject, anchor: QWidget) -> None:
        actions = [
            ("Editar projeto", "edit", lambda: self.edit_project(project)),
            ("Escolher pasta", "folder", lambda: self.choose_folder(project)),
            ("Excluir projeto", "delete", lambda: self.confirm_delete_project(project)),
        ]
        if self.remote:
            del actions[1]  # The folders of the other computer cannot be browsed from here.
        show_menu(self, anchor, actions)

    def edit_project(self, project: AgentProject | None) -> None:
        def save(values: dict) -> None:
            saved = self.service.save_project(
                project.id if project else None,
                values["name"],
                values["folder"],
                values["instructions"],
                values["agent"],
            )
            if self.remote:
                toast(self, f"Projeto enviado para {self.remote.name}.")
            elif project:
                self.runner.close_idle(project=saved.id)
                self._refresh_threads()
            else:
                self.new_conversation(saved.id)

        open_form(
            self,
            "Editar projeto" if project else "Novo projeto",
            [
                Field("name", "Nome", project.name if project else "", limit=80),
                Field(
                    "folder", "Pasta", project.folder if project else "", limit=400, hint="Onde o agente trabalha"
                ),
                Field(
                    "instructions",
                    "Instruções",
                    project.instructions if project else "",
                    kind="text",
                    hint="O que o agente deve saber em todas as conversas deste projeto",
                ),
                Field(
                    "agent",
                    "Agente",
                    project.agent if project else "",
                    kind="choice",
                    options=tuple((name, key) for key, name in self._agents(project.agent if project else "")),
                ),
            ],
            save,
            "Salvar" if project else "Criar",
        )

    def choose_folder(self, project: AgentProject) -> None:
        if folder := pick_folder(self, "Pasta do projeto", project.folder):
            self.service.save_project(project.id, project.name, str(folder), project.instructions)
            self.runner.close_idle(project=project.id)
            toast(self, f"{project.name} usa agora a pasta {folder.name}.")

    def confirm_delete_project(self, project: AgentProject) -> None:
        def delete() -> None:
            self.runner.close_project(project.id)
            self.service.delete_project(project.id)
            if self.project_id == project.id:
                self.new_conversation()
            self._refresh_threads()

        confirm(
            self,
            "Excluir projeto?",
            f"“{project.name}” e as conversas dele saem do Taskfy. A pasta e os arquivos ficam onde estão.",
            "Excluir",
            delete,
        )

    # One conversation

    def _thread(self) -> AgentThread | None:
        try:
            return self.service.get_thread(self.thread_id) if self.thread_id else None
        except TaskfyError:
            return None

    def new_conversation(self, project_id: int | None = None) -> None:
        self.thread_id, self.project_id = None, project_id
        project = next((item for item in self.service.list_projects() if item.id == project_id), None)
        self._agent = project.agent if project else ""
        self.engine = ""
        # What was allowed in the last conversation stays there.
        self._mode, self._light = self.service.start_mode(), None
        self._be_silent()
        if self.remote:
            self.remote.watch(None)
        self._show_welcome()
        self._refresh_threads()
        self.composer.setFocus()

    def _show_welcome(self) -> None:
        self._clear_messages()
        self.eye.hide()
        installed = self.service.installed_engines()
        if not self.engine:
            self.engine = self.service.default_engine() if installed else ""
        if self.remote and not self.remote.ready:
            problem = self.remote.problem
            empty = EmptyState(
                f"Agente de {self.remote.name}", problem or "Conectando…", "Tentar de novo" if problem else "", projection=False
            )
            empty.action_requested.connect(self.remote.poll)
        elif installed:
            project = next((item for item in self.service.list_projects() if item.id == self.project_id), None)
            agent = dict(self._agents(self._agent))[self._agent] if self._agent and self.engine == "claude" else ""
            place = f" Eu trabalho na pasta {project.folder}." if project and project.folder else ""
            empty = EmptyState(
                f"Conversa com {agent}" if agent else f"Nova conversa em {project.name}" if project
                else f"Sou a {self.state.name}. O que vamos fazer?",
                f"Peça para tocar uma música, abrir um programa, estudar um Caderno ou organizar o dia.{place}"
                " Antes de apagar, fechar ou enviar algo, eu peço a sua confirmação.",
                projection=False,
            )
        elif self.remote:
            empty = EmptyState("Nenhuma IA conectada", f"Conecte uma IA em {self.remote.name}, em Agente, Conexões.", projection=False)
        else:
            empty = EmptyState(
                "Conecte uma IA",
                "Use a assinatura que você já tem, como a do Claude, ou o Hermes com um modelo à sua escolha.",
                "Abrir Conexões",
                projection=False,
            )
            empty.action_requested.connect(lambda: self.show_tab("connections"))
        eye = AgentEye(self.state, line=11)
        eye.setFixedHeight(230)
        self._following = False  # A small window shows the top, where the eye is.
        self.messages.addWidget(eye)
        self.messages.addWidget(empty)
        self.messages.addStretch(1)
        self._refresh_controls()

    def open_thread(self, thread_id: int) -> None:
        self._be_silent()
        self.thread_id = thread_id
        thread = self._thread()
        if not thread:
            self.new_conversation()
            return
        self.project_id, self.engine = thread.project_id, thread.engine
        self._show_messages(self.service.list_messages(thread_id), SHOWN)
        if (live := self.runner.get(thread_id)) and live.text:
            self._text_changed(thread_id, live.text)
        if self.remote:
            self.remote.watch(thread_id)
        self._show_group(thread.project_id)
        self._refresh_threads()
        self._refresh_controls()
        self.composer.setFocus()

    def _clear_messages(self) -> None:
        clear_layout(self.messages)
        self._views.clear()
        self._writing = None
        self._following = True

    @refills(lambda self: self.messages)
    def _show_messages(self, messages: list[AgentMessage], limit: int) -> None:
        self._clear_messages()
        if (hidden := len(messages) - limit) > 0:
            self.messages.addWidget(
                button(f"Mostrar mais {hidden} anteriores", lambda: self._show_messages(messages, len(messages)))
            )
        self.messages.addStretch(1)
        for message in messages[-limit:]:
            self._add_view(message)

    def _add_view(self, message: AgentMessage) -> None:
        if message.role == "user":
            view: QWidget = UserMessage(message)
        elif message.role == "agent":
            view = AgentText(ENGINES[self.engine].name, message.text, message.detail)
        elif message.role == "tool":
            view = self._views[message.id] = ToolStep(message)
        else:
            view = ErrorText(message)
        self.messages.addWidget(view)

    def _scrolled(self, value: int) -> None:
        # Someone reading above is not dragged back down by new text.
        self._following = value >= self.scroll.verticalScrollBar().maximum() - 40

    def _refresh_controls(self) -> None:
        thread = self._thread()
        self.title.setText(thread.title if thread else "Nova conversa")
        self.more.setVisible(bool(thread))
        engines = [self.engine] if thread else self.service.installed_engines()
        self.engine_combo.clear()
        for key in engines:
            self.engine_combo.addItem(ENGINES[key].name, key)
        self.engine_combo.setCurrentIndex(self.engine_combo.findData(self.engine))
        self.engine_combo.setEnabled(not thread and len(engines) > 1)
        self._fill_models(thread.model if thread else "")
        self._fill_agents(thread.agent if thread else self._agent)
        self._fill_modes(thread.mode if thread else self._mode)
        self._fill_light()
        self._show_limits()
        self._refresh_state()

    def _fill_modes(self, chosen: str) -> None:
        modes = self.service.modes(self.engine or "claude")
        self.mode_combo.clear()
        for key, text in modes.items():
            self.mode_combo.addItem(text, key)
        if chosen == FREE and chosen not in modes:  # Turned on in the other computer.
            self.mode_combo.addItem(MODES[FREE], FREE)
        self.mode_combo.setCurrentIndex(max(0, self.mode_combo.findData(chosen)))

    def _is_light(self) -> bool:
        """Of the conversation on screen, or of the one that is about to start."""
        if thread := self._thread():
            return bool(thread.light)
        usual = self.service.starts_light(self.project_id, self.engine, self._agent)
        return bool(usual if self._light is None or usual is None else self._light)

    def _fill_light(self) -> None:
        # The user's own agents bring their own skills and tools.
        agent = thread.agent if (thread := self._thread()) else self._agent
        known = self.service.starts_light() is not None
        self.light_combo.setVisible(self.engine == "claude" and not agent and known)
        self.light_combo.setCurrentIndex(self.light_combo.findData(self._is_light()))
        self._ahead.start()

    def _light_chosen(self) -> None:
        light = self.light_combo.currentData()
        if light == self._is_light():
            return
        if self.thread_id:
            try:
                self.runner.set_light(self.thread_id, light)
            except TaskfyError as exc:
                toast(self, str(exc))
        else:
            self._light = light
        self._fill_light()

    def _open_ahead(self) -> None:
        """Open Claude while the person thinks of what to write. Nothing is sent before the message."""
        if self.thread_id or not self.isVisible() or self.engine != "claude" or not self.service.claude_program():
            return
        self.runner.get_ready(
            self.project_id, self.engine, self.model_combo.currentData() or "", self.mode_combo.currentData(), self._agent, self._is_light()
        )

    def _writing_started(self) -> None:
        before, self._had_text = self._had_text, bool(self.composer.toPlainText())
        if self._had_text and not before and self.thread_id and self.engine == "claude":
            self.runner.open_early(self.thread_id)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._ahead.start()

    def _show_limits(self) -> None:
        found = self.service.plan_limits() if self.engine in {"", "claude"} else []
        short = {"five_hour": "5 horas", "seven_day": "Semana"}
        self.limits.setText("  ·  ".join(f"{short[item.kind]}: {item.percent:.0f}%" for item in found if item.kind in short))
        self.limits.setToolTip(plain_tip("\n".join(f"{name_of(item)}: {item.percent:.0f}% usado" for item in found)))
        self.limits.setVisible(bool(self.limits.text()))
        near = " ".join(filter(None, map(warning, found)))
        self.limit_note.setText(near)
        self.limit_note.setVisible(bool(near))

    def _agents(self, chosen: str = "") -> list[tuple[str, str]]:
        """Id and name of each agent. The one of Taskfy itself has no id."""
        found = [("", self.state.name), *((item.id, item.title) for item in self.service.list_profiles())]
        return found if chosen in dict(found) else [*found, (chosen, "Agente removido")]

    def _fill_agents(self, chosen: str) -> None:
        self.agent_combo.clear()
        for key, name in self._agents(chosen):
            self.agent_combo.addItem(name, key)
        self.agent_combo.setCurrentIndex(self.agent_combo.findData(chosen))
        self.agent_combo.setVisible(self.engine == "claude" and self.agent_combo.count() > 1)

    def _fill_models(self, chosen: str) -> None:
        models = self.service.offer(self.engine)[0] if self.engine else []
        self.model_combo.clear()
        if not any(value == "default" for value, _name in models):
            self.model_combo.addItem("Modelo padrão", "")
        for value, name in models:
            self.model_combo.addItem(name, value)
        if chosen and self.model_combo.findData(chosen) < 0:
            self.model_combo.addItem(chosen, chosen)
        self.model_combo.setCurrentIndex(max(0, self.model_combo.findData(chosen)))
        self.model_combo.setEnabled(self.model_combo.count() > 1)

    def _tell_state(self, live, busy: bool) -> None:
        """The eye takes the shape of the agent in use. The local one is told by `agent_state.follow`."""
        doing = IDLE
        if self.remote and busy:
            doing = WAITING if live.asked else SPEAKING if live.text else THINKING
        self.state.show(doing, agent=self.engine, source="page")

    def _refresh_state(self) -> None:
        live = self.runner.get(self.thread_id) if self.thread_id else None
        busy = bool(live and live.busy)
        self._tell_state(live, busy)
        self.eye.setVisible(bool(self.thread_id))
        self.stop_button.setVisible(busy)
        # One button to send at a time.
        self.send_button.setVisible(not busy and self.voice.state not in {"listening", "thinking"})
        for widget in (self.composer, self.send_button, self.skills_button, self.attach_button, self.mode_combo, self.voice):
            widget.setEnabled(bool(self.engine))
        for widget in (self.skills_button, self.attach_button):
            widget.setVisible(self.engine not in CHATS)
        reserve = self.runner.offered(self.thread_id) if self.thread_id and not busy else ""
        self.reserve_button.setText(f"Usar {ENGINES[reserve].name if reserve in ENGINES else reserve} nesta pergunta")
        self.reserve_button.setVisible(bool(reserve))
        name = ENGINES[self.engine].name if self.engine else ""
        self.composer.setPlaceholderText(
            f"Mensagem para {name}. Enter envia, Shift+Enter quebra a linha." if name else "Conecte uma IA primeiro."
        )
        if self.voice.note:
            text = self.voice.note
        elif self.remote and self.remote.problem:
            text = self.remote.problem if self.thread_id else ""
        elif busy and live.asked:
            text = "Esperando a sua resposta."
        elif busy and live.opening:
            text = f"Abrindo {name}…"
        elif busy:
            text = "Trabalhando…"
        else:
            text = ""
        self.status.setText(text)
        self.status.setVisible(bool(text))
        self.dots.setVisible(busy and bool(text) and not live.asked)
        self._refresh_permissions(live.asked if live else [])

    def _refresh_permissions(self, asked: list[PermissionAsked]) -> None:
        # One at a time, oldest first. The card stays as it is while its request waits.
        if [item.request for item in self._cards] == asked[:1]:
            for item in self._cards:
                item.show_waiting(len(asked) - 1)
            return
        clear_layout(self.permissions)
        self._cards = [PermissionCard(request) for request in asked[:1]]
        for item in self._cards:
            item.answered.connect(self._answered)
            if self._aloud:
                self.voice.say(f"Preciso da sua confirmação na tela: {item.request.title}")
            self.permissions.addWidget(item)
            item.show_waiting(len(asked) - 1)

    # Voice

    def _talk(self) -> None:
        self._called = False
        if self.voice.isEnabled():
            self.voice.press()

    def called(self, before: bytes) -> str:
        """She was called by voice from anywhere. Returns the reason when she cannot hear."""
        if self.voice.state == "speaking":
            self.voice.speaker.hush()
        if self.voice.state:
            return "Já estou ocupada com outra fala."
        self._called = True
        if not self.voice.service.ready():
            return "Falta baixar o reconhecimento de voz, em Conexões."
        return self.voice.start(before)

    def last_answer(self) -> str:
        """What she said last in this conversation, after the last question."""
        messages = self.service.list_messages(self.thread_id) if self.thread_id else []
        last = next((item for item in reversed(messages) if item.role != "tool"), None)
        return last.text if last and last.role == "agent" else ""

    def _heard_call(self, text: str) -> None:
        """It is sent even with the window closed, and what was half written stays as it was."""
        text = without_call(text)
        if not text:
            self.call_empty.emit()
            return
        if self.thread_id and self.runner.busy(self.thread_id):
            self.new_conversation(self.project_id)
        draft, files = self.composer.toPlainText(), self._files
        self._files = []
        self.composer.setPlainText(text)
        self.send()
        self._aloud = True
        if self.composer.toPlainText() and not self.remote:
            # It was not sent, and the reason is in the window.
            self.window().open_from_tray()
            self.window().show_page("agent")
        else:
            self.composer.setPlainText(draft)
        self._files = files
        self._show_files()

    def _heard(self, text: str) -> None:
        if self._called:
            self._called = False
            self._heard_call(text)
            return
        before = self.composer.toPlainText().strip()
        self.composer.setPlainText(f"{before} {text}".strip())
        self.composer.moveCursor(self.composer.textCursor().MoveOperation.End)
        # With something written, or while the agent works, the person decides when to send.
        if before or not self.isVisible() or (self.thread_id and self.runner.busy(self.thread_id)):
            self.composer.setFocus()
            return
        self.send()
        self._aloud = True

    def _voice_changed(self) -> None:
        listening = self.voice.state == "listening"
        self.voice_level.setVisible(listening)
        self.voice_level.setValue(self.voice.level)
        shown = {"listening": LISTENING, "thinking": THINKING, "speaking": SPEAKING}.get(self.voice.state, IDLE)
        if shown != self._voice_shown:
            self._voice_shown = shown
            self.state.show(shown, agent=self.engine, source="voice")
        if listening:
            self.state.level(self.voice.level / 100)
        if self.status.text() != self.voice.note:
            self._refresh_state()

    def _be_silent(self) -> None:
        self._aloud = self._called = False
        self.voice.cancel()

    def _turn_ended(self, thread_id: int, _by_itself: bool) -> None:
        if not self._aloud or thread_id != self.thread_id:
            return
        self._aloud = False
        last = next((item for item in reversed(self.service.list_messages(thread_id)) if item.role != "tool"), None)
        if last and last.role != "user":
            self.voice.say(last.text if last.role == "agent" else "Não deu certo. O motivo está na tela.")

    # Actions

    def send(self) -> None:
        self._aloud = False
        text = self._with_files(self.composer.toPlainText().strip())
        if not text or not self.engine or (self.thread_id and self.runner.busy(self.thread_id)):
            return
        if self.service.limit_reached():
            confirm(
                self,
                "Limite do mês atingido",
                "Você já usou os tokens que definiu para este mês. Enviar mesmo assim?",
                "Enviar",
                lambda: self._send(text),
            )
            return
        self._send(text)

    def _send(self, text: str) -> None:
        if self.remote:
            self._send_away(self.remote, text)
            return
        thread = self._thread()
        created = thread is None
        try:
            if created:
                thread = self.service.create_thread(
                    self.project_id,
                    self.engine,
                    text,
                    self.model_combo.currentData() or "",
                    self.mode_combo.currentData(),
                    self._agent,
                    self._is_light(),
                )
                self._clear_messages()
                self.messages.addStretch(1)
                self.thread_id = thread.id
                self._show_group(thread.project_id)
            self._following = True
            self.runner.send(thread, text)
        except TaskfyError as exc:
            if created and thread:
                self.service.delete_thread(thread.id)
                self.thread_id = None
                self._show_welcome()
            toast(self, str(exc))
            return
        self.composer.clear()
        self._drop_files()
        if created:
            self._refresh_controls()

    def _send_away(self, remote: RemoteComputer, text: str) -> None:
        self.send_button.setEnabled(False)
        self._following = True
        message = {
            "thread": self.thread_id,
            "project": self.project_id,
            "engine": self.engine,
            "model": self.model_combo.currentData() or "",
            "mode": self.mode_combo.currentData(),
            "agent": self._agent,
            "light": self._is_light(),
            "text": text,
        }
        before = self.thread_id

        def sent(thread_id: int) -> None:
            self.send_button.setEnabled(True)
            if self._with_files(self.composer.toPlainText().strip()) == text:
                self.composer.clear()
                self._drop_files()
            if remote is self.remote and self.thread_id == before and not before:
                self._opening = thread_id
                remote.poll()

        def fail(error: str) -> None:
            self.send_button.setEnabled(True)
            toast(self, last_line(error, "A mensagem não foi enviada."))

        remote.send(message, sent, fail)

    def _use_reserve(self) -> None:
        try:
            self.runner.replace(self.thread_id)
        except TaskfyError as exc:
            toast(self, str(exc))

    def _replaced(self, before: int, now: int) -> None:
        if self.thread_id != before:
            return
        aloud = self._aloud
        if self.remote:
            self._opening = now
            self.thread_id = None
            self.remote.poll()
        else:
            self.open_thread(now)
        self._aloud = aloud

    # Files that go with the next message

    def pick_attachments(self) -> None:
        if files := pick_any_files(self, "Anexar arquivos"):
            self._attach([(path.name, path) for path in files])

    def _attach(self, given: list[tuple[str, Path | bytes]]) -> None:
        service = self.service

        def keep() -> list[tuple[str, str]]:
            kept = []
            for name, content in given:
                if isinstance(content, Path):
                    if not content.is_file():
                        raise ValidationError(f"{name} não é um arquivo. Para uma pasta, crie um projeto.")
                    if content.stat().st_size > ATTACHMENT_LIMIT:
                        raise ValidationError(f"{name} passa de {ATTACHMENT_LIMIT // 1024 // 1024} MB.")
                    content = content.read_bytes()
                kept.append((name, service.keep_attachment(name, content)))
            return kept

        def done(kept: list[tuple[str, str]]) -> None:
            if service is self.service:
                self._files += kept
                self._show_files()

        run_in_background(self, keep, done, lambda error: toast(self, last_line(error, "O arquivo não foi anexado.")))

    def _show_files(self) -> None:
        clear_layout(self.files_layout)
        for item in self._files:
            name = item[0] if len(item[0]) <= 28 else f"{item[0][:27]}…"
            self.files_layout.addWidget(
                button(name, lambda item=item: self._drop_files(item), "close", tooltip=f"Tirar {item[0]}")
            )
        self.files_layout.addStretch(1)
        self.files_line.setVisible(bool(self._files))

    def _drop_files(self, item: tuple[str, str] | None = None) -> None:
        self._files = [other for other in self._files if item and other != item]
        self._show_files()

    def _with_files(self, text: str) -> str:
        if not self._files:
            return text
        paths = "\n".join(f"- {path}" for _name, path in self._files)
        return f"{text or 'Veja os arquivos.'}\n\nArquivos anexados:\n{paths}"

    def _stop(self) -> None:
        if self.thread_id:
            self.runner.stop(self.thread_id)

    def _answered(self, request: PermissionAsked, option_id: str, answers: dict | None) -> None:
        if self.thread_id:
            self.runner.answer(self.thread_id, request, option_id, answers)
            self.composer.setFocus()

    def _engine_chosen(self) -> None:
        self.engine = self.engine_combo.currentData()
        if not self.remote:
            self.service.settings.set("agent.engine", self.engine)
        self._fill_models("")
        self._mode = self.service.start_mode(self.engine)
        self._fill_modes(self._mode)
        self._fill_light()
        self._show_limits()
        self._refresh_state()

    def _model_chosen(self) -> None:
        if self.thread_id:
            self.runner.set_model(self.thread_id, self.model_combo.currentData() or "")
        else:
            self._ahead.start()

    def prepare(self, text: str) -> None:
        """A new conversation of this computer with this already written, for the person to read and send."""
        self.use_computer("")
        self.new_conversation()
        self.show_tab("chat")
        self.composer.setPlainText(text)
        self.composer.moveCursor(self.composer.textCursor().MoveOperation.End)
        self.composer.setFocus()

    def talk_to(self, agent: str) -> None:
        """A new conversation of this computer with one of the user's agents."""
        self.use_computer("")
        self.new_conversation()
        self.engine, self._agent = "claude", agent
        self._show_welcome()
        self.show_tab("chat")
        self.composer.setFocus()

    def study(self, text: str) -> None:
        """A new conversation of this computer that starts with this request."""
        self.use_computer("")
        self.new_conversation()
        self.show_tab("chat")
        self.composer.setPlainText(text)
        self.send()

    def _agent_chosen(self) -> None:
        self._agent = self.agent_combo.currentData()
        if self.thread_id:
            try:
                self.runner.set_agent(self.thread_id, self._agent)
            except TaskfyError as exc:
                toast(self, str(exc))
                self._refresh_controls()
        else:
            self._show_welcome()

    def _mode_chosen(self) -> None:
        chosen, thread = self.mode_combo.currentData(), self._thread()
        before = thread.mode if thread else self._mode
        if chosen == before:
            return
        if chosen != FREE:
            self._use_mode(self.thread_id, chosen)
            return
        self._fill_modes(before)  # Until it is confirmed.
        thread_id = self.thread_id
        confirm(
            self,
            "Deixar o Claude livre nesta conversa?",
            "Ele não vai perguntar nada: pode apagar arquivos, instalar programas, enviar dados pela internet e usar tudo o que"
            " está conectado. Um texto com más intenções em uma página ou arquivo também pode enganá-lo. Se quiser menos"
            " perguntas com uma proteção, use o Automático. Vale só para esta conversa.",
            "Deixar livre",
            lambda: self._use_mode(thread_id, FREE),
        )

    def _use_mode(self, thread_id: int | None, mode: str) -> None:
        if thread_id != self.thread_id:
            return
        if not thread_id:
            self._mode = mode
            self._ahead.start()
        else:
            try:
                self.runner.set_mode(thread_id, mode)
            except TaskfyError as exc:
                toast(self, str(exc))
                mode = self._thread().mode
            if mode == FREE and self.runner.busy(thread_id):
                toast(self, "O modo livre começa na próxima mensagem.")
        self._fill_modes(mode)

    def show_commands(self, *, asked: bool = False) -> None:
        commands = self.runner.commands(self.engine)
        if self.remote and not commands and not asked:
            self.remote.load_commands(self.engine, lambda: self.show_commands(asked=True))
            return
        if not commands:
            toast(self, "As skills aparecem aqui depois da primeira mensagem.")
            return
        dialog = CommandDialog(commands)
        overlay = open_modal(self, dialog)
        dialog.closed.connect(overlay.close)

        def use(name: str) -> None:
            overlay.close()
            self.composer.setPlainText(f"/{name} {self.composer.toPlainText()}")
            self.composer.moveCursor(self.composer.textCursor().MoveOperation.End)
            QTimer.singleShot(0, self.composer, self.composer.setFocus)

        dialog.chosen.connect(use)

    def _show_thread_menu(self) -> None:
        actions = [("Renomear", "edit", self.rename), ("Excluir conversa", "delete", self.confirm_delete)]
        if self.engine == "claude":
            actions.insert(1, ("Continuar em uma cópia", "copy", self.branch))
        if self.service.list_projects():
            actions.insert(1, ("Mudar de projeto", "folder", self.move))
        show_menu(self, self.more, actions)

    def move(self) -> None:
        thread = self._thread()

        def save(values: dict) -> None:
            self.runner.move(thread.id, values["project"])
            self.project_id = values["project"]
            self._refresh_threads()

        projects = (("Sem projeto", None), *((item.name, item.id) for item in self.service.list_projects()))
        open_form(
            self,
            "Mudar de projeto",
            [
                Field("project", "Projeto", thread.project_id, kind="choice", options=projects),
                Field("note", "", "A próxima mensagem já usa a pasta e as instruções do projeto escolhido.", kind="note"),
            ],
            save,
            "Mudar",
        )

    def branch(self) -> None:
        """Try another way from here, without losing this conversation."""
        service, thread_id = self.service, self.thread_id
        run_busy(
            self,
            "Copiando a conversa...",
            lambda: service.branch_thread(thread_id),
            lambda copy: self._open_copy(service, copy, "Esta é a cópia. A outra conversa ficou como estava."),
            "A conversa não foi copiada.",
        )

    def show_sessions(self) -> None:
        service = self.service

        def show(found: object) -> None:
            place = f"em {self.remote.name}" if self.remote else "neste computador"
            dialog = SessionDialog(found, place)
            overlay = open_modal(self, dialog)
            dialog.closed.connect(overlay.close)

            def bring(session_ids: list[str]) -> None:
                overlay.close()
                many = len(session_ids) > 1
                run_busy(
                    self,
                    f"Trazendo {len(session_ids)} conversas..." if many else "Trazendo a conversa...",
                    lambda: service.bring_sessions(session_ids),
                    lambda threads: self._open_copy(
                        service,
                        threads[0],
                        f"{len(threads)} conversas trazidas." if len(threads) > 1 else "Conversa trazida. Escreva para continuar.",
                    ),
                    "Nenhuma conversa foi trazida.",
                )

            dialog.chosen.connect(bring)

        run_busy(self, "Procurando conversas...", service.list_sessions, show, "As conversas não abriram.")

    def _open_copy(self, service: object, thread: AgentThread | int, text: str) -> None:
        if service is not self.service:
            return
        if self.remote:
            self.new_conversation()
            self._opening = int(thread)
            self.remote.poll()
        else:
            self.open_thread(thread.id)
        toast(self, text)

    def rename(self) -> None:
        def save(values: dict) -> None:
            self.service.rename_thread(self.thread_id, values["title"])
            self._refresh_threads()
            self._refresh_controls()

        open_form(self, "Renomear conversa", [Field("title", "Nome", self._thread().title, limit=120)], save)

    def confirm_delete(self) -> None:
        thread = self._thread()

        def delete() -> None:
            self.runner.close(thread.id)
            self.service.delete_thread(thread.id)
            self.new_conversation(thread.project_id)

        confirm(
            self,
            "Excluir conversa?",
            f"“{thread.title}” sai do Taskfy. O que o agente já fez nos arquivos continua feito.",
            "Excluir",
            delete,
        )

    # What the runner says

    def _message_added(self, message: AgentMessage) -> None:
        if message.thread_id == self.thread_id:
            self._add_view(message)

    def _message_changed(self, message: AgentMessage) -> None:
        if view := self._views.get(message.id):
            view.set_message(message)

    def _text_changed(self, thread_id: int, text: str) -> None:
        if thread_id != self.thread_id:
            return
        if not text:
            if self._writing:
                self.messages.removeWidget(self._writing)
                self._writing.hide()
                self._writing.deleteLater()
                self._writing = None
        elif self._writing:
            self._writing.body.set_text(text)
        else:
            self._writing = AgentText(ENGINES[self.engine].name, text)
            self.messages.addWidget(self._writing)

    def _state_changed(self, thread_id: int) -> None:
        self._refresh_threads()
        if self._opening and any(item.id == self._opening for item in self.service.list_threads()):
            # A conversation that started in the other computer.
            opening, self._opening = self._opening, None
            if self.remote and not self.thread_id:
                aloud = self._aloud
                self.open_thread(opening)
                self._aloud = aloud
            return
        if self.thread_id and not self._thread():
            self.new_conversation()
            return
        if thread_id == self.thread_id:
            if self.model_combo.count() < 2:
                self._fill_models(self._thread().model)
            self._refresh_state()
