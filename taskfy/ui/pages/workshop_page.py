from __future__ import annotations

import os
import subprocess
from pathlib import Path

from PySide6.QtCore import QSize, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QLabel,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.services.workshop_service import TOOLS, Tool
from taskfy.integrations.craft.programs import ARTCRAFT_SITE, GROUPS, MANUAL_SITE, PROGRAMS, Program
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.program_room import ProgramRoom, say_goodbye
from taskfy.ui.components.widgets import (
    PAGE_MARGINS,
    ElidedLabel,
    button,
    check_tab,
    clear_layout,
    confirm,
    label,
    last_line,
    page_layout,
    refills,
    row,
    run_busy,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.icons.icon_loader import icon
from taskfy.ui.themes import theme
from taskfy.ui.utils.file_picker import pick_files
from taskfy.ui.utils.worker import run_in_background

# What some tools ask before they run.
QUESTIONS = {
    "pdf_split": [Field("every", "Páginas por arquivo", 1, "number", 5000)],
    "pdf_extract": [Field("pages", "Páginas", hint="Exemplo: 1, 3, 5-8")],
    "images_convert": [
        Field("extension", "Formato", "jpg", "choice", options=(("JPG", "jpg"), ("PNG", "png"), ("WebP", "webp"))),
        Field(
            "side",
            "Tamanho",
            0,
            "choice",
            options=(("Manter", 0), ("Até 1920 px", 1920), ("Até 1080 px", 1080), ("Até 640 px", 640)),
        ),
    ],
    "audio_convert": [
        Field("extension", "Formato", "wav", "choice", options=(("WAV", "wav"), ("FLAC", "flac"))),
        Field("normalize", "Volume", False, "choice", options=(("Manter", False), ("Aumentar até o máximo", True))),
    ],
}


class WorkshopPage(QWidget):
    """Quick work on files, and the ArtCraft programs, which open right here."""

    wide_changed = Signal(bool)  # The program wants the place of the side menu too.
    program_opened = Signal()

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.workshop_service
        self.newer: dict[str, str] = {}
        self.bars: dict[str, tuple[QProgressBar, QLabel]] = {}
        self.mode_buttons = tab_bar(
            (("tools", "Fazer agora", "check"), ("programs", "Programas", "dashboard")), self.set_mode
        )
        self.rooms: dict[str, ProgramRoom] = {}
        self.room_colors: dict[str, dict[str, str]] = {}  # what each open program was given
        self.wide = False
        self.wide_button = button("Ampliar", self.toggle_wide, "sidebar", tooltip="Esconde o menu do lado")
        self.close_button = button("Fechar programa", self.close_program, "close")
        root = page_layout(self, "Oficina", *self.mode_buttons.values(), self.wide_button, self.close_button)
        self.room_tabs = row(spacing=8)
        self.header = root.itemAt(0).layout()
        self.header.insertLayout(2 + len(self.mode_buttons), self.room_tabs)
        self.stack = QStackedWidget()
        self.scrolls = {}
        self.columns = {}
        for key in self.mode_buttons:
            self.scrolls[key], self.columns[key] = scroll_column()
            self.stack.addWidget(self.scrolls[key])
        root.addWidget(self.stack, 1)
        self.timer = QTimer(self)
        self.timer.setInterval(300)
        self.timer.timeout.connect(self._show_progress)
        QApplication.instance().aboutToQuit.connect(self.service.cancel_all)
        QApplication.instance().aboutToQuit.connect(self.leave_programs)
        self.set_mode("tools")

    def set_mode(self, key: str) -> None:
        """Show the quick tools, the list of programs or, by its key, a program that is open."""
        self.mode = key
        check_tab(self.mode_buttons, key)
        room = self.rooms.get(key)
        self.stack.setCurrentWidget(room or self.scrolls[key])
        self.wide_button.setVisible(bool(room))
        self.close_button.setVisible(bool(room))
        left, top, right, bottom = PAGE_MARGINS
        self.layout().setContentsMargins(*((8, 8, 8, 8) if room else (left, top, right, bottom)))
        if self.wide and not room:
            self.toggle_wide()

    def toggle_wide(self) -> None:
        self.wide = not self.wide
        self.wide_button.setText("Mostrar menu" if self.wide else "Ampliar")
        self.wide_changed.emit(self.wide)

    def refresh(self) -> None:
        self._dress_programs()
        self.bars = {}
        self._fill_tools()
        self._fill_programs()
        self._show_progress()

    # Quick tools

    @refills(lambda self: self.columns["tools"])
    def _fill_tools(self) -> None:
        column = self.columns["tools"]
        clear_layout(column)
        column.addWidget(label("O resultado fica ao lado do arquivo escolhido. O original não é alterado."))
        for tool in TOOLS:
            program = PROGRAMS[tool.program]
            if self.service.version(tool.program):
                action = button("Escolher arquivos" if tool.several else "Escolher arquivo", lambda t=tool: self.start_tool(t))
                detail = tool.detail
            else:
                action = button("Ver programa", lambda: self.set_mode("programs"))
                detail = f"{tool.detail} Precisa do {program.name}."
            action.setAccessibleName(f"{action.text()}: {tool.title}")
            column.addWidget(_line(tool.icon, tool.title, detail, action))
        column.addStretch(1)

    def start_tool(self, tool: Tool) -> None:
        files = pick_files(self, tool.title, set(tool.extensions), several=tool.several)
        if not files:
            return
        if len(files) < tool.minimum:
            toast(self, f"Escolha pelo menos {tool.minimum} arquivos.")
        elif questions := QUESTIONS.get(tool.key):
            open_form(self, tool.title, questions, lambda values: self.run_tool(tool, files, **values), "Começar")
        else:
            self.run_tool(tool, files)

    def run_tool(self, tool: Tool, files: list[Path], **options) -> None:
        def done(made: object) -> None:
            text = f"Pronto: {made[0].name}" if len(made) == 1 else f"Pronto: {len(made)} arquivos"
            self.window().toast(text, "Mostrar na pasta", lambda: _show_in_folder(made[0]))

        run_busy(self, f"{tool.title}...", lambda: self.service.run_tool(tool.key, files, **options), done)

    # Programs

    @refills(lambda self: self.columns["programs"])
    def _fill_programs(self) -> None:
        column = self.columns["programs"]
        clear_layout(column)
        intro = label(
            "Programas gratuitos do projeto ArtCraft, sem cadastro. Vários têm português, nas "
            "preferências de cada um. Ainda estão em fase inicial: guarde cópia do que for importante."
        )
        head = row(
            intro,
            button("Procurar atualizações", self.check_updates, "restore"),
            button("Manual", lambda: _browse(MANUAL_SITE), "book"),
        )
        head.setStretch(0, 1)
        column.addLayout(head)
        for group in GROUPS:
            column.addSpacing(4)
            column.addWidget(label(group.title, "GroupTitle"))
            for program in group.programs:
                column.addWidget(self._program_line(program))
        column.addSpacing(4)
        column.addWidget(label("Criação com IA", "GroupTitle"))
        column.addWidget(
            _line(
                "image",
                "ArtCraft",
                "Cria imagens e vídeos com IA. Pede conta e créditos pagos.",
                button("Abrir site", lambda: _browse(ARTCRAFT_SITE), "right"),
            )
        )
        column.addStretch(1)

    def _program_line(self, program: Program) -> QFrame:
        key, version = program.key, self.service.version(program.key)
        if key in self.service.progress:
            bar, status = QProgressBar(), label("", wrap=False)
            bar.setRange(0, 100)
            bar.setFixedWidth(150)
            bar.setTextVisible(False)
            bar.setAccessibleName(f"Instalação do {program.name}")
            self.bars[key] = (bar, status)
            return _line(
                program.icon, program.name, program.purpose, status, bar,
                button("Cancelar", lambda: self.service.cancel_install(key)),
            )  # fmt: skip
        if not version:
            action = button("Instalar", lambda: self.install(key), "download")
            action.setAccessibleName(f"Instalar {program.name}")
            return _line(program.icon, program.name, program.purpose, label(f"{program.megabytes} MB", wrap=False), action)
        actions: list[QWidget] = [label(f"Versão {version}", wrap=False)]
        if key in self.newer:
            actions.append(button("Atualizar", lambda: self.install(key), "download"))
        actions += [
            button("Voltar" if key in self.rooms else "Abrir", lambda: self.open_program(key), "play", primary=True),
            button("", lambda: self.confirm_remove(program), "delete", tooltip=f"Desinstalar {program.name}"),
        ]
        return _line(program.icon, program.name, program.purpose, *actions)

    def install(self, key: str) -> None:
        name = PROGRAMS[key].name

        def done(_version: object) -> None:
            self.newer.pop(key, None)
            self.refresh()
            toast(self, f"{name} instalado.")

        def failed(error: str) -> None:
            self.refresh()
            toast(self, last_line(error, f"O {name} não foi instalado."))

        try:
            self.service.begin_install(key)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self.refresh()
        run_in_background(self, lambda: self.service.finish_install(key), done, failed)

    def _show_progress(self) -> None:
        for key, (bar, status) in self.bars.items():
            percent = self.service.progress.get(key, 100)
            bar.setValue(percent)
            status.setText("Finalizando..." if percent == 100 else f"{percent}%")
        if self.service.progress and not self.timer.isActive():
            self.timer.start()
        elif not self.service.progress:
            self.timer.stop()

    def open_program(self, key: str) -> None:
        if key not in self.rooms:
            program, colors = PROGRAMS[key], theme.colors()
            room = self.rooms[key] = ProgramRoom(program.name)
            self.room_colors[key] = colors
            room.left.connect(lambda appeared: self._program_left(key, appeared))
            self.stack.addWidget(room)
            tab = self.mode_buttons[key] = button(program.name, lambda: self.set_mode(key), program.icon)
            tab.setCheckable(True)
            self.room_tabs.addWidget(tab)
            self.program_opened.emit()
            self._fill_programs()

            def failed(error: str) -> None:
                room.wanted = False
                room.receive(None)
                toast(self, last_line(error, f"O {program.name} não abriu."))

            run_in_background(room, lambda: self.service.open(key, colors, lambda: room.wanted), room.receive, failed)
        self.set_mode(key)

    def close_program(self) -> None:
        """The program itself asks about what was not saved, and may stay open."""
        if room := self.rooms.get(self.mode):
            room.ask_to_close()

    def leave_programs(self) -> None:
        """Taskfy is closing. This must happen before its window goes away, because that would end the programs."""
        say_goodbye(list(self.rooms.values()))

    def _program_left(self, key: str, appeared: bool) -> None:
        wanted = self.rooms[key].wanted
        room, tab = self.rooms.pop(key), self.mode_buttons.pop(key)
        self.room_colors.pop(key)
        if self.mode == key:
            self.set_mode("programs")
        self.stack.removeWidget(room)
        room.deleteLater()
        self.room_tabs.removeWidget(tab)
        tab.deleteLater()
        self._fill_programs()
        if wanted and not appeared:
            name = PROGRAMS[key].name
            toast(self, f"O {name} não abriu. Se ele já estiver aberto em outra janela, feche e tente de novo.")

    def _dress_programs(self) -> None:
        """Give a new theme to the programs that are open."""
        colors = theme.colors()
        late = [key for key, given in self.room_colors.items() if given != colors]
        if not late:
            return
        self.service.change_colors(colors)
        self.room_colors.update(dict.fromkeys(late, colors))
        if waiting := [PROGRAMS[key].name for key in late if not self.service.follows_live(key)]:
            toast(self, f"Para usar as cores novas, feche e abra: {', '.join(waiting)}.")

    def confirm_remove(self, program: Program) -> None:
        def remove() -> None:
            try:
                self.service.remove(program.key)
            except TaskfyError as exc:
                toast(self, str(exc))
            self.refresh()

        confirm(
            self,
            f"Desinstalar o {program.name}?",
            "O programa sai deste computador. Os arquivos que você criou com ele continuam onde estão.",
            "Desinstalar",
            remove,
        )

    def check_updates(self) -> None:
        def done(found: object) -> None:
            self.newer = found
            self.refresh()
            toast(self, f"Atualizações encontradas: {len(found)}" if found else "Tudo atualizado.")

        run_busy(self, "Procurando atualizações...", self.service.newer_versions, done)


def _line(icon_name: str, title: str, detail: str, *actions: QWidget) -> QFrame:
    frame = QFrame()
    frame.setObjectName("TaskCard")
    picture = QLabel()
    picture.setPixmap(icon(icon_name).pixmap(QSize(20, 20)))
    texts = QVBoxLayout()
    texts.setSpacing(1)
    texts.addWidget(ElidedLabel(title, "TaskTitle"))
    texts.addWidget(ElidedLabel(detail, "Muted"))
    layout = row(picture, texts, *actions, spacing=10)
    layout.setStretch(1, 1)
    layout.setContentsMargins(14, 8, 10, 9)
    frame.setLayout(layout)
    return frame


def _browse(address: str) -> None:
    QDesktopServices.openUrl(QUrl(address))


def _show_in_folder(path: Path) -> None:
    if os.name == "nt":
        subprocess.Popen(f'explorer /select,"{path}"')
    else:
        _browse(path.parent.as_uri())
