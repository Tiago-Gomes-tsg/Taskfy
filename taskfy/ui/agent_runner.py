from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from itertools import count
from time import perf_counter

from PySide6.QtCore import QObject, QTimer, Signal

from taskfy.core.errors import IntegrationUnavailableError, TaskfyError, ValidationError
from taskfy.core.models.entities import AgentMessage, AgentThread
from taskfy.core.services.agent_service import FREE
from taskfy.core.time_utils import utc_now_iso
from taskfy.integrations.agents.chat import FILES
from taskfy.integrations.agents.claude_code import ask_rules
from taskfy.integrations.agents.engines import ENGINES
from taskfy.integrations.agents.events import (
    Closed,
    Command,
    Limit,
    LimitsSeen,
    PermissionAsked,
    PermissionWithdrawn,
    Started,
    TextBlock,
    TextDelta,
    TextDropped,
    ToolFinished,
    ToolStarted,
    TurnFinished,
)
from taskfy.integrations.agents.limits import warning
from taskfy.ui.utils.worker import run_in_background

SHOW_EVERY_MS = 80
WATCH_MS = 3000
KEEP_OPEN = 2  # Each idle program holds hundreds of MB. A closed one opens again with the next message.
READY_MS = 4 * 60_000  # How long a program waits, open, for the first message of a new conversation.


@dataclass
class Live:
    """A conversation whose program is open."""

    token: int
    engine: str
    agent: object
    busy: bool = False
    opening: bool = True
    model: str = ""
    text: str = ""  # What the agent is writing now.
    asked: list[PermissionAsked] = field(default_factory=list)
    steps: dict[str, AgentMessage] = field(default_factory=dict)
    stale: bool = False  # Something it reads when it opens has changed. It closes as soon as it is done.
    device: str = ""  # Of the group, when the last message came from there.
    mode: str = ""  # The one it was opened with.
    warned: bool = False  # That the mode is not available.
    light: bool = False
    question: str = ""  # What the person last sent.
    acted: bool = False  # A tool was already used for it, so nobody else should start it again.
    place: list[int] = field(default_factory=lambda: [0])  # The conversation it belongs to. Zero while it has none.


@dataclass
class Ready:
    """A program opened before the first message, so that the person does not wait for it."""

    wanted: tuple
    live: Live
    said: list[object] = field(default_factory=list)


