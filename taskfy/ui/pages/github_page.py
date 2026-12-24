from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from taskfy.core.services.github_service import Item, Overview, texts
from taskfy.core.time_utils import format_day
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    confirm,
    label,
    last_line,
    page_layout,
    row,
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.utils.worker import run_in_background

SHOWN = 6
PARTS = (
    ("alerts", "Avisos", "Nenhum aviso novo."),
    ("tasks", "Tarefas", "Nenhuma issue ou pull request em aberto para você."),
    ("projects", "Projetos", "Nenhum projeto. Confira em quais o token pode ler."),
)


class GithubPage(QWidget):
    """Notices, tasks and projects of the person's GitHub. Only shows: whatever changes is done on their site."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.github_service
        self.found: Overview | None = None
        self.open_parts: set[str] = set()
        self._turn = 0
        self.refresh_button = button("Atualizar", self.load, "restore")
        self.leave_button = button("Desconectar", self.confirm_leave)
        root = page_layout(self, "GitHub", self.refresh_button, self.leave_button)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_steps())
        area, self.column = scroll_column()
        self.stack.addWidget(area)
        root.addWidget(self.stack, 1)

    # Connecting

    def _build_steps(self) -> QWidget:
        area, column = scroll_column()
        frame, layout = card("Conectar a sua conta")
        layout.addWidget(label("O Taskfy só lê: não cria, não muda e não apaga nada no GitHub. É feito uma vez, no site deles."))
        for title, detail in texts()["steps"]:
            layout.addSpacing(4)
            layout.addWidget(label(title, "TaskTitle"))
            layout.addWidget(label(detail))
        layout.addSpacing(8)
        layout.addLayout(
            row(
                button("Abrir a página do token", lambda: _browse(texts()["token_page"]), "right"),
                button("Colar o token", self.ask_token, "check", primary=True),
                1,
            )
        )
        column.addWidget(frame)
        column.addStretch(1)
        return area

    def ask_token(self) -> None:
        self._ask("Conectar ao GitHub", "github_pat_...", self.connect_account)

    def ask_alerts(self) -> None:
        self._ask("Ver os avisos", "ghp_...", self.connect_alerts)

    def _ask(self, title: str, hint: str, action) -> None:
        field = Field("token", "Token", kind="secret", limit=320, hint=hint)
        open_form(self, title, [field], lambda values: action(values["token"]), "Conectar")

    def connect_account(self, token: str) -> None:
        def done(login: object) -> None:
            toast(self, f"GitHub conectado: {login}.")
            self.refresh()

        run_busy(self, "Conferindo o token...", lambda: self.service.connect(token), done, "O token não foi aceito.")

    def connect_alerts(self, token: str) -> None:
        run_busy(
            self,
            "Conferindo o token...",
            lambda: self.service.connect_alerts(token),
            lambda _result: self.refresh(),
            "O token não foi aceito.",
        )

    def confirm_leave(self) -> None:
        confirm(
            self,
            "Desconectar o GitHub?",
            "Os tokens guardados neste computador são apagados. O celular não muda. Para apagar também lá, use Settings, "
            "Developer settings, no site do GitHub.",
            "Desconectar",
            self.leave,
        )

    def leave(self) -> None:
        self.service.disconnect()
        self.refresh()

    # Showing

    def refresh(self) -> None:
        connected = self.service.connected()
        self.stack.setCurrentIndex(int(connected))
        self.refresh_button.setVisible(connected)
        self.leave_button.setVisible(connected)
        if connected:
            self.load()
        else:
            self._turn += 1  # An answer still on its way belongs to who left.
            self.found = None
            clear_layout(self.column)

    def load(self) -> None:
        self._turn += 1
        turn = self._turn
        if self.found is None:
            self._message("Lendo o GitHub...")

        def done(found: object) -> None:
            if turn == self._turn:
                self.found = found
                self.draw()
                self._check_account()

        def failed(error: str) -> None:
            if turn != self._turn:
                return
            message = last_line(error, "Não foi possível ler o GitHub.")
            if self.found is None:
                self._message(message)
            else:
                toast(self, message)

        run_in_background(self, self.service.overview, done, failed)

    def _check_account(self) -> None:
        """The token may have been refused while reading."""
        if not self.service.connected():
            toast(self, next(iter(self.found.problems.values()), ""))
            self.refresh()

    def _message(self, text: str) -> None:
        clear_layout(self.column)
        self.column.addWidget(label(text))
        self.column.addStretch(1)

    def draw(self) -> None:
        clear_layout(self.column)
        # The notices go to the end while they only ask for a token.
        parts = PARTS if self.service.has_alerts() else (*PARTS[1:], PARTS[0])
        for part, title, nothing in parts:
            self.column.addWidget(self._part(part, title, nothing))
        self.column.addStretch(1)

    def _part(self, part: str, title: str, nothing: str) -> QWidget:
        items = getattr(self.found, part)
        frame, layout = card(f"{title} ({len(items)})" if items else title)
        problem = self.found.problems.get(part)
        if problem:
            layout.addWidget(label(problem))
        if part == "alerts" and not self.service.has_alerts():
            layout.addWidget(label(texts()["alerts_text"]))
            layout.addLayout(
                row(
                    button("Abrir a página do token", lambda: _browse(texts()["alerts_page"]), "right"),
                    button("Colar o token", self.ask_alerts, "check"),
                    1,
                )
            )
        elif not items and not problem:
            layout.addWidget(label(nothing))
        shown = items if part in self.open_parts else items[:SHOWN]
        for item in shown:
            layout.addLayout(self._row(item))
        if len(items) > len(shown):
            layout.addLayout(row(button(f"Mostrar mais {len(items) - len(shown)}", lambda: self.open_part(part), "down"), 1))
        return frame

    def open_part(self, part: str) -> None:
        self.open_parts.add(part)
        self.draw()

    def _row(self, item: Item):
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(ElidedLabel(item.title, "TaskTitle"))
        names.addWidget(ElidedLabel(item.detail, "Muted"))
        found = row()
        found.addLayout(names, 1)
        found.addWidget(label(day_text(item.when), wrap=False))
        if item.url:
            found.addWidget(button("", lambda: _browse(item.url), "right", tooltip=f"Abrir {item.title} no navegador"))
        return found


def day_text(when: str) -> str:
    try:
        return format_day(datetime.fromisoformat(when).astimezone().date())
    except ValueError:
        return ""


def _browse(address: str) -> None:
    QDesktopServices.openUrl(QUrl(address))
