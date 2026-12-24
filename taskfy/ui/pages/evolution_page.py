from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QLineEdit,
    QPlainTextEdit,
    QProgressBar,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from taskfy.core.time_utils import format_moment
from taskfy.integrations.agents.engines import find_program
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    clear_layout,
    confirm,
    label,
    open_modal,
    page_layout,
    row,
    scroll_column,
    tab_bar,
    toast,
)
from taskfy.ui.dialogs.confirm_dialog import ConfirmDialog
from taskfy.ui.utils.file_picker import pick_any_file
from taskfy_evolution.engine import LIMITS, EvolutionError

BADGES = {
    "waiting": ("Aprovar?", "warn"),
    "working": ("Fazendo", "unknown"),
    "idea": ("Ideia", "unknown"),
    "failed": ("Não deu", "bad"),
    "installed": ("Instalada", "ok"),
    "reverted": ("Desfeita", "unknown"),
}
ORDER = ("working", "waiting", "idea", "failed")
SHOWN_EVENTS = 40


def tokens(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + " mi"
    return f"{round(value / 1000)} mil" if value >= 1000 else str(value)


class EvolutionPage(QWidget):
    """Where the user follows, approves and limits what Taskfy changes in itself."""

    navigate_requested = Signal(str)

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.services = services
        self.engine = services.evolution
        self._loading = False
        self._drawn: object = None
        self.tabs = tab_bar(
            (("changes", "Melhorias", "evolution"), ("history", "Histórico", "timer"), ("settings", "Ajustes", "settings")),
            self.set_mode,
        )
        self.stop_all = button("Parar tudo", self.stop_everything, "stop", danger=True)
        self.stop_all.setToolTip("Para o que está sendo feito e desliga a busca automática e o modo livre")
        root = page_layout(self, "Autoevolução", *self.tabs.values(), self.stop_all)
        root.addWidget(self._build_status())
        self.stack = QStackedWidget()
        for page in (self._build_changes(), self._build_history(), self._build_settings()):
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)
        self.set_mode("changes")

    def set_mode(self, key: str) -> None:
        check_tab(self.tabs, key)
        self.stack.setCurrentIndex(list(self.tabs).index(key))

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if (watch := getattr(self.window(), "evolution_watch", None)) and not self.property("following"):
            self.setProperty("following", True)
            watch.changed.connect(self._changed)

    def _changed(self) -> None:
        if self.isVisible():
            self.refresh()

    def _do(self, action, *arguments) -> bool:
        """Run what a button asks for, and show why when it cannot be done."""
        try:
            action(*arguments)
        except EvolutionError as exc:
            toast(self, str(exc))
            return False
        self.refresh()
        return True

    # What is happening now

    def _build_status(self) -> QFrame:
        self.status_title = label("", "SectionTitle")
        self.status_text = label("")
        self.status_bar = QProgressBar()
        self.status_bar.setRange(0, 0)
        self.status_bar.setTextVisible(False)
        self.status_bar.setAccessibleName("Trabalho em andamento")
        self.stop_button = button("Parar", self.engine.stop, "stop")
        self.open_button = button("Abrir a versão nova", self.restart, "restore", primary=True)
        self.review_button = button("Procurar melhorias", lambda: self._do(self.engine.review), "search")
        self.review_button.setToolTip("O Claude lê o código e sugere o que melhorar. Usa o seu plano.")
        self.updates_button = button("Buscar atualizações", lambda: self._do(self.engine.check_updates), "download")
        self.updates_button.setToolTip("Olha os repositórios que o Taskfy usa. Não gasta do seu plano.")
        texts = QVBoxLayout()
        texts.setSpacing(3)
        for widget in (self.status_title, self.status_text, self.status_bar):
            texts.addWidget(widget)
        line = row(texts, self.stop_button, self.updates_button, self.review_button, self.open_button)
        line.setStretch(0, 1)
        return card("", line)[0]

    def _show_status(self, state: dict) -> None:
        work = self.engine.work
        pending = self.engine.restart_pending()
        settings = state["settings"]
        waiting = sum(item["status"] == "waiting" for item in state["items"])
        if work:
            item = next((item for item in state["items"] if item["id"] == work.item), None)
            title, text = (item["title"] if item else "Trabalhando"), f"{work.text}..."
        elif pending:
            title, text = "Uma versão nova está pronta", "Ela vale quando o Taskfy abrir de novo. Seus dados já têm uma cópia."
        else:
            title = f"{waiting} esperando a sua aprovação" if waiting else "Tudo em dia"
            if settings["free"] and settings["automatic"]:
                text = "Modo livre: o Taskfy procura, testa e instala melhorias sozinho."
            elif settings["automatic"]:
                text = "O Taskfy procura melhorias sozinho e espera a sua aprovação."
            elif settings["free"]:
                text = "Nada começa sozinho. O que você pedir é instalado sem perguntar, depois dos testes."
            else:
                text = "Nada começa sozinho e nada é instalado sem a sua aprovação."
        self.status_title.setText(title)
        self.status_text.setText(text)
        self.status_bar.setVisible(bool(work))
        self.stop_button.setVisible(bool(work))
        self.open_button.setVisible(pending and not work)
        for idle in (self.review_button, self.updates_button):
            idle.setVisible(not work and not pending)
        self.stop_all.setVisible(bool(work or settings["automatic"] or settings["free"]))

    def restart(self) -> None:
        if watch := getattr(self.window(), "evolution_watch", None):
            watch.restart()

    def stop_everything(self) -> None:
        self.engine.stop_everything()
        self.refresh()
        toast(self, "Tudo parado. A busca automática e o modo livre foram desligados.")

    # Changes

    def _build_changes(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.missing, self.missing_layout = card("Falta preparar")
        layout.addWidget(self.missing)
        self.idea = QLineEdit()
        self.idea.setPlaceholderText("O que você quer melhorar no Taskfy? Ex.: deixar o botão de foco maior")
        self.idea.setAccessibleName("O que você quer melhorar no Taskfy")
        self.idea.setMaxLength(4000)
        self.idea.returnPressed.connect(self.add_idea)
        line = row(self.idea, button("Pedir", self.add_idea, "plus", primary=True))
        line.setStretch(0, 1)
        layout.addLayout(line)
        scroll, self.changes = scroll_column()
        layout.addWidget(scroll, 1)
        return page

    def add_idea(self) -> None:
        text = self.idea.text()
        try:
            item_id = self.engine.add_idea(text)
        except EvolutionError as exc:
            toast(self, str(exc))
            return
        self.idea.clear()
        if self.engine.work or self._missing():
            toast(self, "Guardado na lista.")
            self.refresh()
        else:
            self._do(self.engine.improve, item_id)

    def _missing(self) -> list[tuple[str, QWidget]]:
        found = []
        if not self.engine.host.claude():
            text = "Claude Code: entre com a sua conta. É ele que escreve as mudanças."
            found.append((text, button("Abrir Agente", lambda: self.navigate_requested.emit("agent"), "agent")))
        if not self.engine.python():
            text = "Ambiente de testes: sem ele nada é instalado, porque nada pode ser testado."
            found.append((text, button("Preparar", lambda: self.set_mode("settings"), "settings")))
        return found

    def _show_missing(self) -> None:
        missing = self._missing()
        self.missing.setVisible(bool(missing))
        while self.missing_layout.count() > 1:
            clear_layout(self.missing_layout.takeAt(1).layout())
        for text, action in missing:
            line = row(label(text, ""), action)
            line.setStretch(0, 1)
            self.missing_layout.addLayout(line)

    def _show_changes(self, state: dict) -> None:
        clear_layout(self.changes)
        items = [item for item in state["items"] if item["status"] in ORDER]
        items.sort(key=lambda item: (ORDER.index(item["status"]), -item["id"]))
        for item in items:
            self.changes.addWidget(self._item_card(item))
        if not items:
            self.changes.addWidget(
                label("Escreva o que quer melhorar, ou use Procurar melhorias para o Taskfy sugerir.")
            )
        self.changes.addStretch(1)

    def _item_card(self, item: dict) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        name, state = BADGES[item["status"]]
        badge = label(name, "Badge", wrap=False)
        badge.setProperty("state", state)
        badge.setFixedWidth(82)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        texts = QVBoxLayout()
        texts.setSpacing(3)
        title = ElidedLabel(item["title"], "TaskTitle")
        texts.addWidget(title)
        about = [part for part in (item["why"], item["note"]) if part]
        if item["status"] == "waiting" and item["reasons"]:
            about.append(f"Pede a sua atenção: {', '.join(item['reasons'])}. Os testes rodam depois que você aprovar.")
        for part in about:
            texts.addWidget(label(part))
        facts = [f"origem: {item['origin']}", format_moment(item["at"])]
        if item.get("added") is not None and item["status"] in {"waiting", "installed"}:
            facts.append(f"+{item['added']} −{item['removed']} linhas")
        if item["status"] == "waiting" and item.get("tested"):
            facts.append("testes passaram")
        if item["tokens"]:
            facts.append(f"{tokens(item['tokens'])} tokens")
        texts.addWidget(label("  ·  ".join(facts)))
        layout = row(badge, texts, *self._item_actions(item), spacing=10)
        layout.setStretch(1, 1)
        layout.setAlignment(badge, Qt.AlignmentFlag.AlignVCenter)
        layout.setContentsMargins(12, 9, 10, 10)
        frame.setLayout(layout)
        return frame

    def _item_actions(self, item: dict) -> list[QWidget]:
        number, status = item["id"], item["status"]
        idle = not self.engine.work
        actions: list[QWidget] = []
        if item.get("commit") or status == "installed":
            actions.append(button("Ver", lambda: self.show_change(item)))
        if status == "waiting":
            actions.append(button("Aprovar", lambda: self._do(self.engine.approve, number), "check", primary=True))
            actions[-1].setEnabled(idle)
        elif status in {"idea", "failed"}:
            text = "Fazer" if status == "idea" else "Tentar de novo"
            actions.append(button(text, lambda: self._do(self.engine.improve, number), "play"))
            actions[-1].setEnabled(idle)
        if status in {"waiting", "idea", "failed"}:
            actions.append(button("", lambda: self.discard(item), "close", tooltip=f"Descartar: {item['title']}"))
        return actions

    def discard(self, item: dict) -> None:
        def undo() -> None:
            self.engine.restore(item["id"])
            self.refresh()

        if self._do(self.engine.discard, item["id"]):
            show = getattr(self.window(), "toast", None)
            if show:
                show("Melhoria descartada.", "Desfazer", undo)

    def show_change(self, item: dict) -> None:
        content = QWidget()
        content.setObjectName("InlineModal")
        content.setFixedWidth(min(860, max(560, self.width() - 40)))
        layout = QVBoxLayout(content)
        layout.setContentsMargins(22, 18, 22, 20)
        layout.setSpacing(10)
        layout.addWidget(label(item["title"], "DialogTitle"))
        if item["why"]:
            layout.addWidget(label(item["why"], ""))
        code = QPlainTextEdit(self.engine.diff(item["id"]) or "Esta atualização não muda o código do Taskfy.")
        code.setObjectName("CodeText")
        code.setReadOnly(True)
        code.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        code.setAccessibleName("Linhas mudadas")
        code.setMinimumHeight(320)
        layout.addWidget(label("Linhas com + entram, linhas com − saem."))
        layout.addWidget(code, 1)
        close = button("Fechar", lambda: overlay.close())
        actions = [1, close]
        if item["status"] == "waiting" and not self.engine.work:

            def approve() -> None:
                overlay.close()
                self._do(self.engine.approve, item["id"])

            actions.append(button("Aprovar", approve, "check", primary=True))
        layout.addLayout(row(*actions))
        content.initial_focus = close
        overlay = open_modal(self, content)

    # History

    def _build_history(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.version_text = label("", "")
        self.back_button = button("Voltar para a anterior", self.go_back, "restore")
        line = row(self.version_text, self.back_button)
        line.setStretch(0, 1)
        layout.addWidget(card("Versão em uso", line)[0])
        scroll, self.history = scroll_column()
        layout.addWidget(scroll, 1)
        return page

    def _show_history(self, state: dict) -> None:
        version = next((item for item in state["versions"] if item["id"] == state["active"]), None)
        if version:
            moment = format_moment(version["at"])
            text = f"Com melhorias. A última foi: {version['title']} ({moment})."
            if state["trial"]:
                text += " Ainda em prova: se fechar sozinha, o Taskfy volta para a anterior."
        else:
            text = "O programa que você instalou, sem mudanças."
        self.version_text.setText(text)
        self.back_button.setVisible(version is not None)
        self.back_button.setEnabled(not self.engine.work)
        clear_layout(self.history)
        made = [item for item in state["items"] if item["status"] in {"installed", "reverted"}]
        if made:
            self.history.addWidget(label("Melhorias", "SectionTitle"))
        for item in sorted(made, key=lambda item: item["at"], reverse=True):
            self.history.addWidget(self._item_card(item))
        self.history.addWidget(label("O que aconteceu", "SectionTitle"))
        for event in reversed(state["events"][-SHOWN_EVENTS:]):
            when = label(format_moment(event["at"]), wrap=False)
            when.setFixedWidth(120)
            line = row(when, label(event["text"], ""))
            line.setStretch(1, 1)
            self.history.addLayout(line)
        if not state["events"]:
            self.history.addWidget(label("Nada ainda."))
        self.history.addStretch(1)

    def go_back(self) -> None:
        confirm(
            self,
            "Voltar para a versão anterior",
            "A última melhoria sai quando o Taskfy abrir de novo. Seus dados continuam como estão. As cópias "
            "feitas antes de cada melhoria ficam em Backup.",
            "Voltar",
            lambda: self._do(self.engine.go_back),
        )

    # Settings

    def _build_settings(self) -> QWidget:
        scroll, layout = scroll_column()
        layout.setSpacing(12)
        self.automatic = QCheckBox("Procurar e fazer melhorias sozinho")
        self.automatic.toggled.connect(self._change_automatic)
        self.free = QCheckBox("Modo livre: instalar sem me perguntar")
        self.free.clicked.connect(self._change_free)
        layout.addWidget(
            card(
                "Autonomia",
                self.automatic,
                label(
                    "Uma por vez, com o Taskfy aberto, o computador na tomada e memória sobrando. Primeiro o que você "
                    "pediu, depois erros, atualizações e ideias dele."
                ),
                self.free,
                label(
                    "Mesmo no modo livre, tudo passa pelos testes e tem volta. Ele ainda pergunta quando a mudança "
                    "apaga arquivos, usa a internet, abre programas ou mexe em permissões, contas ou no formato dos "
                    "seus dados. As travas, o teto e o modo livre ele nunca muda."
                ),
            )[0]
        )
        self.limit = QComboBox()
        self.limit.setAccessibleName("Teto de uso por mês")
        for value in LIMITS:
            self.limit.addItem(f"{tokens(value)} de tokens por mês", value)
        self.limit.activated.connect(lambda _index: self._do(self.engine.set_limit, self.limit.currentData()))
        self.used_text = label("", "", wrap=False)
        self.used_bar = QProgressBar()
        self.used_bar.setRange(0, 100)
        self.used_bar.setTextVisible(False)
        self.used_bar.setAccessibleName("Uso do teto neste mês")
        layout.addWidget(
            card(
                "Teto de uso",
                label("Escrever melhorias gasta do seu plano do Claude. Ao chegar no teto, o trabalho para na hora."),
                row(self.limit, 1, self.used_text),
                self.used_bar,
            )[0]
        )
        self.python_text = label("", "")
        self.python_prepare = button("Montar para mim", self.prepare_python, "download")
        self.python_choose = button("Usar um Python meu", self.choose_python, "folder")
        layout.addWidget(
            card(
                "Ambiente de testes",
                self.python_text,
                label("Montar baixa cerca de 500 MB do repositório oficial do Python para uma pasta do Taskfy."),
                row(self.python_prepare, self.python_choose, 1),
            )[0]
        )
        self.repository_text = ElidedLabel("", "")
        line = row(self.repository_text, button("Mudar", self.edit_repository, "edit"))
        line.setStretch(0, 1)
        layout.addWidget(
            card(
                "Repositório do Taskfy",
                line,
                label("Se aparecer uma versão mais nova nele, ela entra na lista de melhorias."),
            )[0]
        )
        layout.addStretch(1)
        return scroll

    def _show_settings(self, state: dict) -> None:
        settings = state["settings"]
        self._loading = True
        self.automatic.setChecked(settings["automatic"])
        self.free.setChecked(settings["free"])
        self._loading = False
        limit, used = settings["monthly_tokens"], self.engine.used()
        self.limit.setCurrentIndex(self.limit.findData(limit))
        self.used_text.setText(f"{tokens(used)} usados neste mês")
        self.used_bar.setValue(min(100, round(100 * used / limit)) if limit else 100)
        python = self.engine.python()
        self.python_text.setText(f"Pronto: {python}" if python else "Ainda não foi montado.")
        for action in (self.python_prepare, self.python_choose):
            action.setEnabled(not self.engine.work)
        self.repository_text.setText(settings["repository"] or "Nenhum")

    def _change_automatic(self, on: bool) -> None:
        if not self._loading:
            self._do(self.engine.set_automatic, on)

    def _change_free(self, on: bool) -> None:
        if not on:
            self._do(self.engine.set_free, False)
            return
        self.free.setChecked(False)  # Only the confirmation turns it on.
        dialog = ConfirmDialog(
            "Ligar o modo livre?",
            "O Taskfy vai instalar as melhorias que passarem nos testes sem perguntar. Você pode voltar uma versão "
            "em Histórico ou desligar aqui quando quiser.",
            confirm_text="Ligar modo livre",
        )
        overlay = open_modal(self, dialog)
        dialog.cancelled.connect(overlay.close)

        def accept() -> None:
            overlay.close()
            self._do(self.engine.set_free, True)

        dialog.confirmed.connect(accept)

    def prepare_python(self) -> None:
        self._do(self.engine.prepare_python, find_program)

    def choose_python(self) -> None:
        if path := pick_any_file(self, "Escolher o python.exe"):
            self._do(self.engine.set_python, str(Path(path)))

    def edit_repository(self) -> None:
        def save(values: dict) -> None:
            self._do(self.engine.set_repository, values["address"])

        field = Field("address", "Endereço", self.engine.state()["settings"]["repository"], hint="https://github.com/...")
        open_form(self, "Repositório do Taskfy", [field], save)

    def refresh(self) -> None:
        state = self.engine.state()
        self._show_status(state)
        work = self.engine.work
        # The progress text changes many times a minute. Only it is redrawn then, so clicks and scrolling hold.
        drawn = (state, bool(work), self.engine.host.claude(), self.engine.python(), self.engine.restart_pending())
        if drawn == self._drawn:
            return
        self._drawn = drawn
        self._show_missing()
        self._show_changes(state)
        self._show_history(state)
        self._show_settings(state)