class AgentRunner(QObject):
    """Keeps the programs of the conversations open and saves what they say.

    Conversations go on while another page is on screen. The programs report from threads of their own, so
    everything goes through `_reported`, which Qt delivers in the interface thread.
    """

    _reported = Signal(int, int, object)
    message_added = Signal(object)  # AgentMessage
    message_changed = Signal(object)  # AgentMessage
    text_changed = Signal(int, str)  # The answer being written, empty when it became a message.
    state_changed = Signal(int)
    asked = Signal(int)
    finished = Signal(int, bool)  # Whether it ended by itself, without being stopped.
    limits_changed = Signal()
    limit_near = Signal(str)  # The plan is close to a limit, or passed it. Told once for each window.
    replaced = Signal(int, int)  # Another AI took the question of a conversation to this other one.
    removed = Signal()  # Another device changed the list of conversations and projects.

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.device_may: Callable[[str], bool] = lambda _device: True
        self._live: dict[int, Live] = {}  # The most recently used comes last.
        self._tokens = count(1)
        self._told: set[tuple[str, str, str]] = set()
        self._reported.connect(self._receive)
        self._changed: set[int] = set()
        self._refresh = QTimer(self)
        self._refresh.setSingleShot(True)
        self._refresh.setInterval(SHOW_EVERY_MS)
        self._refresh.timeout.connect(self._show_text)
        self._offers: dict[int, str] = {}  # Questions that Claude could not answer, by conversation.
        self._ready: Ready | None = None
        self._ready_ends = QTimer(self)
        self._ready_ends.setSingleShot(True)
        self._ready_ends.setInterval(READY_MS)
        self._ready_ends.timeout.connect(self.drop_ready)
        self._watch = QTimer(self)
        self._watch.setInterval(WATCH_MS)
        self._watch.timeout.connect(self._check_allowed)

    def get(self, thread_id: int) -> Live | None:
        return self._live.get(thread_id)

    def open_conversations(self) -> list[Live]:
        return list(self._live.values())

    def busy(self, thread_id: int) -> bool:
        live = self._live.get(thread_id)
        return bool(live and live.busy)

    def waiting(self, thread_id: int) -> bool:
        live = self._live.get(thread_id)
        return bool(live and live.asked)

    def commands(self, engine: str) -> list[Command]:
        return self.service.offer(engine)[1]

    # What the user does

    def _check_allowed(self) -> None:
        """A conversation that is open does not go on by itself after the internet or a device lost its permission."""
        if not self._live and not self._ready:
            self._watch.stop()
            return
        try:
            self.service.require_online()
        except IntegrationUnavailableError as exc:
            self.drop_ready()
            for thread_id in [key for key, live in self._live.items() if live.engine != "local"]:
                self.end(thread_id, str(exc))
        for thread_id, live in list(self._live.items()):
            if live.device and live.busy and not self.device_may(live.device):
                self.end(thread_id, "Parado, porque o aparelho que pediu não tem mais permissão.")

    def end(self, thread_id: int, reason: str) -> None:
        busy = self.busy(thread_id)
        self.close(thread_id)
        if busy:
            self._add(thread_id, "error", reason)
            self._end(thread_id, False)

    def send(self, thread: AgentThread, text: str, device: str = "") -> None:
        self.service.require_online(thread.engine)
        self._offers.pop(thread.id, None)
        if thread.light and text.startswith("/"):  # A skill, which light conversations do not have.
            self.set_light(thread.id, False)
            thread = self.service.get_thread(thread.id)
        live = self._live.pop(thread.id, None) or self._take_ready(thread) or self._open(thread)
        self._live[thread.id] = live
        self._add(thread.id, "user", text)
        live.busy, live.device, live.question, live.acted = True, device, text, False
        self._watch.start()
        live.agent.prompt(text)
        if live.engine == "claude" and self.service.reserve():
            self._check_line(thread.id, live)
        self._close_unused()
        self.state_changed.emit(thread.id)

    # When Claude cannot be used

    def offered(self, thread_id: int) -> str:
        """The AI that could take the last question of a conversation, or nothing."""
        return self.service.reserve() if thread_id in self._offers else ""

    def replace(self, thread_id: int, device: str = "") -> int:
        """Ask the reserve in a conversation of its own. It gets this question only, and not what was said before."""
        engine, text = self.offered(thread_id), self._offers.get(thread_id, "")
        if not engine:
            raise ValidationError("Nenhuma outra IA está pronta. Veja em Agente, Conexões.")
        before = self.service.get_thread(thread_id)
        thread = self.service.create_thread(before.project_id, engine, text, "", "ask")
        try:
            self.send(thread, text, device)
        except TaskfyError:
            self.service.delete_thread(thread.id)
            raise
        del self._offers[thread_id]
        self._add(thread_id, "error", f"{ENGINES[engine].name} assumiu esta pergunta em outra conversa: “{thread.title}”.")
        self.state_changed.emit(thread_id)
        self.replaced.emit(thread_id, thread.id)
        return thread.id

    def _missing(self, thread_id: int, live: Live) -> None:
        text = live.question.partition(FILES)[0].strip()
        if not text or text.startswith("/") or not self.service.reserve():
            return
        self._offers[thread_id] = text
        if self.service.reserve_alone() and not live.acted:
            with suppress(TaskfyError):  # The button is still there.
                self.replace(thread_id, live.device)

    def _check_line(self, thread_id: int, live: Live) -> None:
        def done(reached: bool) -> None:
            if reached or self._live.get(thread_id) is not live or not live.busy or live.text or live.acted:
                return
            self.close(thread_id)
            self._add(thread_id, "error", "Sem internet, não dá para falar com o Claude.")
            self._missing(thread_id, live)
            self._end(thread_id, True)

        run_in_background(self, self.service.claude_in_reach, done, lambda _error: None)

    # Opened before it is needed

    @staticmethod
    def _wanted(thread: AgentThread) -> tuple:
        return (thread.engine, thread.project_id, thread.model, thread.mode, thread.agent, bool(thread.light))

    def get_ready(self, project_id: int | None, engine: str, model: str, mode: str, agent: str, light: bool) -> None:
        """Open the program of the next new conversation. Nothing is sent, so nothing is spent."""
        now = utc_now_iso()
        thread = AgentThread(0, project_id, engine, "", "", model, mode, "", now, now, agent, int(light))
        if self._ready and self._ready.wanted == self._wanted(thread):
            self._ready_ends.start()
            return
        self.drop_ready()
        if engine != "claude" or mode == FREE:
            return
        with suppress(TaskfyError):  # The reason is told when the person sends the message.
            self._ready = Ready(self._wanted(thread), self._open(thread))
            self._watch.start()
            self._ready_ends.start()

    def open_early(self, thread_id: int) -> None:
        """The person is writing in a conversation whose program is closed."""
        thread = self.service.get_thread(thread_id)
        if thread_id in self._live or thread.engine != "claude" or thread.mode == FREE:
            return
        with suppress(TaskfyError):
            self._live[thread_id] = self._open(thread)
            self._watch.start()
            self._close_unused()

    def drop_ready(self) -> None:
        self._ready_ends.stop()
        if self._ready:
            self._ready.live.agent.close()
            self._ready = None

    def _take_ready(self, thread: AgentThread) -> Live | None:
        ready = self._ready
        if not ready or thread.session_id or ready.wanted != self._wanted(thread):
            return None
        self._ready = None
        self._ready_ends.stop()
        ready.live.place[0] = thread.id
        self._live[thread.id] = ready.live
        for event in ready.said:
            self._receive(thread.id, ready.live.token, event)
        return ready.live

    def stop(self, thread_id: int) -> None:
        live = self._live.get(thread_id)
        if not live or not live.busy:
            return
        if live.opening:
            # There is no answer to interrupt yet.
            self.close(thread_id)
            self._add(thread_id, "error", "Parado antes de começar.")
            self._end(thread_id, False)
            return
        live.agent.stop()

    def answer(self, thread_id: int, request: PermissionAsked, option_id: str, answers: dict | None = None) -> None:
        live = self._live.get(thread_id)
        if not live or request not in live.asked:
            return
        live.asked.remove(request)
        if answers:
            self._add(thread_id, "user", "\n".join(f"{question} {reply}" for question, reply in answers.items()))
        live.agent.answer(request.id, option_id, answers)
        self.state_changed.emit(thread_id)

    def set_mode(self, thread_id: int, mode: str) -> None:
        thread = self.service.get_thread(thread_id)
        if mode not in self.service.modes(thread.engine):
            raise ValidationError("Esta IA não tem este modo.")
        self.service.update_thread(thread_id, mode=mode)
        if not (live := self._live.get(thread_id)):
            return
        # What always asks is told when the program opens, so another list needs it to open again.
        light = thread.light and "plan" in {mode, live.mode}  # Planning needs the tools for code.
        same = live.engine != "claude" or (ask_rules(mode) == ask_rules(live.mode) and mode != FREE and not light)
        if same or live.busy:
            live.agent.set_mode(mode)
            live.stale = live.stale or not same
        else:
            self.close(thread_id)
            self.state_changed.emit(thread_id)

    def set_model(self, thread_id: int, model: str) -> None:
        self.service.update_thread(thread_id, model=model)
        if live := self._live.get(thread_id):
            live.agent.set_model(model)

    def set_light(self, thread_id: int, light: bool) -> None:
        if light and self.service.get_thread(thread_id).engine != "claude":
            raise ValidationError("As conversas leves são do Claude.")
        self._open_again(thread_id, lambda: self.service.update_thread(thread_id, light=int(light)))

    def set_agent(self, thread_id: int, agent: str) -> None:
        self._open_again(thread_id, lambda: self.service.set_agent(thread_id, agent))

    def move(self, thread_id: int, project_id: int | None) -> None:
        self._open_again(thread_id, lambda: self.service.move_thread(thread_id, project_id))

    def _open_again(self, thread_id: int, change: Callable[[], None]) -> None:
        """For what the program only reads when it opens. The next message opens it."""
        if self.busy(thread_id):
            raise ValidationError("Espere a resposta desta conversa terminar.")
        change()
        self.close(thread_id)
        self.state_changed.emit(thread_id)

    def close(self, thread_id: int) -> None:
        if live := self._live.pop(thread_id, None):
            live.agent.close()

    def close_all(self) -> None:
        self.drop_ready()
        self.service.local.close()
        for thread_id in list(self._live):
            self.close(thread_id)
            self.state_changed.emit(thread_id)

    def close_project(self, project_id: int) -> None:
        self.drop_ready()
        for thread in self.service.list_threads():
            if thread.project_id == project_id:
                self.close(thread.id)

    def close_idle(self, *, project: int | None = None, engine: str = "") -> None:
        """Folder, instructions and plugins are read when the program opens, so it has to open again."""
        self.drop_ready()
        for thread in self.service.list_threads():
            affected = thread.project_id == project if project else thread.engine == engine
            if affected and self.busy(thread.id):
                self._live[thread.id].stale = True
            elif affected:
                self.close(thread.id)

    def _open(self, thread: AgentThread) -> Live:
        token, place = next(self._tokens), [thread.id]

        def emit(event: object) -> None:
            with suppress(RuntimeError):  # Taskfy is closing and this object is gone.
                self._reported.emit(place[0], token, event)

        return Live(token, thread.engine, self.service.open_agent(thread, emit), mode=thread.mode, light=bool(thread.light), place=place)

    def _close_unused(self) -> None:
        idle = [thread_id for thread_id, live in self._live.items() if not live.busy]
        for thread_id in idle[: max(0, len(self._live) - KEEP_OPEN)]:
            self.close(thread_id)

    # What the program says

    def _receive(self, thread_id: int, token: int, event: object) -> None:
        if not thread_id:
            thread_id = self._before_first_message(token, event)
        live = self._live.get(thread_id)
        if not live or live.token != token:
            return
        if isinstance(event, TextDelta):
            live.text += event.text
            self._changed.add(thread_id)
            if not self._refresh.isActive():
                self._refresh.start()
        elif isinstance(event, TextBlock):
            live.text = event.text
            self._save_text(thread_id, live, event.by)
        elif isinstance(event, TextDropped):
            live.text = ""
            self.text_changed.emit(thread_id, "")
        elif isinstance(event, Started):
            self._started(thread_id, live, event)
        elif isinstance(event, ToolStarted):
            self._save_text(thread_id, live)
            live.acted = True
            live.steps[event.id] = self._add(thread_id, "tool", event.title, event.detail)
        elif isinstance(event, ToolFinished):
            if step := live.steps.pop(event.id, None):
                self.message_changed.emit(self.service.finish_step(step, event.ok, event.output))
        elif isinstance(event, PermissionAsked):
            self._save_text(thread_id, live)
            live.asked.append(event)
            self.state_changed.emit(thread_id)
            self.asked.emit(thread_id)
        elif isinstance(event, PermissionWithdrawn):
            live.asked = [item for item in live.asked if item.id != event.id]
            self.state_changed.emit(thread_id)
        elif isinstance(event, LimitsSeen):
            self.keep_limits(event.limits)
        elif isinstance(event, TurnFinished):
            self._turn_finished(thread_id, live, event)
        elif isinstance(event, Closed):
            self._live.pop(thread_id)
            self._save_text(thread_id, live)
            if live.busy:
                self._add(thread_id, "error", event.error or "O programa do agente fechou.")
                self._end(thread_id, True)

    def _before_first_message(self, token: int, event: object) -> int:
        """Keep what a program says while it has no conversation. One said just before it got one is delivered."""
        if self._ready and self._ready.live.token == token:
            self._ready.said.append(event)
            if isinstance(event, Closed):
                self._ready = None
                self._ready_ends.stop()
            elif isinstance(event, Started):
                self._remember_offer(self._ready.live, event)
            return 0
        return next((item.place[0] for item in self._live.values() if item.token == token), 0)

    def keep_limits(self, limits: tuple[Limit, ...]) -> None:
        if self.service.keep_limits(limits):
            self.tell_limits()

    def tell_limits(self) -> None:
        self.limits_changed.emit()
        for item in self.service.plan_limits():
            key = (item.kind, item.resets_at, item.state)
            if item.state and key not in self._told:
                self._told.add(key)
                self.limit_near.emit(warning(item))

    def _started(self, thread_id: int, live: Live, event: Started) -> None:
        live.opening = False
        live.model = event.model or live.model
        if live.mode == "auto" and event.mode == "default" and not live.warned:
            live.warned = True
            text = "O modo automático não está disponível agora para este modelo ou esta conta. Vou perguntar antes de agir."
            self._add(thread_id, "error", text)
        if event.session_id:
            self.service.update_thread(thread_id, session_id=event.session_id)
        self._remember_offer(live, event)
        self.state_changed.emit(thread_id)

    def _remember_offer(self, live: Live, event: Started) -> None:
        # A light conversation has no skills, but the person can still choose one: it becomes a complete one.
        commands = tuple(self.service.offer(live.engine)[1]) if live.light else event.commands
        if event.models or event.commands:
            self.service.remember_offer(live.engine, event.models, commands)

    def _turn_finished(self, thread_id: int, live: Live, event: TurnFinished) -> None:
        self._save_text(thread_id, live)
        self.service.record_usage(self.service.get_thread(thread_id), event.usage, event.cumulative)
        if live.engine == "claude" and (event.needs_login or not event.error):
            self.service.note_claude(not event.needs_login)
        if event.error:
            self._add(thread_id, "error", event.error)
        elif event.stopped:
            self._add(thread_id, "error", "Parado por você.")
        live.busy = False
        live.asked.clear()
        live.steps.clear()
        if event.needs_login or live.stale:
            # The program that is open does not notice a sign-in made elsewhere.
            self.close(thread_id)
        if event.unavailable:
            self._missing(thread_id, live)
        self._end(thread_id, not event.stopped)

    def _end(self, thread_id: int, by_itself: bool) -> None:
        self.state_changed.emit(thread_id)
        self.finished.emit(thread_id, by_itself)

    def _add(self, thread_id: int, role: str, text: str, detail: str = "") -> AgentMessage:
        message = self.service.add_message(thread_id, role, text, detail)
        self.message_added.emit(message)
        return message

    def _save_text(self, thread_id: int, live: Live, by: str = "") -> None:
        text, live.text = live.text.strip(), ""
        self._changed.discard(thread_id)
        self.text_changed.emit(thread_id, "")
        if text:
            self._add(thread_id, "agent", text, by)

    def _show_text(self) -> None:
        started = perf_counter()
        for thread_id in self._changed:
            if live := self._live.get(thread_id):
                self.text_changed.emit(thread_id, live.text)
        self._changed.clear()
        # A long answer takes longer to draw. Drawing it less often leaves time for the clicks.
        spent = (perf_counter() - started) * 1000
        self._refresh.setInterval(int(min(800, max(SHOW_EVERY_MS, spent * 5))))
