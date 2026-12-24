from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QPlainTextEdit

from taskfy.core.cyber.defenses import DEFENSES, Defense, guide
from taskfy.core.cyber.protection import Check
from taskfy.ui.components.check_list import CheckRow, open_link
from taskfy.ui.components.pentest_panel import ToolBrowser, ToolPanel
from taskfy.ui.components.widgets import button, card, confirm, label, last_line, row
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.utils.file_picker import pick_folder
from taskfy.ui.utils.worker import run_in_background

NOTE = "Estas ferramentas só leem e explicam. Elas não apagam nem mudam os seus arquivos."


class DefenseTool(ToolPanel):
    """One protection tool: install it, learn it, practise and use it on a folder."""

    def __init__(self, service, defense: Defense, busy: dict):
        super().__init__(defense.name, defense.about)
        self.service, self.defense, self.busy = service, defense, busy
        self.running = False
        self.install = button(f"Instalar ({defense.size})", self.ask_install, "archive", primary=True)
        self.remove = button("", self.ask_remove, "delete", danger=True, tooltip=f"Remover {defense.name}")
        self.start = button("Escolher pasta" if defense.folder else "Ver agora", self.press, "play", primary=True)
        self.help = button("Como usar", self.show_guide, "book")
        # Which of these two appears is only known when the tool is opened.
        self.install.hide()
        self.remove.hide()
        page = button("Site oficial", lambda: open_link(defense.page))
        self.controls.addLayout(row(self.install, self.start, self.help, page, 1, self.remove))

        self.editor = QPlainTextEdit()
        self.practise = button("Rodar no exercício", self.run_exercise, "play")
        self.open_folder = button("Abrir pasta do exercício", self.show_folder)
        exercise = [self.editor, self.practise, self.open_folder]
        if defense.files:
            name = next(iter(defense.files))
            self.editor.setAccessibleName(f"Exercício: {name}")
            self.editor.setFixedHeight(156)
            self.editor.setStyleSheet("font-family: Consolas, monospace;")
            self.title = label(f"Exercício: {name}", "TaskTitle")
            self.controls.addWidget(self.title)
            self.controls.addWidget(self.editor)
            self.controls.addLayout(row(self.practise, self.open_folder, 1))
        else:
            for item in exercise:
                item.setParent(self)
                item.hide()
        self.show_guide()

    def refresh(self) -> None:
        if self.running:
            return
        ready = self.service.defense_ready(self.defense)
        ours = bool(self.defense.package)
        self.install.setVisible(ours and not ready)
        self.remove.setVisible(ours and ready)
        self.start.setVisible(ready)
        self.practise.setEnabled(ready)
        if self.defense.files and not self.editor.toPlainText():
            self.editor.setPlainText(self.service.exercise_file(self.defense).read_text("utf-8"))
        if not ready and not ours:
            self.say(f"{self.defense.name} não está disponível neste Windows.")

    def show_guide(self) -> None:
        self.say("")
        frames = []
        for title, text in guide(self.defense):
            frame, layout = card(name="TaskCard")
            layout.setContentsMargins(14, 9, 12, 10)
            layout.addWidget(label(title, "TaskTitle"))
            layout.addWidget(label(text, ""))
            frames.append(frame)
        self.results.show(frames)

    def show_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.service.exercise(self.defense))))

    # Running

    def press(self) -> None:
        if self.running:
            self.service.stop_defense.set()
        elif not self.defense.folder:
            self.look(None)
        elif folder := pick_folder(self, "Escolher a pasta para examinar", Path.home()):
            self.look(folder)

    def run_exercise(self) -> None:
        self.service.exercise_file(self.defense).write_text(self.editor.toPlainText(), "utf-8")
        self.look(None)

    def look(self, folder: Path | None) -> None:
        def done(checks: list[Check]) -> None:
            self.results.show([CheckRow(check) for check in checks])

        self.work("Trabalhando...", lambda: self.service.defend(self.defense, folder), done, can_stop=True)

    def work(self, text: str, callback: Callable[[], object], done: Callable, *, can_stop: bool = False) -> None:
        if self.busy["defense"]:
            self.say("Espere a outra ferramenta terminar.")
            return
        self.running = self.busy["defense"] = True
        controls = (self.install, self.remove, self.practise, self.start)
        for item in controls:
            item.setEnabled(item is self.start and can_stop)
        usual = self.start.text()
        if can_stop:
            self.start.setText("Parar")
            self.start.setIcon(icon("stop", "on_primary"))
        self.bar.setRange(0, 0)
        self.bar.show()
        self.say(text)

        def finish(message: str = "") -> None:
            self.running = self.busy["defense"] = False
            self.bar.hide()
            self.start.setText(usual)
            self.start.setIcon(icon("play", "on_primary"))
            for item in controls:
                item.setEnabled(True)
            self.say(message)
            self.refresh()

        def succeeded(result) -> None:
            finish()
            done(result)

        run_in_background(self, callback, succeeded, lambda error: finish(last_line(error, "Não terminou.")))

    # Installing

    def ask_install(self) -> None:
        confirm(
            self, f"Instalar {self.defense.name}?",
            f"O winget, instalador do Windows, vai baixar {self.defense.size} do site oficial e conferir o arquivo. "
            "Não pede administrador e dá para remover aqui mesmo.",
            "Instalar",
            lambda: self.work("Baixando e instalando...", lambda: self.service.install_defense(self.defense), lambda _done: self.say("Instalado.")),
        )

    def ask_remove(self) -> None:
        confirm(
            self, f"Remover {self.defense.name}?", "O programa sai do PC. Os arquivos do exercício ficam.", "Remover",
            lambda: self.work("Removendo...", lambda: self.service.remove_defense(self.defense), lambda _done: self.say("Removido.")),
        )


class DefensePanel(ToolBrowser):
    """The protection tools that run inside Taskfy."""

    def __init__(self, service, parent=None):
        busy = {"defense": False}
        panels = {item.key: (item.name, item.icon, DefenseTool(service, item, busy)) for item in DEFENSES}
        super().__init__(panels, NOTE, service.stop_defense, parent)
