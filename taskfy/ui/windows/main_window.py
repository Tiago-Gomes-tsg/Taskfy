from __future__ import annotations

import logging
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QGuiApplication,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QSystemTrayIcon,
    QWidget,
)

from taskfy.core.time_utils import local_today
from taskfy.integrations.agents.tools_server import ToolBox
from taskfy.integrations.system import startup
from taskfy.link.service import AGAIN
from taskfy.ui import motion
from taskfy.ui.agent_hands import AgentHands
from taskfy.ui.agent_state import AgentState, follow
from taskfy.ui.audio_controller import AudioController
from taskfy.ui.components.command_palette import CommandPalette
from taskfy.ui.components.companion import Companion
from taskfy.ui.components.empty_state import ICON
from taskfy.ui.components.loading_overlay import LoadingOverlay
from taskfy.ui.components.modal_overlay import ModalOverlay
from taskfy.ui.components.sidebar import NAVIGATION, Sidebar
from taskfy.ui.components.toast import Toast
from taskfy.ui.components.widgets import open_modal, run_busy
from taskfy.ui.control_remote import WAIT_SECONDS, ControlDoor
from taskfy.ui.day_teller import DayTeller
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.dialogs.knock_dialog import KnockDialog
from taskfy.ui.evolution_watch import EvolutionWatch
from taskfy.ui.holo.shell import Shell
from taskfy.ui.icons.icon_loader import app_icon
from taskfy.ui.leisure_remote import LeisureDoor
from taskfy.ui.live_remote import LiveDoor
from taskfy.ui.phone_door import PhoneDoor
from taskfy.ui.recording_sign import RecordingWatch
from taskfy.ui.routine_remote import RoutineDoor
from taskfy.ui.routine_runner import RoutineRunner
from taskfy.ui.schedule_watch import ScheduleWatch
from taskfy.ui.screen_remote import ScreenDoor
from taskfy.ui.task_actions import TaskActions
from taskfy.ui.themes import theme
from taskfy.ui.threat.mode import ThreatMode
from taskfy.ui.tray.system_tray import SystemTray
from taskfy.ui.utils.outside import open_site
from taskfy.ui.utils.worker import run_in_background
from taskfy.ui.wake_call import WakeCall
from taskfy.ui.windows.pages import PageMap, load_modules
from taskfy.ui.world_remote import WorldAnswers

logger = logging.getLogger(__name__)
PAGE_ICONS = {key: icon_name for _title, entries in NAVIGATION for key, _text, icon_name in entries}
KNOCK_SECONDS = 60.0  # Between two times that a request of the network brings the window to the front.
SPACE_MINUTES = 30


