"""The panel of the Agente page about the agents the user creates."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.integrations.agents.profiles import MODELS, READING, AgentProfile, ClaudeProfiles
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    button,
    clear_layout,
    confirm,
    label,
    row,
    scroll_column,
    toast,
)
from taskfy.ui.pages.agent_plugins import PluginsPanel


class ProfilesPanel(QWidget):
    changed = Signal()
    talk = Signal(str)  # Id of the agent to start a conversation with.

    def __init__(self, profiles: ClaudeProfiles, parent=None):
        super().__init__(parent)
        self.profiles = profiles
        about = label(
            "Cada agente tem o próprio papel, modelo e permissões. Converse direto com um deles, ou peça na conversa"
            " que ele faça uma parte do trabalho. Eles também aparecem no Claude Code deste computador."
        )
        header = row(about, button("Novo agente", lambda: self.edit(None), "plus", primary=True), spacing=16)
        header.setStretch(0, 1)
        scroll, self.column = scroll_column()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        root.addLayout(header)
        root.addWidget(scroll, 1)

    def refresh(self) -> None:
        clear_layout(self.column)
        found = self.profiles.list()
        for profile in found:
            self.column.addWidget(self._line(profile))
        if not found:
            self.column.addWidget(
                EmptyState(
                    "Nenhum agente criado",
                    "Crie, por exemplo, um professor que explica com perguntas, ou um revisor que só lê e aponta erros.",
                )
            )
        self.column.addStretch(1)

    def _line(self, profile: AgentProfile) -> QWidget:
        kind = [MODELS.get(profile.model, profile.model) if profile.model else "", "Só lê" if profile.tools == READING else ""]
        return PluginsPanel._line(
            profile.title,
            " · ".join(filter(None, kind)),
            profile.description,
            button("Conversar", lambda: self.talk.emit(profile.id), "agent", tooltip=f"Conversar com {profile.title}"),
            button("", lambda: self.edit(profile), "edit", tooltip=f"Editar {profile.title}"),
            button("", lambda: self.remove(profile), "delete", tooltip=f"Remover {profile.title}"),
        )

    def edit(self, profile: AgentProfile | None) -> None:
        now = profile or AgentProfile("", "")
        models = dict(MODELS) | ({} if now.model in MODELS else {now.model: now.model})
        tools = {"": "Tudo, pedindo confirmação", READING: "Só ler arquivos e pesquisar na internet"}
        tools |= {} if now.tools in tools else {now.tools: "Como está no arquivo do agente"}

        def save(values: dict) -> None:
            saved = self.profiles.save(now.id, *(values[key] for key in ("title", "description", "instructions", "model", "tools")))
            self.refresh()
            self.changed.emit()
            toast(self, f"{saved.title} está pronto.")

        open_form(
            self,
            "Editar agente" if profile else "Novo agente",
            [
                Field("title", "Nome", now.title, limit=80, hint="Professor de História"),
                Field("description", "Quando usar", now.description, limit=400, hint="Para o Claude saber quando chamar"),
                Field(
                    "instructions",
                    "Instruções",
                    now.instructions,
                    kind="text",
                    hint="Quem ele é, o que sabe e como deve responder",
                ),
                Field("model", "Modelo", now.model, kind="choice", options=tuple((text, key) for key, text in models.items())),
                Field("tools", "Pode fazer", now.tools, kind="choice", options=tuple((text, key) for key, text in tools.items())),
            ],
            save,
            "Salvar" if profile else "Criar",
        )

    def remove(self, profile: AgentProfile) -> None:
        def remove() -> None:
            try:
                kept = self.profiles.remove(profile.id)
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            self.refresh()
            self.changed.emit()
            toast(self, f"{profile.title} saiu do Claude Code. O arquivo foi guardado em {kept.parent}.")

        confirm(
            self,
            f"Remover {profile.title}?",
            "O Claude Code deixa de usar este agente. As conversas com ele ficam, e pedem outro agente para continuar.",
            "Remover",
            remove,
        )
