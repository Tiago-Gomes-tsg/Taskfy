"""The panel of the Agente page about the plugins and skills of Claude Code."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QCheckBox, QFrame, QLineEdit, QVBoxLayout, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.integrations.agents.plugins import ClaudePlugins, Plugin, Skill
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.install_progress import InstallProgress, summary
from taskfy.ui.components.widgets import (
    ElidedLabel,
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
from taskfy.ui.utils.file_picker import pick_folder
from taskfy.ui.utils.outside import plain_tip
from taskfy.ui.utils.worker import run_in_background

FOUND = 20
NAMED = 12  # Names written in the question before "e mais".


def installs(count: int) -> str:
    return f"{count:,} instalações".replace(",", ".") if count else ""


class PluginsPanel(QWidget):
    changed = Signal()

    def __init__(self, plugins: ClaudePlugins, parent=None):
        super().__init__(parent)
        self.plugins = plugins
        self._loading = False
        self._limit = FOUND
        self._chosen: dict[str, Plugin] = {}
        self._show_account = False
        self._offered_now: list[Plugin] = []
        self.progress = InstallProgress()
        self.progress.stop.connect(self._stop_installing)
        self.progress.retry.connect(self._start)
        self.progress.dismiss.connect(self._dismiss_progress)
        self._watching = QTimer(self)
        self._watching.setInterval(300)
        self._watching.timeout.connect(self._follow)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar plugins e skills")
        self.search.setAccessibleName("Buscar plugins e skills")
        self.search.setClearButtonEnabled(True)
        self._typing = QTimer(self)
        self._typing.setSingleShot(True)
        self._typing.setInterval(200)
        self._typing.timeout.connect(self._search)
        self.search.textChanged.connect(lambda: self._typing.start())
        header = row(
            self.search,
            button("Catálogos", self.show_marketplaces, "category"),
            button("Adicionar skill", self.add_skill, "plus"),
        )
        header.setStretch(0, 1)
        scroll, self.column = scroll_column()
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        root.addLayout(header)
        root.addWidget(self.progress)
        root.addWidget(scroll, 1)

    def refresh(self) -> None:
        self._follow()
        self._load()

    def _load(self) -> None:
        if self._loading:
            return
        self._loading = True
        if not self.column.count():
            self._say("Lendo os plugins do Claude Code…")

        def done(_plugins: object) -> None:
            self._loading = False
            self._show()

        def fail(error: str) -> None:
            self._loading = False
            clear_layout(self.column)
            empty = EmptyState("Os plugins não abriram", last_line(error, "Tente de novo."), "Tentar de novo")
            empty.action_requested.connect(self._load)
            self.column.addWidget(empty)
            self.column.addStretch(1)

        run_in_background(self, lambda: self.plugins.list(fresh=True), done, fail)

    def _say(self, text: str) -> None:
        clear_layout(self.column)
        self.column.addWidget(label(text))
        self.column.addStretch(1)

    def _search(self) -> None:
        self._limit = FOUND
        self._show()

    def _show_more(self) -> None:
        self._limit += FOUND
        self._show()

    def _show(self) -> None:
        if self._loading:
            return
        try:
            everything = self.plugins.list()
        except TaskfyError as exc:
            self._say(str(exc))
            return
        clear_layout(self.column)
        words = self.search.text().lower().split()

        def matches(name: str, description: str) -> bool:
            return all(word in f"{name} {description}".lower() for word in words)

        installed = [item for item in everything if item.installed and matches(item.id, item.description)]
        mine = [item for item in installed if not item.managed]
        if mine or not words:
            self._section("Instalados", [self._installed(item) for item in mine], "Nenhum plugin instalado por você.")
        self._account([item for item in installed if item.managed], bool(words))
        found = self.plugins.find(self.search.text(), self._limit + 1)
        self._offers(found[: self._limit], bool(words))
        if len(found) > self._limit:
            self.column.addLayout(row(button("Mostrar mais", self._show_more, "plus"), 1))
        skills = [item for item in self.plugins.skills() if matches(item.name, item.description)]
        if skills or not words:
            self._section("Suas skills", [self._skill(item) for item in skills], "Nenhuma skill nesta conta do Windows.")
        self.column.addStretch(1)

    def _account(self, plugins: list[Plugin], searching: bool) -> None:
        """Those of the claude.ai account work here too, but are changed there."""
        if not plugins:
            return
        title = label(f"Da conta Claude e do Claude Code ({len(plugins)})", "SectionTitle", wrap=False)
        shown = searching or self._show_account
        if searching:
            self.column.addWidget(title)
        else:
            self.column.addLayout(row(title, 1, button("Ocultar" if shown else "Ver", self._toggle_account)))
        if not shown:
            self.column.addWidget(label("Já funcionam no agente. Para mudar um deles, use o aplicativo do Claude."))
            return
        for item in plugins:
            origin = "Do Claude Code" if item.marketplace == "builtin" else "Da conta"
            self.column.addWidget(
                self._line(item.name, origin if item.enabled else f"{origin}, desligado", item.description)
            )

    def _toggle_account(self) -> None:
        self._show_account = not self._show_account
        self._show()

    def _offers(self, found: list[Plugin], searching: bool) -> None:
        title = label("Para instalar" if searching else "Mais usados, para instalar", "SectionTitle", wrap=False)
        if not found:
            self.column.addWidget(title)
            self.column.addWidget(label("Nenhum plugin encontrado."))
            return
        self._offered_now = [item for item in found if not item.owned]
        self._clear_button = button("Limpar seleção", self._clear_chosen)
        self._install_button = button("Instalar todos", self._install_many, "download")
        self.column.addLayout(row(title, 1, self._clear_button, self._install_button))
        self._count_chosen()
        for item in found:
            self.column.addWidget(self._offered(item))

    def _count_chosen(self) -> None:
        chosen = len(self._chosen)
        text = f"Instalar todos ({len(self._offered_now)})"
        if chosen:
            text = "Instalar o selecionado" if chosen == 1 else f"Instalar os {chosen} selecionados"
        self._install_button.setText(text)
        self._install_button.setEnabled(bool(chosen or self._offered_now))
        self._clear_button.setVisible(bool(chosen))

    def _choose(self, plugin: Plugin, chosen: bool) -> None:
        if chosen:
            self._chosen[plugin.id] = plugin
        else:
            self._chosen.pop(plugin.id, None)
        self._count_chosen()

    def _clear_chosen(self) -> None:
        self._chosen = {}
        self._show()

    def _section(self, title: str, lines: list[QWidget], empty: str) -> None:
        self.column.addWidget(label(title, "SectionTitle", wrap=False))
        for line in lines:
            self.column.addWidget(line)
        if not lines and empty:
            self.column.addWidget(label(empty))

    @staticmethod
    def _line(name: str, detail: str, description: str, *actions: QWidget) -> QFrame:
        frame = QFrame()
        frame.setObjectName("TaskCard")
        texts = QVBoxLayout()
        texts.setSpacing(1)
        title = row(ElidedLabel(name, "TaskTitle"), label(detail, "Muted", wrap=False))
        title.setStretch(0, 1)
        texts.addLayout(title)
        if description:
            texts.addWidget(ElidedLabel(description, "Muted"))
        layout = row(texts, *actions)
        layout.setStretch(0, 1)
        layout.setContentsMargins(14, 8, 12, 9)
        frame.setLayout(layout)
        return frame

    def _installed(self, plugin: Plugin) -> QFrame:
        on = QCheckBox("Ligado")
        on.setChecked(plugin.enabled)
        on.setAccessibleName(f"{plugin.name} ligado")
        on.clicked.connect(
            lambda checked: self._change("enable" if checked else "disable", plugin, "Pronto.")
        )
        return self._line(
            plugin.name,
            plugin.version,
            plugin.description,
            on,
            button("", lambda: self._change("update", plugin, "Plugin atualizado."), "restore",
                   tooltip=f"Atualizar {plugin.name}"),
            button("", lambda: self.remove(plugin), "delete", tooltip=f"Remover {plugin.name}"),
        )  # fmt: skip

    def _offered(self, plugin: Plugin) -> QFrame:
        choose = QCheckBox()
        choose.setChecked(plugin.id in self._chosen)
        choose.setAccessibleName(f"Selecionar {plugin.name}")
        choose.setToolTip(plain_tip(f"Selecionar {plugin.name}"))
        choose.toggled.connect(lambda chosen: self._choose(plugin, chosen))
        return self._line(
            plugin.name,
            "Você já tem um com este nome pela conta" if plugin.owned else installs(plugin.installs),
            plugin.description,
            choose,
            button("Instalar", lambda: self.install(plugin), "download", tooltip=f"Instalar {plugin.name}"),
        )

    def _skill(self, skill: Skill) -> QFrame:
        remove = button("", lambda: self.remove_skill(skill), "delete", tooltip=f"Remover {skill.name}")
        return self._line(f"/{skill.name}", "", skill.description, remove)

    # Changes

    def _work(self, message: str, work: Callable[[], object], done_text: str) -> None:
        def run() -> str:
            # The list is read again even after a refusal, so that the screen shows what is true.
            problem = ""
            try:
                work()
            except TaskfyError as exc:
                problem = str(exc)
            self.plugins.list(fresh=True)
            return problem

        def done(problem: object) -> None:
            self._show()
            if not problem:
                self.changed.emit()
            toast(self, str(problem) or done_text)

        run_busy(self, message, run, done, "O Claude Code não concluiu a mudança.")

    def _change(self, action: str, plugin: Plugin, done: str) -> None:
        self._work(f"Mudando {plugin.name}...", lambda: self.plugins.change(action, plugin.id), done)

    def install(self, plugin: Plugin) -> None:
        self._ask_to_install([plugin])

    def _install_many(self) -> None:
        self._ask_to_install(list(self._chosen.values()) or self._offered_now)

    def _ask_to_install(self, plugins: list[Plugin]) -> None:
        names = ", ".join(item.name for item in plugins[:NAMED])
        if len(plugins) > NAMED:
            names += f" e mais {len(plugins) - NAMED}"
        if len(plugins) == 1:
            title = f"Instalar {plugins[0].name}?"
            origin = f"Origem: {plugins[0].source or f'catálogo {plugins[0].marketplace}'}."
        else:
            title = f"Instalar {len(plugins)} plugins?"
            origin = f"{names}. Catálogo: {', '.join(sorted({item.marketplace for item in plugins}))}."
        confirm(
            self,
            title,
            f"{origin} Um plugin pode executar programas neste computador e ler o que o agente lê."
            " Instale só o que você confia.",
            "Instalar",
            lambda: self._start([item.id for item in plugins]),
        )

    def _start(self, plugin_ids: list[str]) -> None:
        try:
            self.plugins.install_all(plugin_ids)
        except TaskfyError as exc:
            toast(self, str(exc))
            return
        self._chosen = {}
        self._show()
        self._follow()

    def _follow(self) -> None:
        """Show how the installation is going, also when it was asked by the phone."""
        active, steps = self.plugins.progress()
        self.progress.show_steps(active, steps)
        if active:
            self._watching.start()
        elif self._watching.isActive():
            self._watching.stop()
            self._show()
            self.changed.emit()
            toast(self, f"{summary(False, steps)}. Vale a partir da próxima mensagem.")

    def _stop_installing(self) -> None:
        self.plugins.stop_installing()
        self._follow()

    def _dismiss_progress(self) -> None:
        self.plugins.forget_progress()
        self._follow()

    def remove(self, plugin: Plugin) -> None:
        confirm(
            self,
            f"Remover {plugin.name}?",
            "O plugin e os dados que ele guardou são apagados. Você pode instalar de novo depois.",
            "Remover",
            lambda: self._change("uninstall", plugin, f"{plugin.name} removido."),
        )

    def add_skill(self) -> None:
        folder = pick_folder(self, "Pasta da skill, com o arquivo SKILL.md", Path.home())
        if not folder:
            return
        try:
            skill = self.plugins.add_skill(folder)
        except (TaskfyError, OSError) as exc:
            toast(self, str(exc))
            return
        self.changed.emit()
        self._show()
        toast(self, f"Skill /{skill.name} adicionada.")

    def remove_skill(self, skill: Skill) -> None:
        def remove() -> None:
            try:
                kept = self.plugins.remove_skill(skill.name)
            except (TaskfyError, OSError) as exc:
                toast(self, str(exc))
                return
            self.changed.emit()
            self._show()
            toast(self, f"/{skill.name} saiu do Claude Code. A pasta foi guardada em {kept.parent}.")

        confirm(
            self,
            f"Remover /{skill.name}?",
            "O Claude Code deixa de usar esta skill. A pasta dela não é apagada, só guardada em outro lugar.",
            "Remover",
            remove,
        )

    # Marketplaces

    def show_marketplaces(self) -> None:
        def done(found: object) -> None:
            open_form(
                self,
                "Catálogos de plugins",
                [
                    Field(
                        "source",
                        "Adicionar catálogo",
                        limit=300,
                        hint="dono/repositório do GitHub ou endereço https",
                    ),
                    Field(
                        "remove",
                        "Ou remover um destes",
                        "",
                        kind="choice",
                        options=(("Nenhum", ""), *((f"{name} ({address})", name) for name, address in found)),
                    ),
                ],
                save,
                "Aplicar",
            )

        def save(values: dict) -> None:
            source, remove = values["source"].strip(), values["remove"]
            if source:
                self._work(
                    "Lendo o catálogo...", lambda: self.plugins.add_marketplace(source), "Catálogo adicionado."
                )
            elif remove:
                confirm(
                    self,
                    "Remover catálogo?",
                    f"“{remove}” e os plugins instalados a partir dele saem do Claude Code.",
                    "Remover",
                    lambda: self._work(
                        "Removendo o catálogo...",
                        lambda: self.plugins.remove_marketplace(remove),
                        "Catálogo removido.",
                    ),
                )

        run_busy(self, "Lendo os catálogos...", self.plugins.marketplaces, done, "Os catálogos não abriram.")
