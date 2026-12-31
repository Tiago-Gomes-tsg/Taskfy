"""Small blocks of the sidebar: what is useful to have at hand while another page is open."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QProgressBar, QVBoxLayout

from taskfy.core.errors import TaskfyError
from taskfy.core.time_utils import format_due, local_today
from taskfy.ui.components.agent_eye import AgentEye
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    clear_layout,
    filling,
    label,
    row,
    toast,
)
from taskfy.ui.motion import Button
from taskfy.ui.utils.outside import plain_tip

# Title and explanation of each block, in the order they appear.
BLOCKS = {
    "tasks": ("Próximas tarefas", "As três que vencem antes"),
    "focus": ("Foco", "O tempo que falta, com pausar e parar"),
    "cards": ("Cartões", "Quantos esperam revisão hoje"),
    "reading": ("Leitura", "O livro que você parou no meio"),
    "gym": ("Treino", "O treino do dia e as séries feitas"),
    "level": ("Nível", "Experiência e dias seguidos"),
    "eye": ("Olho do agente", "Mostra o que o agente está fazendo"),
    "music": ("Player", "Aparece quando há músicas na fila"),
}
# What helps on each page without repeating what the page already shows.
BESIDE = {
    "dashboard": "focus",
    "tasks": "focus",
    "gym": "focus",
    "reports": "level",
    "account": "level",
    "study": "reading",
    "notebooks": "cards",
    "bookshelf": "cards",
}
USUAL = "tasks"


def _line(title: str, detail: str, callback) -> Button:
    line = Button()
    line.clicked.connect(lambda _checked=False: line.answer(callback))
    line.setProperty("buttonRole", "nav")
    line.setAccessibleName(f"{title}. {detail}")
    line.setFixedHeight(28)
    line.setToolTip(plain_tip(title))
    name, extra = ElidedLabel(title, ""), label(detail, "Muted", wrap=False)
    layout = QHBoxLayout(line)
    layout.setContentsMargins(8, 0, 8, 0)
    layout.setSpacing(6)
    layout.addWidget(name, 1)
    if detail:
        layout.addWidget(extra)
    for part in (name, extra):
        part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    return line


class SideBlock(QFrame):
    page_requested = Signal(str)
    task_requested = Signal(int)
    book_requested = Signal(int)
    review_requested = Signal()
    changed = Signal()

    def __init__(self, key: str, services):
        super().__init__()
        self.services = services
        self.setObjectName("SideBlock")
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(6, 7, 6, 7)
        self.column.setSpacing(2)
        heading = label(BLOCKS[key][0], "GroupTitle", wrap=False)
        heading.setContentsMargins(8, 0, 0, 2)
        self.column.addWidget(heading)

    def refresh(self) -> None:
        raise NotImplementedError


class ListBlock(SideBlock):
    """A block made of lines. It is only made again when something in it changed."""

    def __init__(self, key: str, services):
        super().__init__(key, services)
        self.body = QVBoxLayout()
        self.body.setSpacing(0)
        self.column.addLayout(self.body)
        self._shown: object = None

    def show_lines(self, lines: list[tuple], nothing: str) -> None:
        """Each line is (title, detail, callback, identity)."""
        shown = [(title, detail, identity) for title, detail, _callback, identity in lines]
        if shown == self._shown:
            return
        self._shown = shown
        with filling(self.body):
            clear_layout(self.body)
            for title, detail, callback, _identity in lines:
                self.body.addWidget(_line(title, detail, callback))
            if not lines:
                empty = label(nothing)
                empty.setContentsMargins(8, 2, 4, 4)
                self.body.addWidget(empty)


class TasksBlock(ListBlock):
    def refresh(self) -> None:
        self.show_lines(
            [
                (task.title, format_due(task), self._opener(task.id), task.id)
                for task in self.services.task_service.upcoming(3)
            ],
            "Nenhuma tarefa em aberto.",
        )

    def _opener(self, task_id: int):
        return lambda: self.task_requested.emit(task_id)


class CardsBlock(ListBlock):
    def refresh(self) -> None:
        due = sum(deck.due_count for deck in self.services.flashcard_service.list_decks())
        lines = [("Revisar agora", str(due), self.review_requested.emit, 0)] if due else []
        self.show_lines(lines, "Nada para revisar agora.")


class ReadingBlock(ListBlock):
    def refresh(self) -> None:
        book = self.services.book_service.last_read()
        lines = []
        if book:
            lines = [(book.title, f"{book.progress_percent}%", lambda: self.book_requested.emit(book.id), book.id)]
        self.show_lines(lines, "Nenhuma leitura em andamento.")


class GymBlock(ListBlock):
    def refresh(self) -> None:
        workout = self.services.gym_service.workout_for()
        done = sum(len(sets) for sets in self.services.gym_service.today().values())
        detail = "1 série" if done == 1 else f"{done} séries"
        if (swap := self.services.gym_service.swap_of(local_today())) and swap.makes_up:
            detail = f"Reposição, {detail}"
        lines = [(workout.name if workout else "Treino livre", detail, lambda: self.page_requested.emit("gym"), 0)]
        self.show_lines(lines if workout or done else [], "Hoje não há treino marcado.")


class LevelBlock(SideBlock):
    def __init__(self, key: str, services):
        super().__init__(key, services)
        self.text = label("", "", wrap=False)
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        inside = QVBoxLayout()
        inside.setContentsMargins(8, 0, 8, 4)
        inside.setSpacing(6)
        inside.addWidget(self.text)
        inside.addWidget(self.bar)
        self.column.addLayout(inside)

    def refresh(self) -> None:
        self.show_level(self.services.gamification_service.snapshot())

    def show_level(self, data: dict) -> None:
        self.text.setText(f"Nível {data['level']}, {data['xp_into_level']} de 100 XP")
        self.bar.setValue(int(data["xp_to_next_percent"]))
        self.bar.setAccessibleName(f"{data['xp_into_level']} de 100 XP para o próximo nível")


class FocusBlock(SideBlock):
    def __init__(self, key: str, services):
        super().__init__(key, services)
        self.session = None
        self.time = QLabel()
        self.time.setObjectName("SectionTitle")
        self.start_button = button("Focar 25 min", self._start, "play")
        self.pause_button = button("", self._pause, "pause", tooltip="Pausar o foco")
        self.resume_button = button("", self._resume, "play", tooltip="Continuar o foco")
        self.stop_button = button("", self._stop, "stop", tooltip="Parar o foco")
        line = row(self.time, self.start_button, 1, self.pause_button, self.resume_button, self.stop_button, spacing=2)
        line.setContentsMargins(8, 0, 4, 2)
        self.column.addLayout(line)
        self._clock = QTimer(self)
        self._clock.setInterval(1000)
        self._clock.timeout.connect(self._tick)

    def refresh(self) -> None:
        self.session = self.services.focus_service.active_session()
        running = bool(self.session and self.session.state == "running")
        self.start_button.setVisible(not self.session)
        self.time.setVisible(bool(self.session))
        self.pause_button.setVisible(running)
        self.resume_button.setVisible(bool(self.session) and not running)
        self.stop_button.setVisible(bool(self.session))
        self._tick()
        if running and self.isVisible():
            self._clock.start()
        else:
            self._clock.stop()

    def _tick(self) -> None:
        if not self.session:
            return
        passed = self.services.focus_service.elapsed_seconds(self.session)
        planned = (self.session.estimated_minutes or 0) * 60
        minutes, seconds = divmod(max(0, planned - passed) if planned else passed, 60)
        self.time.setText(f"{minutes:02d}:{seconds:02d}")

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        self._clock.stop()

    def _change(self, work, *args) -> None:
        try:
            work(*args)
        except TaskfyError as exc:  # It ended somewhere else in the meantime.
            toast(self, str(exc))
        self.refresh()
        self.changed.emit()

    def _start(self) -> None:
        self._change(self.services.focus_service.start, None, 25)

    def _pause(self) -> None:
        self._change(self.services.focus_service.pause, self.session.id)

    def _resume(self) -> None:
        self._change(self.services.focus_service.resume, self.session.id)

    def _stop(self) -> None:
        self._change(self.services.focus_service.stop, self.session.id)


class EyeBlock(SideBlock):
    def __init__(self, key: str, services, state):
        super().__init__(key, services)
        self.eye = AgentEye(state, line=7)
        self.eye.setFixedHeight(104)
        self.column.addWidget(self.eye)

    def refresh(self) -> None:
        pass


KINDS = {
    "tasks": TasksBlock,
    "focus": FocusBlock,
    "cards": CardsBlock,
    "reading": ReadingBlock,
    "gym": GymBlock,
    "level": LevelBlock,
}


def make_block(key: str, services, agent_state) -> SideBlock:
    return EyeBlock(key, services, agent_state) if key == "eye" else KINDS[key](key, services)
