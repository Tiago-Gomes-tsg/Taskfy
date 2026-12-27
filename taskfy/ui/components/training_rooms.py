from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from taskfy.core.cyber import tools_guide
from taskfy.core.cyber.rooms import ATTACK, DEFENSE, ROOMS, Room, Task
from taskfy.ui.components.check_list import open_link
from taskfy.ui.components.widgets import button, card, clear_layout, label, row, scroll_column


class RoomList(QWidget):
    """The rooms, with what was done in each."""

    def __init__(self, service, chosen: Callable[[Room], None]):
        super().__init__()
        self.service, self.chosen = service, chosen
        self.column = QVBoxLayout(self)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(7)
        self.enter = {}
        self.refresh()

    def refresh(self) -> None:
        clear_layout(self.column)
        self.enter = {}
        for side in (ATTACK, DEFENSE):
            self.column.addWidget(label(f"Salas de {side.lower()}", "TaskTitle"))
            for room in (item for item in ROOMS if item.side == side):
                done, total = len(self.service.room_steps(room)), len(room.tasks)
                frame, layout = card(name="TaskCard")
                layout.setContentsMargins(14, 9, 12, 10)
                texts = QVBoxLayout()
                texts.setSpacing(2)
                texts.addWidget(label(room.title, "TaskTitle"))
                state = "Concluída" if done == total else f"{done} de {total} objetivos"
                texts.addWidget(label(room.what, ""))
                texts.addWidget(label(f"{room.level}, uns {room.minutes} minutos. {state}."))
                enter = button("Rever" if done == total else "Continuar" if done else "Entrar", lambda item=room: self.chosen(item), "play")
                enter.setAccessibleName(f"{enter.text()}: {room.title}")
                self.enter[room.key] = enter
                line = row(texts, enter)
                line.setStretch(0, 1)
                layout.addLayout(line)
                self.column.addWidget(frame)


class TaskCard(QWidget):
    """A goal: the answer, the hints that open one by one and, last, the explanation."""

    def __init__(self, number: int, task: Task, answer: Callable[[str], str]):
        super().__init__()
        self.task, self.answer, self.shown, self.done, self.guided = task, answer, 0, False, True
        frame, layout = card(name="TaskCard")
        layout.setContentsMargins(14, 10, 12, 11)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(frame)
        self.title = label(f"{number}. {task.goal}", "TaskTitle")
        layout.addWidget(self.title)
        self.guide = label(f"Como fazer:\n{numbered(task.guide)}", "")
        layout.addWidget(self.guide)
        self.hints = [label(f"Dica {index}: {text}", "") for index, text in enumerate(task.hints, 1)]
        for hint in self.hints:
            layout.addWidget(hint)
        self.field = QLineEdit()
        self.field.setAccessibleName(f"Resposta do objetivo {number}")
        self.field.setPlaceholderText("Escreva o comando" if task.check else "Sua resposta")
        self.field.returnPressed.connect(self.send)
        self.confirm = button("Conferir", self.send, primary=True)
        self.help = button("Pedir dica", self.ask)
        line = row(self.field, self.confirm, self.help)
        line.setStretch(0, 1)
        if task.challenge:
            self.field.hide()
            self.confirm.hide()
            line.addStretch(1)
        layout.addLayout(line)
        self.verdict = label("Este objetivo é feito no navegador. Quando conseguir, volte aqui: ele vira Certo! sozinho." if task.challenge else "")
        layout.addWidget(self.verdict)
        self.explain = label(f"Explicação: {task.explain}", "")
        layout.addWidget(self.explain)
        self.explained = False
        self._show()

    def set_mode(self, guided: bool) -> None:
        self.guided = guided
        self._show()

    def set_done(self) -> None:
        if not self.done:
            self.done = True
            self.verdict.setText("Certo! Objetivo cumprido.")
            self._show()

    def ask(self) -> None:
        if self.shown < len(self.hints):
            self.shown += 1
        else:
            self.explained = True
        self._show()

    def send(self) -> None:
        if self.done:
            return
        if problem := self.answer(self.field.text()):
            self.verdict.setText(problem)
            self.verdict.show()
        else:
            self.set_done()

    def _show(self) -> None:
        self.guide.setVisible(self.guided and not self.done)
        for index, hint in enumerate(self.hints):
            hint.setVisible(index < self.shown and not self.done)
        self.explain.setVisible(self.explained or self.done)
        self.verdict.setVisible(bool(self.verdict.text()))
        self.help.setVisible(not self.done and not self.explained)
        self.help.setText("Pedir dica" if self.shown < len(self.hints) else "Não consegui, me explique")
        self.field.setEnabled(not self.done)
        self.confirm.setVisible(not self.done and not self.task.challenge)


