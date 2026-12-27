"""MCP servers: what connects Claude to other services, for the conversations of Taskfy and of Claude Code."""

from __future__ import annotations

from PySide6.QtCore import QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.integrations.agents.servers import Server
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    button,
    clear_layout,
    confirm,
    label,
    last_line,
    row,
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.pages.agent_plugins import PluginsPanel
from taskfy.ui.utils.worker import run_in_background

ACCOUNT_PAGE = "https://claude.ai/settings/connectors"
STATES = {"ready": "Conectado", "sign_in": "Falta entrar", "failed": "Não respondeu"}
GROUPS = (("user", "Seus servidores"), ("account", "Da sua conta Claude"), ("plugin", "De plugins"))


class ServersPanel(QWidget):
    changed = Signal()

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self.servers: list[Server] = []
        self._loading = False
        scroll, self.column = scroll_column()
        text = label(
            "Um servidor MCP dá ao Claude acesso a um serviço ou programa. O que está aqui vale para as conversas do"
            " Taskfy e do Claude Code neste computador."
        )
        header = row(
            text,
            button("Adicionar por endereço", self.add_address, "plus", primary=True),
            button("Adicionar programa", self.add_command, "plus"),
            button("", self.refresh, "restore", tooltip="Verificar de novo"),
        )
        header.setStretch(0, 1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addLayout(header)
        root.addWidget(scroll, 1)

    def refresh(self) -> None:
        if self._loading:
            return
        self._loading = True
        if not self.servers:
            self._say("O Claude Code está verificando cada servidor…")

        def done(found: list[Server]) -> None:
            self._loading = False
            self.servers = found
            self._show()

        def fail(error: str) -> None:
            self._loading = False
            self._say(last_line(error, "Os servidores não abriram."))

        run_in_background(self, self.service.servers.list, done, fail)

    def _say(self, text: str) -> None:
        clear_layout(self.column)
        self.column.addWidget(label(text))
        self.column.addStretch(1)

    def _show(self) -> None:
        clear_layout(self.column)
        for origin, title in GROUPS:
            found = [item for item in self.servers if item.origin == origin]
            if found:
                self.column.addWidget(label(title, "SectionTitle", wrap=False))
            for item in found:
                self.column.addWidget(PluginsPanel._line(item.title, STATES[item.state], item.target, *self._actions(item)))
        if not any(item.origin == "user" for item in self.servers):
            self.column.addWidget(label("Você ainda não adicionou nenhum servidor seu."))
        self.column.addStretch(1)

    def _actions(self, item: Server) -> list[QWidget]:
        actions = []
        if item.state == "sign_in" and item.origin == "account":
            actions.append(button("Entrar no claude.ai", lambda: QDesktopServices.openUrl(QUrl(ACCOUNT_PAGE)), "profile"))
        elif item.state == "sign_in":
            actions.append(button("Entrar", lambda: self.sign_in(item), "profile", primary=True))
        if item.origin == "user":
            actions.append(button("", lambda: self.confirm_remove(item), "delete", tooltip=f"Remover {item.title}"))
        return actions

    def sign_in(self, item: Server) -> None:
        try:
            self.service.sign_in_server(item.name)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        toast(self, "Entre na página que o Claude Code abriu no navegador e depois verifique de novo.")

    def add_address(self) -> None:
        open_form(
            self,
            "Adicionar servidor por endereço",
            [
                Field("name", "Nome", limit=64, hint="Curto, como github"),
                Field("address", "Endereço", limit=400, hint="https://"),
                Field("header", "Cabeçalho", kind="secret", limit=2000, hint="Só se o serviço pedir, como Authorization: Bearer sua-chave"),
                Field("note", "", "Use só serviços em que você confia. O Claude Code guarda isto nos ajustes dele, neste computador.", kind="note"),
            ],
            lambda values: self._change(lambda: self.service.servers.add_address(values["name"], values["address"], values["header"])),
            "Adicionar",
        )

    def add_command(self) -> None:
        open_form(
            self,
            "Adicionar um programa",
            [
                Field("name", "Nome", limit=64),
                Field("command", "Comando", limit=1000, hint="Como npx -y nome-do-servidor"),
                Field("variables", "Variáveis", kind="text", limit=4000, hint="Uma por linha, como CHAVE=valor"),
                Field("note", "", "Este programa vai rodar no seu computador com tudo o que você pode fazer. Adicione só o que você conhece.", kind="note"),
            ],
            lambda values: self._change(lambda: self.service.servers.add_command(values["name"], values["command"], values["variables"])),
            "Adicionar",
        )

    def confirm_remove(self, item: Server) -> None:
        confirm(
            self,
            "Remover servidor?",
            f"O Claude deixa de usar “{item.title}”, aqui e no Claude Code. Dá para adicionar de novo depois.",
            "Remover",
            lambda: self._change(lambda: self.service.servers.remove(item.name)),
        )

    def _change(self, work) -> None:
        def done(_result: object) -> None:
            self.changed.emit()
            self.refresh()

        run_busy(self, "Falando com o Claude Code...", work, done, "O servidor não foi mudado.")