class MainWindow(QMainWindow):
    link_changed = Signal(str)  # Sent from the threads of the connection.

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.pages: PageMap | None = None
        self.force_quit = False
        self._knock_overlay: QWidget | None = None
        self._knocked_at = -KNOCK_SECONDS
        self._offered: set[str] = set()
        self._left = False
        self._with_windows = False  # What this copy already asked of Windows.
        QGuiApplication.instance().commitDataRequest.connect(self._windows_ends)
        QApplication.instance().aboutToQuit.connect(self._leave)
        self.threat: ThreatMode | None = None
        self.tray: SystemTray | None = None
        self._noticed = ""
        self._today = local_today()
        self._stylesheet = ""
        self._hologram = False
        self.setWindowTitle("Taskfy")
        self.setWindowIcon(app_icon())
        self.resize(1366, 768)
        self.setMinimumSize(1024, 640)
        self.apply_theme()

        self.services.focus_service.recover()
        self.audio_controller = AudioController(self.services, self)
        self.audio_controller.failed.connect(self.toast)
        self.actions = TaskActions(services, self)
        self.actions.data_changed.connect(self._tasks_changed)
        self.actions.focus_requested.connect(self.open_focus_for_task)
        self.actions.gym_requested.connect(self.open_workout)
        self._sidebar_timer = QTimer(self)
        self._sidebar_timer.setSingleShot(True)
        self._sidebar_timer.setInterval(0)
        self.phone_door = PhoneDoor(services, self)
        self.screen_door = ScreenDoor(services, self)
        self.screen_door.began.connect(self._screen_watched)
        self.screen_door.asked.connect(self._screen_asked)
        self.screen_door.phone_showed.connect(self._phone_screen)
        self._shown_phones: set[str] = set()
        self._build()
        self._sidebar_timer.timeout.connect(self.sidebar.refresh_profile)
        self._build_system_tray()
        self.control_door = ControlDoor(services, self.audio_controller, self)
        self.control_door.warned.connect(self.warn_power)
        self.leisure_door = LeisureDoor(services, self)
        self.routine_door = RoutineDoor(services, self)
        self.routine_door.changed.connect(self.routine_runner.changed)
        self.phone_door.said.connect(self._phone_said)
        self.live_door = LiveDoor(services, self)
        self.live_door.changed.connect(self.recording_watch.look)
        WorldAnswers(services)
        self.agent_hands = AgentHands(self)
        services.agent_service.window_env = self.agent_hands.env
        services.agent_service.tools = ToolBox(services, self.agent_hands.act).call
        services.agent_service.routine_is_quiet = self.agent_hands.routine_is_quiet
        self.evolution_watch = EvolutionWatch(services, self)
        self.schedule_watch = ScheduleWatch(self)
        self.threat = ThreatMode(self)
        self.companion.teased.connect(lambda: self.threat.call(asked=True))
        self.wake_call = WakeCall(self)
        self.link_changed.connect(self._link_changed)
        self.services.link.listen(self.link_changed.emit)

        self._minutes = 0
        self.notification_timer = QTimer(self)
        self.notification_timer.setInterval(60_000)
        self.notification_timer.timeout.connect(self._every_minute)
        self.notification_timer.start()
        QGuiApplication.styleHints().colorSchemeChanged.connect(self.apply_theme)
        for keys, callback in (
            ("Ctrl+K", self.quick_command),
            ("Ctrl+N", self.create_task),
            ("Ctrl+F", self.search_tasks),
        ):
            QShortcut(QKeySequence(keys), self).activated.connect(callback)
        self.show_page("dashboard")

    def _build(self) -> None:
        shell = Shell()
        layout = QHBoxLayout(shell)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        # Voice and conversations tell this what the agent is doing, and the eyes show it.
        self.agent_state = AgentState(self)
        self.sidebar = Sidebar(self.services, self.audio_controller, self.agent_state)
        self.sidebar.navigation_requested.connect(self.show_page)
        self.sidebar.task_requested.connect(self.actions.open)
        self.sidebar.book_requested.connect(self.open_book)
        self.sidebar.review_requested.connect(self.review_cards)
        self.sidebar.data_changed.connect(self._tasks_changed)
        layout.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.setCentralWidget(shell)
        self._toast = Toast(shell)
        self.agent_state.rename(self.services.agent_service.name())
        self.companion = Companion(shell, self.stack, self.agent_state, self.services.settings_service)
        self.companion.clicked.connect(lambda: self.show_page("agent"))

        self.day_teller = DayTeller(self)
        self.routine_runner = RoutineRunner(self)
        self.recording_watch = RecordingWatch(self.services.obs_service, self)
        self.recording_watch.changed.connect(self._recording_changed)
        self.recording_watch.failed.connect(self.toast)
        self.routine_runner.changed.connect(self.recording_watch.look)
        self.pages = PageMap(
            self.services,
            {
                "dashboard": (self.actions, self.day_teller),
                "routines": (self.routine_runner,),
                "live": (self.recording_watch,),
                "tasks": (self.actions,),
                "agent": (self.agent_state,),
                "calendar": (self.actions,),
                "music": (self.audio_controller,),
                "anime": (self.audio_controller,),
                "files": (self.audio_controller,),
                "phone": (self.phone_door,),
                "remote": (self.screen_door,),
            },
            self._page_built,
        )
        self._dress()

    def _page_built(self, key: str, page: QWidget) -> None:
        page.setProperty(ICON, PAGE_ICONS.get(key, "app_icon"))
        self.stack.addWidget(page)
        # A page redraws itself after its own changes; other pages do it when they are opened.
        if signal := getattr(page, "data_changed", None):
            signal.connect(self._page_changed)
        if signal := getattr(page, "navigate_requested", None):
            signal.connect(self.show_page)
        if key == "focus":
            page.time_up.connect(lambda text: self.notify("Tempo de foco", text))
        elif key == "gym":
            page.time_up.connect(lambda text: self.notify("Meta alcançada", text))
        elif key == "reports":
            page.gym_requested.connect(self._open_gym_report)
        elif key == "dashboard":
            page.review_requested.connect(self.review_cards)
        elif key == "schedule":
            page.focus_requested.connect(self.open_focus_for_task)
            page.review_requested.connect(self.review_cards)
            page.agent_requested.connect(self.ask_agent)
        elif key == "workshop":
            page.wide_changed.connect(lambda wide: self.sidebar.setVisible(not wide))
            page.program_opened.connect(self._toast.over_program)
        elif key == "devices":
            page.connect_requested.connect(self._connect_to)
        elif key == "remote":
            page.wide_changed.connect(lambda wide: self.sidebar.setVisible(not wide))
            page.wide_changed.connect(self.companion.arrive)
        elif key == "settings":
            page.tease_requested.connect(lambda: self.threat.call(asked=True))
            page.quit_requested.connect(self.quit_from_tray)
        elif key == "notes":
            page.agent_requested.connect(self._talk_about)
        elif key == "cyber":
            page.tool_requested.connect(self._open_security_tool)
        elif key == "notebooks":
            page.study_requested.connect(self._study)
        elif key == "backup":
            page.restore_requested.connect(self.restore_backup)
        elif key == "agent":
            follow(self.agent_state, page.local_runner)
            page.local_runner.asked.connect(lambda thread: self._agent_news(thread, f"{self.agent_state.name} espera a sua resposta"))
            page.local_runner.finished.connect(self._agent_finished)
            page.local_runner.limit_near.connect(lambda text: self.notify("Claude", text, "agent"))

    def _open_security_tool(self, place: str) -> None:
        self.show_page("security")
        self.pages["security"].open_tool(place)

    def _talk_about(self, text: str) -> None:
        """A new conversation with the first words written. The person completes and sends."""
        self.show_page("agent")
        page = self.pages["agent"]
        page.show_tab("chat")
        page.new_conversation()
        page.composer.setPlainText(f"{text} {page.composer.toPlainText()}".rstrip() + " ")  # What was being written stays.
        page.composer.moveCursor(page.composer.textCursor().MoveOperation.End)

    def _study(self, text: str) -> None:
        self.show_page("agent")
        self.pages["agent"].study(text)

    def _connect_to(self, device_id: str, name: str) -> None:
        self.show_page("remote")
        self.pages["remote"].start(device_id, name)

    def prepare_agent(self) -> None:
        """Build the agent page, which also answers the other devices, before anyone opens it."""
        self.pages["agent"]

    def prepare_pages(self) -> None:
        """Read the code of the pages from the disk before anyone opens them. None is built yet."""
        run_in_background(self, load_modules)

    def _close_agents(self) -> None:
        self.agent_hands.close()
        if agent := self.pages.open("agent"):
            agent.local_runner.close_all()

    def apply_theme(self, *_args) -> None:
        motion.use(self.services.settings_service.get_bool(motion.SETTING, True))
        hints = QGuiApplication.styleHints()
        stylesheet = theme.use(
            self.services.profile_service.get_profile().theme_preference,
            system_is_light=hints.colorScheme().name != "Dark",
            accent=self.services.settings_service.get("ui.accent"),
        )
        if stylesheet != self._stylesheet:
            turning_on = theme.is_hologram() and self._stylesheet and not self._hologram
            before = motion.picture_of(self.centralWidget()) if turning_on else None
            self._stylesheet, self._hologram = stylesheet, theme.is_hologram()
            self._dress()
            if self.pages and self.stack.count():
                self.refresh_all()
            motion.turn_on(self.centralWidget(), before)

    def _dress(self) -> None:
        """Give the theme to what is on screen.

        Qt takes about half a second to do it to every page at once, so each of the others gets it when it opens.
        """
        if not self.centralWidget():
            return
        direct = Qt.FindChildOption.FindDirectChildrenOnly
        for part in self.centralWidget().findChildren(QWidget, options=direct):
            if part is not self.stack:
                part.setStyleSheet(self._stylesheet)
        if self.tray:
            self.tray.menu.setStyleSheet(self._stylesheet)
        if page := self.stack.currentWidget():
            self._dress_page(page)

    def _dress_page(self, page: QWidget) -> None:
        if page.styleSheet() != self._stylesheet:
            page.setStyleSheet(self._stylesheet)

    def show_page(self, key: str) -> None:
        if key not in self.pages:
            return
        if self.threat:
            self.threat.stop()  # Something asked for a page, from the tray or from the agent.
        page = self.pages[key]
        self._dress_page(page)
        page.refresh()
        changed = self.stack.currentWidget() is not page
        self.stack.setCurrentWidget(page)
        self.sidebar.set_active(key)
        self.sidebar.setVisible(not getattr(page, "wide", False))
        if changed:
            motion.enter_page(page)
        self.companion.arrive()

    def _open_gym_report(self) -> None:
        self.show_page("gym")
        self.pages["gym"].open_view("report")

    def refresh_all(self) -> None:
        """Redraw what is on screen. Hidden pages are refreshed when they are opened."""
        self.stack.currentWidget().refresh()
        self._sidebar_timer.start()

    def _tasks_changed(self) -> None:
        self.refresh_all()
        self.services.link.refresh_soon()
        self.phone_door.tasks_changed()

    def _link_changed(self, subject: str) -> None:
        """Another device brought news. An open form keeps what is being typed."""
        if subject == "knock":
            self.answer_knock()
        elif subject.startswith(AGAIN):
            self.screen_door.allow(subject.removeprefix(AGAIN), "")
        elif subject == "data":
            self.phone_door.tasks_changed()
            if not self._modal_open():
                self.refresh_all()
        elif subject == "accounts":
            self._accounts_changed()
        else:
            if subject == "devices":
                self.phone_door.review_devices()
                self.screen_door.review_devices()
            if self.stack.currentWidget() in (self.pages.open("devices"), self.pages.open("files"), self.pages.open("remote")):
                self.stack.currentWidget().refresh()

    def _accounts_changed(self) -> None:
        offers = self.services.accounts.offers()
        if new := {device_id for device_id, _names in offers} - self._offered:
            names = [device.name for device in self.services.link.devices() if device.device_id in new]
            self.toast(f"{' e '.join(names)} pode passar as suas contas para este computador. Veja em Aparelhos.")
        self._offered = {device_id for device_id, _names in offers}
        if not self._modal_open():
            self.refresh_all()

    def answer_knock(self) -> None:
        """A device on the network asked to enter. Only a click on this computer lets it in."""
        link = self.services.link
        if not (knock := link.door.waiting()):
            return
        now = time.monotonic()
        # Anyone on the network can ask, so the window does not jump to the front every time.
        if now - self._knocked_at > KNOCK_SECONDS:
            self._knocked_at = now
            self.open_from_tray()
            self.threat.stop()
        if self._knock_overlay:
            self._knock_overlay.close()
        name = str(knock.about["name"])[:60]
        self.notify("Um aparelho quer se conectar", f"{name} pediu para entrar no seu grupo.")
        dialog = KnockDialog(name, knock.number, accounts=self.services.accounts.names())
        overlay = self._knock_overlay = open_modal(self, dialog)

        def close() -> None:
            watch.stop()
            if self._knock_overlay is overlay:
                self._knock_overlay = None
            overlay.close()

        def answer(allowed: bool) -> None:
            accounts = allowed and dialog.accounts.isChecked()
            close()
            if accounts:
                self.services.accounts.promise(knock.device_id)
            if not link.answer_knock(knock.ticket, allowed):
                self.toast("O pedido não vale mais. Peça de novo no outro aparelho.")
            elif allowed:
                self.toast(f"{name} foi conectado.")

        def look() -> None:
            now = link.door.waiting()
            if not now or now.ticket != knock.ticket:
                close()

        dialog.cancelled.connect(lambda: answer(False))
        dialog.confirmed.connect(lambda: answer(True))
        watch = QTimer(dialog)
        watch.timeout.connect(look)
        watch.start(500)

    def _page_changed(self) -> None:
        self.apply_theme()
        self.agent_state.rename(self.services.agent_service.name())
        self.companion.review()
        self._sync_runtime_preferences()
        self._sidebar_timer.start()
        self.services.link.refresh_soon()

    def toast(self, message: str, action: str = "", callback=None) -> None:
        self._toast.show_message(message, action, callback)

    def _phone_said(self, text: str, address: str) -> None:
        if address and self.isActiveWindow():
            self.toast(text, "Abrir link", lambda: open_site(address))
        else:
            self.notify("Celular", text, "phone")

    def _screen_watched(self, name: str, controls: bool) -> None:
        self.threat.stop()  # Its game covers the screen that the person wants to use.
        what = "está usando o mouse e o teclado deste computador" if controls else "está vendo a tela deste computador"
        self.notify("Tela em uso", f"{name} {what}. Para encerrar, use o aviso embaixo na tela.", "remote")

    def _screen_asked(self, name: str) -> None:
        self.threat.stop()
        self.notify("Pedido de acesso", f"{name} quer usar este computador. Responda no aviso no meio da tela.", "remote")

    def _phone_screen(self, device_id: str, name: str, image) -> None:
        if image.isNull():
            self._shown_phones.discard(device_id)
        elif device_id not in self._shown_phones:
            self._shown_phones.add(device_id)
            if self.stack.currentWidget() is not self.pages.open("remote"):
                self.pages["remote"].hold_phone(device_id, name, image)
                self.notify(f"{name} está mostrando a tela", "Abra a página Tela remota para ver.", "remote")

    def _open_noticed(self) -> None:
        """The person clicked on the warning of the tray."""
        if self._noticed:
            self.open_from_tray()
            self.show_page(self._noticed)

    def notify(self, title: str, message: str, page: str = "") -> None:
        """Tell the user something, in the tray when it is on and in the window otherwise. A click opens the page."""
        self.threat.give_way()
        self._noticed = page
        if self.tray and self.tray.available() and self.tray.isVisible():
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 6000)
        else:
            self.toast(f"{title}: {message}")
        QApplication.alert(self)

    def warn_power(self, action: str, device: str) -> None:
        """Another device asked to turn this computer off. Whoever is here can stop it."""
        text = f"{device} pediu para {action} este computador. Salve o que estiver aberto."
        self.open_from_tray()
        self.threat.stop()
        self.notify(f"O computador vai {action} em {WAIT_SECONDS} segundos", text)
        dialog = ConfirmDialog(
            f"O computador vai {action} em {WAIT_SECONDS} segundos", text, confirm_text="Não " + action, cancel_text="Fechar aviso"
        )
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)
        dialog.confirmed.connect(self.control_door.cancel)
        self.control_door.calmed.connect(overlay.close)

    def _recording_changed(self) -> None:
        if self.recording_watch.recording:
            self.notify("O OBS está gravando", "O aviso no alto da tela fica até a gravação parar.")

    def _close_live(self) -> None:
        if remote := self.pages.open("remote"):
            remote.leave()
        self.screen_door.close()
        self.recording_watch.close()
        self.services.obs_service.close()
        self.services.discord_service.close()
        self.services.material_service.close()

    def _agent_finished(self, thread_id: int, by_itself: bool) -> None:
        if by_itself:
            self._agent_news(thread_id, f"{self.agent_state.name} terminou")

    def _agent_news(self, thread_id: int, title: str) -> None:
        if not self.pages["agent"].on_screen(thread_id):
            self.notify(title, self.services.agent_service.get_thread(thread_id).title)

    def create_task(self) -> None:
        if not self._modal_open():
            self.actions.create()

    def search_tasks(self) -> None:
        if not self._modal_open():
            self.show_page("tasks")
            self.pages["tasks"].search_input.setFocus()

    def _modal_open(self) -> bool:
        return self.threat.active() or any(modal.isVisible() for modal in self.centralWidget().findChildren(ModalOverlay))

    def open_focus_for_task(self, task_id: int) -> None:
        self.show_page("focus")
        self.pages["focus"].focus_task(task_id)

    def open_workout(self, workout_id: int) -> None:
        self.show_page("gym")
        self.pages["gym"].open_workout(workout_id)

    def ask_agent(self, text: str) -> None:
        """Open a conversation with the request written, for the person to send."""
        self.show_page("agent")
        if prepare := getattr(self.pages["agent"], "prepare", None):
            prepare(text)

    def open_book(self, book_id: int) -> None:
        self.show_page("bookshelf")
        self.pages["bookshelf"].open_book(book_id)

    def review_cards(self) -> None:
        self.show_page("study")
        self.pages["study"].start_review()

    def quick_command(self) -> None:
        if self._modal_open():
            return
        commands = [("create_task", "Criar tarefa", "plus"), ("create_backup", "Criar backup", "backup"), ("quit", "Sair do Taskfy", "close")]
        commands.append(("review_cards", "Revisar cartões", "cards"))
        for item in self.services.routine_service.routines():
            commands.append((f"routine:{item.id}", f"Usar {item.name}", item.icon))
        commands.append(("tease", f"Provocar {self.agent_state.name}", "gamepad"))
        for _title, entries in NAVIGATION:
            commands += [(f"page:{key}", text, icon_name) for key, text, icon_name in entries]

        def find_tasks(text: str) -> list[tuple[str, str, str]]:
            found = self.services.task_service.list_tasks(search=text, sort_by="priority_smart", limit=20)
            return [(f"task:{task.id}", task.title, "tasks") for task in found]

        palette = CommandPalette(commands, find_tasks)
        overlay = open_modal(self, palette)
        palette.cancelled.connect(overlay.close)

        def run(command: str) -> None:
            overlay.close()
            self._run_command(command)

        palette.command_requested.connect(run)

    def _run_command(self, command: str) -> None:
        kind, _separator, value = command.partition(":")
        if kind == "page":
            self.show_page(value)
        elif kind == "task":
            self.actions.open(int(value))
        elif kind == "routine":
            self.routine_runner.run(value)
        elif kind == "create_task":
            self.actions.create()
        elif kind == "review_cards":
            self.review_cards()
        elif kind == "tease":
            self.threat.call(asked=True)
        elif kind == "quit":
            self.quit_from_tray()
        elif kind == "create_backup":
            self.show_page("backup")
            self.pages["backup"].create_backup()

    def restore_backup(self, path) -> None:
        # Windows does not replace a file that is open.
        self.audio_controller.release()
        self._close_agents()
        self.services.focus_service.suspend()

        def done(_copy: object) -> None:
            self.audio_controller.reload_playlist()
            self.apply_theme()
            self._sync_runtime_preferences()
            self.show_page("dashboard")
            self._sidebar_timer.start()
            self.services.link.refresh_soon()
            self.toast("Backup restaurado. Os dados anteriores estão em Backup, nas cópias automáticas.")

        run_busy(
            self,
            "Restaurando backup...",
            lambda: self.services.backup_service.restore_backup(path),
            done,
            "Não foi possível restaurar. Seus dados não foram alterados.",
        )

    def make_daily_copy(self) -> None:
        run_in_background(
            self,
            self.services.backup_service.create_daily_copy,
            failed=lambda error: logger.warning("Falha na cópia diária: %s", error),
        )

    def _build_system_tray(self) -> None:
        self.tray = SystemTray(
            self,
            open_window=self.open_by_person,
            create_task=self.create_task_from_tray,
            toggle_focus=lambda: self.pages["focus"].toggle(),
            toggle_music=self.audio_controller.toggle_playback,
            next_music=self.audio_controller.next_track,
            create_backup=self.backup_from_tray,
            quit_app=self.quit_from_tray,
        )
        self.tray.messageClicked.connect(self._open_noticed)
        self.tray.menu.setStyleSheet(self._stylesheet)
        self._sync_runtime_preferences()

    def _keeps_running(self) -> bool:
        enabled = self.services.settings_service.get_bool("runtime.keep_running_on_close", True)
        return enabled and bool(self.tray and self.tray.available())

    def _sync_runtime_preferences(self) -> None:
        keep_running = self._keeps_running()
        QApplication.instance().setQuitOnLastWindowClosed(not keep_running)
        self.tray.setVisible(keep_running)
        with_windows = self.services.settings_service.get_bool("runtime.start_with_windows", False)
        if with_windows != self._with_windows:
            self._with_windows = with_windows
            startup.set_on(with_windows)

    def _every_minute(self) -> None:
        self.scan_local_notifications()
        self.schedule_watch.every_minute()
        self.evolution_watch.every_minute()
        self.phone_door.tell_tasks()
        self._watch_space()
        if self._today != local_today():
            self._today = local_today()
            self.make_daily_copy()
            if not self._modal_open():
                self.refresh_all()

    def _watch_space(self) -> None:
        """A disk that sleeps is slow to answer, so it is asked in the background and only now and then."""
        self._minutes += 1
        if self._minutes % SPACE_MINUTES != 1:
            return

        def tell(text: str) -> None:
            if text and self.services.settings_service.get_bool("runtime.background_notifications", True):
                self.notify("Pouco espaço no disco", f"{text}. Abra a Manutenção para ver o que dá para apagar.", "care")

        run_in_background(self, self.services.care_service.watch, tell)

    def scan_local_notifications(self) -> None:
        if not self.services.settings_service.get_bool("runtime.background_notifications", True):
            return
        try:
            created = self.services.notification_service.scan_deadlines()
        except Exception:
            logger.warning("Falha ao verificar notificações locais.", exc_info=True)
            return
        if len(created) == 1:
            self.notify(created[0].title, created[0].body)
        elif created:
            late = sum(item.title == "Tarefa atrasada" for item in created)
            parts = [f"{late} atrasada(s)"] if late else []
            if len(created) > late:
                parts.append(f"{len(created) - late} com prazo próximo")
            self.notify("Tarefas", " e ".join(parts) + ".")

    def should_start_minimized(self) -> bool:
        return self._keeps_running() and self.services.settings_service.get_bool("runtime.start_minimized", False)

    def start_with_windows(self, tries: int = 30) -> None:
        """Windows opened Taskfy while it was still starting, so the tray itself may take a while to exist."""
        self._sync_runtime_preferences()
        if self._keeps_running() or self.isVisible():
            return
        if tries and self.services.settings_service.get_bool("runtime.keep_running_on_close", True):
            QTimer.singleShot(2000, self, lambda: self.start_with_windows(tries - 1))
        else:
            self.show()

    def open_from_tray(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def open_by_person(self) -> None:
        """Not used when something else brings the window forward, such as a warning."""
        self.open_from_tray()
        self.day_teller.open_day()

    def create_task_from_tray(self) -> None:
        self.open_from_tray()
        self.create_task()

    def backup_from_tray(self) -> None:
        self.open_from_tray()
        self._run_command("create_backup")

    def quit_from_tray(self) -> None:
        self.force_quit = True
        self.tray.hide()
        self._leave()
        QApplication.instance().quit()

    def _windows_ends(self, _session) -> None:
        """Windows is turning off. Staying in the tray would hold it, and if the person cancels, all goes on as before."""
        self.force_quit = True
        QTimer.singleShot(60_000, self, lambda: setattr(self, "force_quit", False))

    def _leave(self) -> None:
        """What has to stop before the program ends. A window hidden in the tray does not receive closeEvent."""
        if self._left:
            return
        self._left = True
        self.wake_call.close()
        self.services.focus_service.suspend()
        self.services.link.stop()
        self._close_live()
        self.services.security_service.practice.stop()
        self._close_agents()
        if workshop := self.pages.open("workshop"):
            workshop.leave_programs()

    def show_loading(self, message: str = "Carregando...") -> LoadingOverlay:
        overlay = LoadingOverlay(self.centralWidget(), message)
        overlay.show()
        return overlay

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._keeps_running() and not self.force_quit:
            event.ignore()
            self.threat.stop()
            self.hide()
            if not self.services.settings_service.get_bool("runtime.tray_told", False):
                self.services.settings_service.set_bool("runtime.tray_told", True)
                self.tray.explain()
            return
        self._leave()
        event.accept()
