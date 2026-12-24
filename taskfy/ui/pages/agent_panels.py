"""The panels of the Agente page about spending and connections."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QApplication, QCheckBox, QFrame, QProgressBar, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.services.agent_service import EngineState
from taskfy.core.vault import known_vaults
from taskfy.integrations.agents.engines import ENGINES, OPENROUTER
from taskfy.ui.agent_remote import ALLOWED
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.stat_card import StatCard
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    clear_layout,
    confirm,
    label,
    last_line,
    row,
    run_busy,
    scroll_column,
    toast,
)
from taskfy.ui.utils.file_picker import pick_folder
from taskfy.ui.utils.worker import run_in_background

ROWS = 12


def number(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def money(value: float) -> str:
    return f"US$ {value:.2f}".replace(".", ",")


class SpendingPanel(QWidget):
    """Tokens of the month, by AI and by conversation, and the limit the user chose."""

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        scroll, self.column = scroll_column()
        self.tokens = StatCard("Tokens neste mês")
        self.cached = StatCard("Reaproveitados", "0", "Contexto repetido, que custa bem menos")
        self.cost = StatCard("Valor na tabela da API")
        stats = row(self.tokens, self.cached, self.cost, spacing=12)
        for index in range(3):
            stats.setStretch(index, 1)
        self.limit_text = label()
        self.limit_bar = QProgressBar()
        self.limit_bar.setTextVisible(False)
        limit_row = row(self.limit_text, button("Definir limite", self.edit_limit, "edit"))
        limit_row.setStretch(0, 1)
        limit, _layout = card("Limite do mês", limit_row, self.limit_bar)
        self.by_engine = QVBoxLayout()
        self.by_thread = QVBoxLayout()
        engines, _layout = card("Por IA e modelo", self.by_engine)
        threads, _layout = card("Por conversa", self.by_thread)
        self.column.addLayout(stats)
        for item in (limit, engines, threads):
            self.column.addWidget(item)
        self.column.addStretch(1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    def refresh(self) -> None:
        rows = self.service.usage()
        total = sum(item["input_tokens"] + item["output_tokens"] for item in rows)
        read, written = (sum(item[key] for item in rows) for key in ("input_tokens", "output_tokens"))
        self.tokens.set_values(number(total), f"{number(read)} lidos, {number(written)} escritos")
        self.cached.value_label.setText(number(sum(item["cached_tokens"] for item in rows)))
        self.cost.set_values(
            money(sum(item["cost_usd"] or 0 for item in rows)),
            "Só para comparar: com a assinatura do Claude, isto não é cobrado à parte",
        )
        limit = self.service.monthly_limit()
        self.limit_bar.setVisible(bool(limit))
        if limit:
            percent = total * 100 // limit
            self.limit_bar.setRange(0, 100)
            self.limit_bar.setValue(min(100, percent))
            self.limit_text.setText(
                f"{percent}% de {number(limit)} tokens. Ao chegar no limite, o Taskfy pergunta antes de cada envio."
            )
        else:
            self.limit_text.setText("Sem limite. Com um limite, o Taskfy pergunta antes de passar dele.")
        self._fill(self.by_engine, rows, self._engine_name)
        self._fill(self.by_thread, rows, self._thread_name)

    @staticmethod
    def _engine_name(item: dict) -> str:
        engine = ENGINES.get(item["engine"])
        name = engine.name if engine else item["engine"]
        return f"{name}  ·  {item['model']}" if item["model"] else name

    @staticmethod
    def _thread_name(item: dict) -> str:
        if not item["thread_title"]:
            return "Cadernos e conversas excluídas"
        project = f"{item['project_name']}  ·  " if item["project_name"] else ""
        return project + item["thread_title"]

    def _fill(self, layout: QVBoxLayout, rows: list[dict], name) -> None:
        clear_layout(layout)
        totals: dict[object, int] = defaultdict(int)
        names = {}
        for item in rows:
            # Two conversations may have the same title.
            key = (item["thread_id"], name(item)) if name is self._thread_name else name(item)
            names[key] = name(item)
            totals[key] += item["input_tokens"] + item["output_tokens"]
        ranking = sorted(totals.items(), key=lambda pair: -pair[1])
        for key, tokens in ranking[:ROWS]:
            line = row(ElidedLabel(names[key]), label(number(tokens), "Muted", wrap=False))
            line.setStretch(0, 1)
            layout.addLayout(line)
        if len(ranking) > ROWS:
            layout.addWidget(label(f"E mais {len(ranking) - ROWS}, com menos uso."))
        if not ranking:
            layout.addWidget(label("Nada usado neste mês."))

    def edit_limit(self) -> None:
        def save(values: dict) -> None:
            self.service.set_monthly_limit(values["limit"] * 1000)
            self.refresh()

        limit = Field(
            "limit",
            "Mil tokens por mês",
            self.service.monthly_limit() // 1000,
            kind="number",
            limit=1_000_000,
            hint="0 deixa sem limite",
        )
        open_form(self, "Limite do mês (0 deixa sem limite)", [limit], save)


class ConnectionsPanel(QWidget):
    """The AIs the user can connect, and the Obsidian vault."""

    changed = Signal()

    def __init__(self, service, voice, parent=None):
        super().__init__(parent)
        self.service = service
        self.voice = voice
        self.states: dict[str, EngineState] = {}
        self._checking = False
        scroll, column = scroll_column()
        self.engines = QVBoxLayout()
        self.engines.setSpacing(8)
        self.vault = QVBoxLayout()
        self.vault.setSpacing(8)
        self.check_button = button("Verificar de novo", self.check, "restore")
        header = row(label("Inteligências artificiais", "SectionTitle", wrap=False), 1, self.check_button)
        column.addLayout(header)
        column.addWidget(
            label("Você entra com a sua própria conta, na janela do programa oficial. O Taskfy não vê a sua senha.")
        )
        column.addLayout(self.engines)
        column.addSpacing(8)
        column.addWidget(label("Seus outros aparelhos", "SectionTitle", wrap=False))
        self.remote = QCheckBox("Usar o agente deste computador pelo celular e pelos outros computadores")
        self.remote.clicked.connect(self.allow_remote)
        column.addWidget(self.remote)
        column.addWidget(
            label("Vale só para os aparelhos conectados em Aparelhos, com este Taskfy aberto.")
        )
        column.addSpacing(8)
        column.addWidget(label("Voz", "SectionTitle", wrap=False))
        self.aloud = QCheckBox("Ler a resposta em voz alta quando eu perguntar falando")
        self.aloud.clicked.connect(lambda on: self.service.settings.set(voice.ANSWER, "true" if on else "false"))
        column.addWidget(self.aloud)
        self.voice_note = label()
        self.voice_remove = button("Remover", self.remove_voice, "delete")
        voice_row = row(self.voice_note, self.voice_remove)
        voice_row.setStretch(0, 1)
        column.addLayout(voice_row)
        column.addSpacing(8)
        column.addWidget(label("Obsidian", "SectionTitle", wrap=False))
        column.addLayout(self.vault)
        column.addStretch(1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    def refresh(self) -> None:
        self.remote.setChecked(self.service.settings.get_bool(ALLOWED))
        self._show_engines()
        self._show_vault()
        self._show_voice()
        self.check()

    def _show_voice(self) -> None:
        ready = self.voice.ready()
        self.aloud.setChecked(self.voice.answers())
        self.voice_remove.setVisible(ready)
        self.voice_note.setText(
            f"Reconhecimento de voz instalado, com {self.voice.megabytes} MB. A sua voz não sai deste computador."
            if ready
            else "Para falar com o agente, clique em Falar em uma conversa. O Taskfy mostra o tamanho antes de baixar."
        )

    def remove_voice(self) -> None:
        def remove() -> None:
            self.voice.remove()
            self._show_voice()

        confirm(self, "Remover o reconhecimento de voz?", "Para falar de novo, será preciso baixar outra vez.", "Remover", remove)

    def allow_remote(self, on: bool) -> None:
        if not on:
            self.service.settings.set(ALLOWED, "false")
            return
        self.remote.setChecked(False)  # Until it is confirmed.

        def allow() -> None:
            self.service.settings.set(ALLOWED, "true")
            self.remote.setChecked(True)

        confirm(
            self,
            "Liberar para os seus aparelhos?",
            "Quem estiver com um aparelho conectado ao seu grupo poderá conversar com o agente, instalar plugins,"
            " gastar os tokens do seu plano e aprovar comandos neste computador.",
            "Liberar",
            allow,
        )

    def check(self) -> None:
        """Claude Code takes seconds to say whether it is signed in."""
        if self._checking:
            return
        self._checking = True
        self.check_button.setEnabled(False)

        def done(states: list[EngineState]) -> None:
            self._checking = False
            self.check_button.setEnabled(True)
            before, self.states = self.states, {state.key: state for state in states}
            if before != self.states:
                self._show_engines()
                self.changed.emit()

        def fail(error: str) -> None:
            self._checking = False
            self.check_button.setEnabled(True)
            toast(self, last_line(error, "Não foi possível verificar."))

        run_in_background(self, lambda: [self.service.engine_state(key) for key in ENGINES], done, fail)

    # AIs

    def _show_engines(self) -> None:
        clear_layout(self.engines)
        for key in ENGINES:
            self.engines.addWidget(self._engine_card(key))

    def _engine_card(self, key: str) -> QFrame:
        engine, state = ENGINES[key], self.states.get(key)
        frame = QFrame()
        frame.setObjectName("TaskCard")
        texts = QVBoxLayout()
        texts.setSpacing(2)
        if not state:
            text, tone = "Verificando…", ""
        elif state.ready:
            text, tone = "Pronto", "ok"
        else:
            text, tone = ("Falta conectar", "warn") if state.installed else ("Não instalado", "")
        badge = label(text, "Badge", wrap=False)
        badge.setProperty("state", tone)
        texts.addLayout(row(label(engine.name, "TaskTitle", wrap=False), badge, 1))
        texts.addWidget(label(engine.account))
        if state and state.installed and (not state.ready or key in {"codex", "grok"}):
            texts.addWidget(label(state.note))
        layout = row(texts)
        layout.setStretch(0, 1)
        layout.setContentsMargins(16, 10, 14, 11)
        if state:
            for action in self._actions(key, state):
                layout.addWidget(action)
        frame.setLayout(layout)
        return frame

    def _actions(self, key: str, state: EngineState) -> list[QWidget]:
        engine = ENGINES[key]
        if key == "hermes":
            if not state.installed:
                return [button("Instalar", self.install_hermes, "download", primary=True)]
            return [button("Escolher modelo", self.edit_hermes, "settings", primary=not state.ready)]
        if not state.installed:
            return [button("Copiar comando", lambda: self._copy(engine.install), "copy", tooltip=engine.install)]
        if key == "claude" and state.ready:
            return []
        return [button("Entrar", lambda: self.login(key), "profile", primary=key == "claude")]

    def _copy(self, command: str) -> None:
        QApplication.clipboard().setText(command)
        toast(self, "Comando copiado. Cole no PowerShell e depois clique em Verificar de novo.")

    def login(self, key: str) -> None:
        try:
            self.service.login(key)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        toast(self, "Termine a entrada na janela que abriu e clique em Verificar de novo.")

    def install_hermes(self) -> None:
        def done(_result: object) -> None:
            self.check()
            self.edit_hermes()

        run_busy(
            self,
            "Baixando o Hermes, cerca de um minuto...",
            self.service.install_hermes,
            done,
            "Não foi possível instalar o Hermes.",
        )

    def edit_hermes(self) -> None:
        now = self.service.hermes_settings()

        def save(values: dict) -> None:
            self.service.save_hermes(values["address"], values["model"], values["key"])
            self.check()

        open_form(
            self,
            "Modelo do Hermes",
            [
                Field("address", "Endereço", now["address"], limit=300, hint=OPENROUTER),
                Field("model", "Modelo", now["model"], hint="O nome que o servidor dá ao modelo"),
                Field(
                    "key",
                    "Chave de API",
                    kind="secret",
                    limit=400,
                    hint="Guardada. Preencha só para trocar" if now["has_key"] else "Fica criptografada neste PC",
                ),
            ],
            save,
        )

    # Obsidian

    def _show_vault(self) -> None:
        clear_layout(self.vault)
        current = self.service.vault()
        if current:
            texts = QVBoxLayout()
            texts.setSpacing(2)
            texts.addWidget(ElidedLabel(current.folder.name, "TaskTitle"))
            texts.addWidget(ElidedLabel(str(current.folder)))
            line = row(texts, button("Desligar", lambda: self.use_vault(None), "close"))
            line.setStretch(0, 1)
            line.setContentsMargins(16, 10, 14, 11)
            frame = QFrame()
            frame.setObjectName("TaskCard")
            frame.setLayout(line)
            self.vault.addWidget(frame)
        else:
            self.vault.addWidget(
                label(
                    "Escolha a pasta das suas notas. O agente passa a buscar, ler e escrever nelas, e o Obsidian"
                    " mostra tudo normalmente. Se você ainda não usa o Obsidian, crie uma pasta nova."
                )
            )
        choices = row()
        for folder in known_vaults()[:3]:
            if not current or folder.resolve() != current.folder:
                choices.addWidget(button(f"Usar {folder.name}", lambda folder=folder: self.use_vault(folder), "check"))
        choices.addWidget(button("Escolher pasta", self.pick_vault, "folder"))
        choices.addWidget(button("Criar pasta nova", self.create_vault, "plus"))
        choices.addStretch(1)
        self.vault.addLayout(choices)

    def pick_vault(self) -> None:
        if folder := pick_folder(self, "Pasta de notas do Obsidian", Path.home()):
            self.use_vault(folder)

    def create_vault(self) -> None:
        if folder := pick_folder(self, "Onde criar a pasta de notas", Path.home() / "Documents"):
            self.use_vault(folder / "Notas do Taskfy", create=True)

    def use_vault(self, folder: Path | None, *, create: bool = False) -> None:
        try:
            self.service.use_vault(folder, create=create)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        self._show_vault()
        toast(self, f"O agente agora usa as notas de {folder.name}." if folder else "Notas desligadas.")
