"""What the AI agent is doing now, for everything that shows it, such as the eye.

Whoever knows something tells it, from any thread:

    state.show("listening", agent="claude", source="voice")
    state.level(0.4)                        # how loud the voice is, from 0 to 1, as often as it changes
    state.show("idle", source="voice")      # the voice ended, and what the agent itself does shows again

Each source has its own state, and the one that matters most to the user is the one that shows. An error goes
away by itself.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, Qt, QTimer, Signal

from taskfy.core.persona import DEFAULT_NAME

IDLE, LISTENING, THINKING, SPEAKING, WAITING, ERROR = "idle", "listening", "thinking", "speaking", "waiting", "error"
TEXTS = {
    IDLE: "Em repouso",
    LISTENING: "Ouvindo",
    THINKING: "Pensando",
    SPEAKING: "Falando",
    WAITING: "Esperando a sua confirmação",
    ERROR: "Algo deu errado",
}
ORDER = (LISTENING, SPEAKING, WAITING, ERROR, THINKING, IDLE)
ERROR_MS = 6000


class AgentState(QObject):
    changed = Signal()  # `state`, `agent` or `source` is another one.
    level_changed = Signal(float)
    _told = Signal(str, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.state, self.agent, self.source = IDLE, "", ""
        self.name = DEFAULT_NAME  # Of who the eye is.
        self._sources: dict[str, tuple[str, str]] = {}
        # A signal reaches the interface thread wherever `show` was called from.
        self._told.connect(self._receive, Qt.ConnectionType.AutoConnection)
        self._calm = QTimer(self)
        self._calm.setSingleShot(True)
        self._calm.setInterval(ERROR_MS)
        self._calm.timeout.connect(self._forget_errors)

    def rename(self, name: str) -> None:
        if name != self.name:
            self.name = name
            self.changed.emit()

    def show(self, state: str, *, agent: str | None = None, source: str = "voice") -> None:
        if state not in TEXTS:
            raise ValueError(f"Estado desconhecido: {state}")
        self._told.emit(state, agent, source)

    def level(self, value: float) -> None:
        self.level_changed.emit(max(0.0, min(1.0, float(value))))

    def _receive(self, state: str, agent: str | None, source: str) -> None:
        if agent is None:
            agent = self._sources.get(source, ("", self.agent))[1]
        self._sources.pop(source, None)
        self._sources[source] = (state, agent)  # The latest comes last.
        if state == ERROR:
            self._calm.start()
        self._choose()

    def _forget_errors(self) -> None:
        for source, (state, agent) in self._sources.items():
            if state == ERROR:
                self._sources[source] = (IDLE, agent)
        self._choose()

    def _choose(self) -> None:
        # Between equals, the latest one.
        source, (state, agent) = min(reversed(self._sources.items()), key=lambda item: ORDER.index(item[1][0]))
        if (state, agent, source) != (self.state, self.agent, self.source):
            self.state, self.agent, self.source = state, agent, source
            self.changed.emit()


def follow(state: AgentState, runner) -> None:
    """Tell what the conversations of a runner are doing. The one that waits for the user comes first."""

    def look(*_args) -> None:
        busy = [live for live in runner.open_conversations() if live.busy]
        waiting = next((live for live in busy if live.asked), None)
        if waiting:
            state.show(WAITING, agent=waiting.engine, source="agent")
        elif busy:
            live = next((live for live in busy if live.text), busy[-1])
            state.show(SPEAKING if live.text else THINKING, agent=live.engine, source="agent")
        elif state_of(state) in (WAITING, SPEAKING, THINKING):
            state.show(IDLE, source="agent")

    def state_of(where: AgentState) -> str:
        return where._sources.get("agent", (IDLE, ""))[0]

    def failed(message) -> None:
        if message.role == "error":
            state.show(ERROR, source="agent")

    runner.state_changed.connect(look)
    runner.text_changed.connect(look)
    runner.message_added.connect(failed)
