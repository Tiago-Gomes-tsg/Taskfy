from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import QSize, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QLineEdit, QWidget

from taskfy.core.errors import TaskfyError
from taskfy.core.text import fold
from taskfy.integrations.steam.library import Game
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.picture_list import Entry, PictureList
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    check_tab,
    confirm,
    page_layout,
    row,
    run_busy,
    tab_bar,
    toast,
)
from taskfy.ui.utils.worker import run_in_background

KEY_SITE = "https://steamcommunity.com/dev/apikey"
COVER = QSize(132, 198)


class GamesPage(QWidget):
    """The person's Steam games. Steam opens, installs and updates them."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.steam_service
        self.found: list[Game] = []
        self.games: dict[str, Game] = {}
        self.view = "installed"
        self.tabs = tab_bar(
            (("installed", "Instalados", "download"), ("all", "Biblioteca", "list"), ("hidden", "Ocultos", "sidebar")),
            self.set_view,
        )
        self.library_button = button("Trazer biblioteca", self.ask_key, "restore")
        self.forget_button = button("", self.forget_key, "delete", tooltip="Esquecer a chave da Steam")
        self.forget_button.hide()
        root = page_layout(self, "Jogos", *self.tabs.values(), self.forget_button, self.library_button)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar jogo")
        self.search.setAccessibleName("Procurar jogo")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show)
        root.addWidget(self.search)
        self.list = PictureList("Jogos", COVER, grid=True, placeholder="gamepad")
        self.list.currentItemChanged.connect(lambda *_items: self._show_game())
        self.list.itemActivated.connect(lambda _item: self.play())
        root.addWidget(self.list, 1)
        self.empty = EmptyState("", "")
        self.empty_title, self.empty_text = self.empty.title, self.empty.description
        root.addWidget(self.empty, 1)
        self.name, self.detail = ElidedLabel("", "TaskTitle"), ElidedLabel("", "Muted")
        self.play_button = button("Jogar", self.play, "play", primary=True)
        self.store_button = button("", self.open_store, "right", tooltip="Ver na loja da Steam")
        self.hide_button = button("Ocultar", self.toggle_hidden)
        self.bar, layout = card()
        texts = row(self.name, self.hide_button, self.store_button, self.play_button)
        texts.setStretch(0, 1)
        layout.addLayout(texts)
        layout.addWidget(self.detail)
        root.addWidget(self.bar)
        self.covers: dict[int, object] = {}
        self.problem = "Lendo os seus jogos..."
        self.set_view("installed")

    def set_view(self, view: str) -> None:
        self.view = view
        check_tab(self.tabs, view)
        self._show()

    def refresh(self) -> None:
        def read() -> tuple:
            games = self.service.games()
            return games, {game.id: self.service.cover(game.id) for game in games}, self.service.has_key()

        def ready(result: object) -> None:
            self.found, self.covers, has_key = result
            self.problem = ""
            self.forget_button.setVisible(has_key)
            self.library_button.setText("Atualizar biblioteca" if has_key else "Trazer biblioteca")
            self._show()

        def failed(error: str) -> None:
            self.found, self.problem = [], error
            self._show()

        run_in_background(self, read, ready, failed)

    def _show(self, *_args) -> None:
        hidden, wanted = self.service.hidden(), fold(self.search.text().strip())
        shown = [
            game
            for game in self.found
            if wanted in fold(game.name)
            and (game.id in hidden) == (self.view == "hidden")
            and (game.installed or self.view != "installed")
        ]
        self.games = {str(game.id): game for game in shown}
        self.list.set_entries(
            Entry(key, game.name, self.covers.get(game.id), f"{game.name}\n{_describe(game)}")
            for key, game in self.games.items()
        )
        if shown and not self.list.currentItem():
            self.list.setCurrentRow(0)
        self.list.setVisible(bool(shown))
        self.empty.setVisible(not shown)
        self.bar.setVisible(bool(shown))
        self.empty_title.setText("Nada por aqui")
        self.empty_text.setText(self.problem or self._why_empty(wanted))
        self._show_game()

    def _why_empty(self, wanted: str) -> str:
        if wanted:
            return "Nenhum jogo tem esse nome."
        if self.view == "hidden":
            return "Os jogos que você ocultar ficam aqui."
        return "Os jogos instalados pela Steam aparecem aqui."

    def current(self) -> Game | None:
        return self.games.get(self.list.current_key())

    def _show_game(self) -> None:
        if not (game := self.current()):
            return
        self.name.setText(game.name)
        self.detail.setText(_describe(game))
        self.play_button.setText("Jogar" if game.installed else "Instalar")
        self.play_button.setAccessibleName(f"{self.play_button.text()} {game.name}")
        self.hide_button.setText("Mostrar" if self.view == "hidden" else "Ocultar")

    def play(self) -> None:
        if not (game := self.current()):
            return
        try:
            if game.installed:
                self.service.play(game.id)
            else:
                self.service.install(game.id)
        except TaskfyError as exc:
            toast(self, str(exc))
        else:
            toast(self, f"Abrindo {game.name} pela Steam..." if game.installed else "A Steam vai perguntar onde instalar.")

    def open_store(self) -> None:
        if game := self.current():
            try:
                self.service.open_store(game.id)
            except TaskfyError as exc:
                toast(self, str(exc))

    def toggle_hidden(self) -> None:
        if game := self.current():
            self.service.set_hidden(game.id, self.view != "hidden")
            self._show()

    # The whole library

    def ask_key(self) -> None:
        if self.service.has_key():
            run_busy(self, "Buscando a sua biblioteca...", self.service.update_library, self._library_ready)
            return
        QDesktopServices.openUrl(QUrl(KEY_SITE))
        open_form(
            self,
            "Trazer toda a biblioteca",
            [Field("key", "Chave da Steam", kind="secret", limit=64, hint="32 letras e números")],
            self._connect,
            "Buscar jogos",
        ).notice.show_message(
            "Abri a página da Steam que cria a chave. Entre na sua conta, escreva localhost no nome do domínio e "
            "copie a chave para cá. Ela fica criptografada neste computador.",
            timeout_ms=0,
        )

    def _connect(self, values: dict) -> None:
        run_busy(
            self, "Buscando a sua biblioteca...", lambda: self.service.connect(values["key"]), self._library_ready
        )

    def _library_ready(self, count: object) -> None:
        toast(self, f"{count} jogos na sua biblioteca.")
        self.set_view("all")
        self.refresh()

    def forget_key(self) -> None:
        def forget() -> None:
            self.service.disconnect()
            self.refresh()

        confirm(self, "Esquecer a chave?", "Só os jogos instalados continuam na lista.", "Esquecer", forget)


def _describe(game: Game) -> str:
    parts = []
    if game.minutes:
        hours = game.minutes / 60
        parts.append(f"{hours:.0f} h jogadas" if hours >= 10 else f"{hours:.1f} h jogadas".replace(".", ","))
    if game.last_played:
        parts.append(f"última vez em {datetime.fromtimestamp(game.last_played):%d/%m/%Y}")
    if game.size:
        parts.append(f"{game.size / 1024**3:.1f} GB".replace(".", ","))
    if not game.installed:
        parts.append("não instalado")
    return " · ".join(parts) or "Ainda não jogado"
