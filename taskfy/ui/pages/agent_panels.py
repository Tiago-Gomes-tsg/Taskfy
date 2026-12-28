"""The panels of the Agente page about spending and connections."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.errors import TaskfyError
from taskfy.core.services.agent_service import (
    CHROME,
    GEMINI_MODELS,
    LIGHT,
    MODES,
    RESERVE,
    RESERVE_ALONE,
    SCREEN,
    START_MODE,
    EngineState,
)
from taskfy.core.services.model_places import AUTO, HERE
from taskfy.core.time_utils import format_moment
from taskfy.core.vault import known_vaults
from taskfy.integrations.agents.engines import CHATS, ENGINES, OPENROUTER
from taskfy.integrations.agents.limits import name_of
from taskfy.integrations.agents.local_model import Model
from taskfy.ui.agent_remote import ALLOWED
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.open_folder import warn_if_open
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

    checked = Signal()  # The limits of the plan were read again.

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        self._checking = False
        self.plan = QVBoxLayout()
        self.plan_button = button("Atualizar", self.check_plan, "restore")
        plan_header = row(label("Quanto do seu plano do Claude já foi usado, contando todos os lugares em que você o usa."), self.plan_button)
        plan_header.setStretch(0, 1)
        plan, _layout = card("Limites do plano", plan_header, self.plan)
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
        self.column.addWidget(plan)
        self.column.addLayout(stats)
        for item in (limit, engines, threads):
            self.column.addWidget(item)
        self.column.addStretch(1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    def _show_plan(self, problem: str = "") -> None:
        clear_layout(self.plan)
        found = self.service.plan_limits()
        for item in found:
            back = f" Renova {format_moment(item.resets_at)}." if item.resets_at else ""
            used = "Acabou." if item.state == "over" else f"{item.percent:.0f}% usado."
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setValue(round(item.percent))
            bar.setAccessibleName(name_of(item))
            self.plan.addLayout(row(label(name_of(item), "TaskTitle", wrap=False), 1, label(used + back, "Muted", wrap=False)))
            self.plan.addWidget(bar)
        if problem or not found:
            self.plan.addWidget(label(problem or ("Perguntando ao Claude Code…" if self._checking else "Entre na sua conta Claude, em Conexões, para ver.")))

    def check_plan(self) -> None:
        if self._checking:
            return
        self._checking = True
        self.plan_button.setEnabled(False)

        def ended(problem: str = "") -> None:
            self._checking = False
            self.plan_button.setEnabled(True)
            self._show_plan(problem)
            self.checked.emit()

        run_in_background(
            self, self.service.check_limits, lambda _found: ended(), lambda error: ended(last_line(error, "Os limites não abriram."))
        )

    def refresh(self) -> None:
        self.check_plan()
        self._show_plan()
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

    START_MODES = tuple((key, MODES[key]) for key in ("ask", "edits", "auto"))
    changed = Signal()
    reopen = Signal()  # Something the programs of the conversations only read when they open.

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
        self.places = QWidget()
        places = QVBoxLayout(self.places)
        places.setContentsMargins(0, 8, 0, 0)
        places.addWidget(label("Onde o modelo do PC responde", "SectionTitle", wrap=False))
        self.where = QComboBox()
        self.where.setAccessibleName("Computador que responde com o modelo do PC")
        self.where.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)  # Its names come later.
        self.where.activated.connect(self.choose_place)
        places.addLayout(row(label("Usar", wrap=False), self.where, 1))
        self.where_note = label()
        places.addWidget(self.where_note)
        self.lend = QCheckBox("Emprestar o modelo deste computador aos meus outros aparelhos")
        self.lend.clicked.connect(self.service.places.set_lends)
        places.addWidget(self.lend)
        column.addWidget(self.places)
        column.addSpacing(8)
        column.addWidget(label("Quando o Claude não puder responder", "SectionTitle", wrap=False))
        self.reserve = QComboBox()
        self.reserve.setAccessibleName("IA de reserva")
        self.reserve.activated.connect(lambda: self.service.settings.set(RESERVE, self.reserve.currentData()))
        self.reserve_row = QWidget()
        reserve_row = row(label("Usar primeiro", wrap=False), self.reserve, 1)
        reserve_row.setContentsMargins(0, 0, 0, 0)
        self.reserve_row.setLayout(reserve_row)
        column.addWidget(self.reserve_row)
        self.alone = QCheckBox("Deixar a reserva responder sem me perguntar")
        self.alone.clicked.connect(self.allow_reserve)
        column.addWidget(self.alone)
        self.reserve_note = label()
        column.addWidget(self.reserve_note)
        column.addSpacing(8)
        column.addWidget(label("O que o Claude pode fazer", "SectionTitle", wrap=False))
        self.start_mode = QComboBox()
        self.start_mode.setAccessibleName("Como as novas conversas começam")
        for mode, text in self.START_MODES:
            self.start_mode.addItem(text, mode)
        self.start_mode.activated.connect(lambda: self.service.set_start_mode(self.start_mode.currentData()))
        column.addLayout(row(label("Novas conversas começam em", wrap=False), self.start_mode, 1))
        column.addWidget(
            label(
                "No Automático, o próprio Claude confere cada ação e barra as arriscadas, sem perguntar a cada passo. Isso"
                " é mais seguro que o Livre, mas não é garantia. O modo Livre só pode ser ligado dentro de uma conversa."
            )
        )
        self.light = QCheckBox("Começar leves as conversas fora de um projeto")
        self.light.clicked.connect(lambda on: self.service.settings.set_bool(LIGHT, on))
        column.addWidget(self.light)
        column.addWidget(
            label(
                "Uma conversa leve responde mais rápido e gasta menos do plano. Ela usa as ferramentas do Taskfy e a internet, mas não"
                " skills, plugins, conectores nem comandos. Para trocar, use Leve ou Completa no alto da conversa. Chamar uma skill com / já troca."
            )
        )
        self.hands = QCheckBox("Controle do computador: ver a tela e usar o mouse e o teclado")
        self.hands.clicked.connect(self.allow_screen)
        column.addWidget(self.hands)
        column.addWidget(label("Um aviso fica na tela enquanto isso acontece, com um botão para encerrar. Mexer no mouse também faz ele parar."))
        self.chrome = QCheckBox("Usar o meu Chrome, com a extensão Claude in Chrome")
        self.chrome.clicked.connect(self.allow_chrome)
        column.addWidget(self.chrome)
        column.addWidget(label("Vale nas conversas completas. O Claude usa os sites em que você já entrou. A extensão é da Anthropic e precisa estar instalada e conectada à sua conta."))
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
        self.wake = QCheckBox("Responder quando eu disser “Irmã Olho”, mesmo com a janela fechada")
        self.wake.clicked.connect(self.allow_wake)
        column.addWidget(self.wake)
        self.wake_note = label()
        column.addWidget(self.wake_note)
        self.voice_note = label()
        self.voice_remove = button("Remover", self.remove_voice, "delete")
        voice_row = row(self.voice_note, self.voice_remove)
        voice_row.setStretch(0, 1)
        column.addLayout(voice_row)
        column.addSpacing(8)
        column.addWidget(label("Notas e memória", "SectionTitle", wrap=False))
        column.addLayout(self.vault)
        column.addStretch(1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(scroll)

    def _show_places(self) -> None:
        """Only when there is something to choose: a model somewhere, and more than one computer."""
        known = self.service.places
        here, *others = known.places()
        self.places.setVisible(bool(others) and "local" in self.service.installed_engines())
        self.where.clear()
        for name, place in (("Automático: o mais potente disponível", AUTO), ("Este computador", HERE), *((item.name, item.id) for item in others)):
            self.where.addItem(name, place)
        self.where.setCurrentIndex(max(0, self.where.findData(known.chosen())))
        self.where_note.setText(
            "\n".join(f"{'Este computador' if item is here else item.name}: {item.describe()}." for item in (here, *others))
            + "\nSe o escolhido não puder responder, outro assume. A conversa mostra quem respondeu."
        )
        self.lend.setVisible(self.service.local.ready(self.service.local_folder()))
        self.lend.setChecked(known.lends())

    def choose_place(self) -> None:
        self.service.places.choose(self.where.currentData())
        self._show_places()

    def _show_reserve(self) -> None:
        ready = [key for key in CHATS if key in self.service.installed_engines()]
        self.reserve.clear()
        for key in ready:
            self.reserve.addItem(ENGINES[key].name, key)
        self.reserve.setCurrentIndex(max(0, self.reserve.findData(self.service.reserve())))
        self.reserve_row.setVisible(len(ready) > 1)
        self.alone.setVisible(bool(ready))
        self.alone.setChecked(self.service.reserve_alone())
        self.reserve_note.setText(
            "Se o limite do plano acabar, a conta sair ou faltar internet, um botão na conversa passa a pergunta para a reserva. Ela"
            " recebe só a última pergunta, em uma conversa nova."
            if ready
            else "Conecte o Gemini ou baixe o modelo do PC, acima, para ter uma reserva."
        )

    def allow_reserve(self, on: bool) -> None:
        if not on:
            self.service.settings.set_bool(RESERVE_ALONE, False)
            return
        self.alone.setChecked(False)  # Until it is confirmed.

        def allow() -> None:
            self.service.settings.set_bool(RESERVE_ALONE, True)
            self.alone.setChecked(True)

        confirm(
            self,
            "Deixar a reserva assumir sozinha?",
            "Quando o Claude não puder responder, a sua última pergunta vai direto para a reserva. Se ela for o Gemini gratuito, a"
            " pergunta vai para o Google, que pode ler e usar o texto. As ações que pedem confirmação continuam pedindo.",
            "Deixar",
            allow,
        )

    def refresh(self) -> None:
        self.remote.setChecked(self.service.settings.get_bool(ALLOWED))
        self.hands.setChecked(self.service.settings.get_bool(SCREEN))
        self.chrome.setChecked(self.service.settings.get_bool(CHROME))
        self.light.setChecked(self.service.settings.get_bool(LIGHT, True))
        self.start_mode.setCurrentIndex(max(0, self.start_mode.findData(self.service.settings.get(START_MODE) or "ask")))
        self._show_engines()
        self._show_vault()
        self._show_voice()
        self.check()

    def _allow(self, box: QCheckBox, key: str, on: bool, title: str, text: str) -> None:
        def save(value: bool) -> None:
            self.service.settings.set_bool(key, value)
            box.setChecked(value)
            self.reopen.emit()

        if not on:
            save(False)
            return
        box.setChecked(False)  # Until it is confirmed.
        confirm(self, title, text, "Liberar", lambda: save(True))

    def allow_screen(self, on: bool) -> None:
        self._allow(
            self.hands, SCREEN, on, "Deixar o agente usar este computador?",
            "Ele poderá ver tudo o que estiver na tela, clicar e digitar em qualquer programa aberto, menos no próprio Taskfy."
            " As imagens da tela vão para a Anthropic, como o resto da conversa. Ele pede a sua confirmação, a não ser nos"
            " modos Automático e Livre.",
        )  # fmt: skip

    def allow_chrome(self, on: bool) -> None:
        self._allow(
            self.chrome, CHROME, on, "Deixar o Claude usar o seu Chrome?",
            "Ele poderá abrir páginas, clicar e preencher nos sites em que você já entrou, como e-mail e redes sociais."
            " A extensão também tem as permissões dela, por site.",
        )  # fmt: skip

    def _show_voice(self) -> None:
        ready = self.voice.ready()
        self.wake.setChecked(self.service.settings.get_bool(self.voice.WAKE))
        self.wake_note.setText(
            "O microfone fica ligado, e um detector neste computador espera a frase, sem internet. Nada é gravado nem"
            " enviado antes dela. Depois, a sua pergunta vai para a IA escolhida."
        )
        self.aloud.setChecked(self.voice.answers())
        self.voice_remove.setVisible(ready)
        self.voice_note.setText(
            f"Reconhecimento de voz instalado, com {self.voice.megabytes} MB. A sua voz não sai deste computador."
            if ready
            else "Para falar com o agente, clique em Falar em uma conversa. O Taskfy mostra o tamanho antes de baixar."
        )

    def allow_wake(self, on: bool) -> None:
        call = self.window().wake_call
        if not on:
            call.choose(False)
            return
        self.wake.setChecked(False)  # Until it is confirmed.

        missing = self.voice.missing()

        def turn_on(installed: bool = True) -> None:
            self.wake.setEnabled(True)
            if installed:
                call.choose(True)
            self._show_voice()

        def failed(error: str) -> None:
            self.wake.setEnabled(True)
            self._show_voice()
            toast(self, last_line(error, "O detector não foi instalado."))

        def allow() -> None:
            if not missing:
                turn_on()
                return
            self.wake.setEnabled(False)
            self.wake_note.setText("Baixando. Ela começa a esperar a chamada quando terminar.")
            run_in_background(self, self.voice.install_call, turn_on, failed)

        confirm(
            self, "Deixar o microfone esperando a chamada?",
            "Enquanto o Taskfy estiver aberto, mesmo só no ícone ao lado do relógio, o microfone fica ligado e o Windows"
            " mostra isso. O som é conferido aqui, sem internet, e jogado fora. Ela pode confundir a frase às vezes."
            + (f" É preciso baixar {sum(part.MEGABYTES for part, _folder in missing)} MB, uma vez só." if missing else ""),
            "Baixar e ligar" if missing else "Ligar", allow,
        )  # fmt: skip

    def remove_voice(self) -> None:
        def remove() -> None:
            self.window().wake_call.choose(False)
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
            self._show_places()

        def fail(error: str) -> None:
            self._checking = False
            self.check_button.setEnabled(True)
            toast(self, last_line(error, "Não foi possível verificar."))

        def look() -> list[EngineState]:
            self.service.places.look(now=True)
            return [self.service.engine_state(key) for key in ENGINES]

        run_in_background(self, look, done, fail)

    # AIs

    def _show_engines(self) -> None:
        self._show_reserve()
        self._show_places()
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
            text, tone = ("Falta conectar", "warn") if state.installed else ("Desligado" if key == "gemini" else "Não baixado" if key == "local" else "Não instalado", "")
        badge = label(text, "Badge", wrap=False)
        badge.setProperty("state", tone)
        texts.addLayout(row(label(engine.name, "TaskTitle", wrap=False), badge, 1))
        texts.addWidget(label(engine.account))
        if key == "local" and state and state.ready:
            model = self.service.local.installed(self.service.local_folder())
            card = self.service.local.uses_card(self.service.local_folder())
            texts.addWidget(label(f"{model.name}, {f'na placa {card}' if card else 'no processador'}." if model else state.note))
        if state and state.installed and (not state.ready or key not in {"hermes", *CHATS}):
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
        if key == "gemini":
            if not state.installed:
                return [button("Conectar", self.connect_gemini, "plus")]
            return [button("Trocar", self.edit_gemini, "settings"), button("Remover", self.remove_gemini, "delete")]
        if key == "local":
            if self.service.local.progress is not None:
                return [button(f"Cancelar ({self.service.local.progress}%)", self.service.local.cancel_install, "stop")]
            if not state.installed:
                return [button("Baixar", self.offer_local, "download")]
            change = [button("Trocar modelo", self.offer_local, "download")] if len(self.service.local.models()) > 1 else []
            return [*change, button("Remover", self.remove_local, "delete")]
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

    # Gemini

    def connect_gemini(self) -> None:
        confirm(
            self,
            "Antes de ligar o Gemini gratuito",
            "Na opção gratuita, o Google usa o que você envia para melhorar os produtos dele, e pessoas podem ler. Ele mesmo pede para"
            " não enviar nada pessoal ou confidencial. O Taskfy envia as mensagens dessa conversa e o que as ferramentas responderem,"
            " como as suas tarefas e o cronograma. Nunca envia e-mails, finanças, notas, arquivos, a tela ou a memória da IA.",
            "Entendi, continuar",
            self.edit_gemini,
        )

    def edit_gemini(self) -> None:
        def save(values: dict) -> None:
            self.service.save_gemini(values["key"], values["model"])
            self.check()

        has_key = "gemini" in self.service.installed_engines()
        open_form(
            self,
            "Gemini gratuito",
            [
                Field(
                    "note", "", "Crie a chave em aistudio.google.com/apikey, em um projeto sem cobrança ativada. Com cobrança, o Google cobra pelo"
                    " uso. Os limites da sua conta aparecem em aistudio.google.com/rate-limit.", kind="note",
                ),
                Field("key", "Chave", kind="secret", limit=200, hint="Guardada. Preencha só para trocar" if has_key else "Fica criptografada neste PC"),
                Field("model", "Modelo", self.service.gemini_model(), kind="choice", options=tuple((name, key) for key, name in GEMINI_MODELS)),
            ],
            save,
        )  # fmt: skip

    def remove_gemini(self) -> None:
        def remove() -> None:
            self.service.remove_gemini()
            self.check()

        confirm(self, "Remover o Gemini?", "A chave sai deste computador. Para apagá-la de vez, use também o Google AI Studio.", "Remover", remove)

    # The model of this computer

    def offer_local(self) -> None:
        local, folder = self.service.local, self.service.local_folder()
        now, card, models = local.installed(folder), local.card(), local.models()
        places = ((str(folder), str(folder)),) if now else ((str(folder), str(folder)), ("Escolher outra pasta", ""))

        def size(model: Model) -> str:
            return f"{local.gigabytes(model):.1f} GB".replace(".", ",")

        def pick(model: str) -> None:
            if chosen := pick_folder(self, "Onde guardar o modelo", folder.parent if folder.parent.exists() else Path.home()):
                self.install_local(chosen / "modelo de IA", model)

        def start(values: dict) -> None:
            if values["place"]:
                self.install_local(Path(values["place"]), values["model"])
            else:
                QTimer.singleShot(0, self, lambda: pick(values["model"]))

        open_form(
            self,
            "Trocar o modelo do PC?" if now else "Baixar o modelo do PC?",
            [
                Field(
                    "note", "", "O download vem do Hugging Face, junto com o llama.cpp, programa livre do GitHub, e é feito uma vez só. Depois ele"
                    " funciona sem internet, e o que você pede fica nos seus computadores. Fecha sozinho depois de 10 minutos parado."
                    + (f" Ele vai usar a placa {card.name}. O maior responde melhor." if card else "")
                    + (f" O {now.name}, que está aqui, sai quando o novo terminar de baixar." if now else ""), kind="note",
                ),
                Field(
                    "model", "Modelo", models[-1].key, kind="choice",
                    options=tuple((f"{item.name}: baixa {size(item)}, usa {item.memory} de memória", item.key) for item in models),
                ),
                Field("place", "Guardar em", str(folder), kind="choice", options=places),
            ],
            start,
            "Baixar",
        )  # fmt: skip

    def install_local(self, folder: Path, model: str) -> None:
        watch = QTimer(self)
        watch.timeout.connect(self._show_engines)

        def ended(text: str) -> None:
            watch.stop()
            watch.deleteLater()
            self.check()
            if text:
                toast(self, text)

        run_in_background(
            self,
            lambda: self.service.install_local(folder, model),
            lambda installed: ended("Pronto. Escolha Modelo do PC em uma conversa nova." if installed else ""),
            lambda error: ended(last_line(error, "O modelo não foi baixado.")),
        )
        watch.start(1000)

    def remove_local(self) -> None:
        def remove() -> None:
            self.service.remove_local()
            self.check()

        model = self.service.local.installed(self.service.local_folder())
        if not model:
            return
        confirm(
            self, "Remover o modelo do PC?", f"Libera {self.service.local.gigabytes(model):.1f} GB. Para usar de novo, será preciso baixar outra vez.".replace(".", ",", 1), "Remover", remove,
        )  # fmt: skip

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
                    "Escolha a pasta das suas notas. Elas abrem na página Notas, e o agente passa a buscar, ler, escrever e"
                    " guardar nelas o que precisa lembrar. Serve a mesma pasta do Obsidian, se você usa."
                )
            )
        choices = row()
        for folder in known_vaults()[:3]:
            if not current or folder.resolve() != current.folder:
                choices.addWidget(button(f"Usar {folder.name}", lambda folder=folder: warn_if_open(self, folder, lambda: self.use_vault(folder)), "check"))
        choices.addWidget(button("Escolher pasta", self.pick_vault, "folder"))
        choices.addWidget(button("Criar pasta nova", self.create_vault, "plus"))
        choices.addStretch(1)
        self.vault.addLayout(choices)

    def pick_vault(self) -> None:
        if folder := pick_folder(self, "Pasta das notas", Path.home()):
            warn_if_open(self, folder, lambda: self.use_vault(folder))

    def create_vault(self) -> None:
        if folder := pick_folder(self, "Onde criar a pasta de notas", Path.home() / "Documents"):
            warn_if_open(self, folder, lambda: self.use_vault(folder / "Notas do Taskfy", create=True))

    def use_vault(self, folder: Path | None, *, create: bool = False) -> None:
        try:
            self.service.use_vault(folder, create=create)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        self._show_vault()
        toast(self, f"O agente agora usa as notas de {folder.name}." if folder else "Notas desligadas.")