class RoomView(QWidget):
    """A room open: where to try on top, then the goals and the defence."""

    def __init__(self, service, room: Room, leave: Callable[[], None], open_site: Callable[[], None]):
        super().__init__()
        self.service, self.room = service, room
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(9)
        self.guided = button("Guiado", lambda: self.set_mode(True), "book")
        self.alone = button("Sozinho", lambda: self.set_mode(False), "play")
        for choice in (self.guided, self.alone):
            choice.setCheckable(True)
        head = row(button("Salas", leave, "left"), label(room.title, "SectionTitle", wrap=False), 1, self.guided, self.alone)
        root.addLayout(head)
        area, column = scroll_column()
        root.addWidget(area, 1)
        column.addWidget(label(room.story, ""))
        self.before, layout = card("Antes de começar")
        for title, text in room.before:
            layout.addWidget(label(title, "TaskTitle"))
            layout.addWidget(label(text, ""))
        column.addWidget(self.before)
        self.viewer = QPlainTextEdit()
        self.filter = QLineEdit()
        if room.text:
            self._add_file(column)
        else:
            self.viewer.setParent(self)
            self.viewer.hide()
            self.filter.setParent(self)
            self.filter.hide()
            self.site = button("Abrir o Site de treino", open_site, "play", primary=True)
            column.addLayout(row(self.site, 1))
            column.addWidget(label("O site é de mentira e só abre neste computador."))
        self.cards = []
        for index, task in enumerate(room.tasks):
            item = TaskCard(index + 1, task, lambda text, number=index: self.answer(number, text))
            self.cards.append(item)
            column.addWidget(item)
        self.defend, layout = card("Como se defender", label(room.defend, ""))
        column.addWidget(self.defend)
        column.addStretch(1)
        self.set_mode(True)
        self.refresh()

    def _add_file(self, column: QVBoxLayout) -> None:
        self.filter.setPlaceholderText("Filtrar linhas")
        self.filter.setAccessibleName("Filtrar linhas")
        self.filter.setClearButtonEnabled(True)
        self.filter.textChanged.connect(self.show_lines)
        line = row(label(self.room.name, "TaskTitle", wrap=False), self.filter)
        line.setStretch(1, 1)
        column.addLayout(line)
        self.viewer.setReadOnly(True)
        self.viewer.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.viewer.setAccessibleName(f"Arquivo {self.room.name}")
        self.viewer.setFixedHeight(210)
        self.viewer.setStyleSheet("font-family: Consolas, monospace;")
        column.addWidget(self.viewer)
        self.show_lines("")

    def show_lines(self, wanted: str) -> None:
        lines = [line for line in self.room.text.splitlines() if wanted.casefold() in line.casefold()]
        self.viewer.setPlainText("\n".join(lines) or "Nenhuma linha com esse texto.")

    def set_mode(self, guided: bool) -> None:
        self.guided.setChecked(guided)
        self.alone.setChecked(not guided)
        for item in self.cards:
            item.set_mode(guided)

    def answer(self, index: int, text: str) -> str:
        problem = self.service.answer(self.room, index, text)
        if not problem:
            self.refresh()
        return problem

    def refresh(self) -> None:
        done = self.service.room_steps(self.room)
        for index in done:
            self.cards[index].set_done()
        self.defend.setVisible(len(done) == len(self.cards))


class ToolsGuide(QWidget):
    """How the person installs and starts to use the well-known tools."""

    def __init__(self):
        super().__init__()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(9)
        area, column = scroll_column()
        self.area = area
        root.addWidget(area, 1)
        column.addWidget(label(tools_guide.INTRO, ""))
        for title, items in (("Antes de instalar qualquer uma", tools_guide.BEFORE), ("Ordem de estudo", tools_guide.ORDER)):
            frame, _layout = card(title, label(numbered(items), ""))
            column.addWidget(frame)
        self.tools: dict[str, tuple[QWidget, QWidget, QPushButton]] = {}
        self._add(column, "Para começar, nesta ordem", [tool for tool in tools_guide.TOOLS if tool.install])
        self._add(column, "Para conhecer depois", [tool for tool in tools_guide.TOOLS if tool.later])
        column.addStretch(1)

    def _add(self, column: QVBoxLayout, title: str, tools: list[tools_guide.Tool]) -> None:
        column.addWidget(label(title, "SectionTitle"))
        for tool in tools:
            frame, layout = card(name="TaskCard")
            layout.setContentsMargins(14, 10, 12, 11)
            layout.addWidget(label(tool.name, "TaskTitle"))
            layout.addWidget(label(tool.about, ""))
            layout.addWidget(label(f"{tool.system}." + (f" {tool.later}" if tool.later else "")))
            controls = [button("Site oficial", lambda item=tool: open_link(item.page))]
            if tool.manual:
                controls.append(button("Manual", lambda item=tool: open_link(item.manual)))
            if tool.install:
                steps = QWidget()
                inside = QVBoxLayout(steps)
                inside.setContentsMargins(0, 4, 0, 0)
                for name, text in (
                    ("Como instalar", numbered(tool.install)), ("Primeiro uso", numbered(tool.first)), ("Para defender", tool.defense),
                ):
                    inside.addWidget(label(name, "TaskTitle"))
                    text_label = label(text, "")
                    text_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                    inside.addWidget(text_label)
                steps.hide()
                toggle = button("Passo a passo", lambda key=tool.key: self.toggle(key), "book", primary=True)
                toggle.setAccessibleName(f"Passo a passo: {tool.name}")
                self.tools[tool.key] = (frame, steps, toggle)
                controls.insert(0, toggle)
                layout.addLayout(row(*controls, 1))
                layout.addWidget(steps)
            else:
                layout.addLayout(row(*controls, 1))
            column.addWidget(frame)

    def toggle(self, key: str) -> None:
        _frame, steps, control = self.tools[key]
        steps.setVisible(steps.isHidden())
        control.setText("Passo a passo" if steps.isHidden() else "Fechar")


def numbered(items: tuple[str, ...]) -> str:
    return "\n".join(f"{number}. {item}" for number, item in enumerate(items, 1))
