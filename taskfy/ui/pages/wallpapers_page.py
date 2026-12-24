from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QComboBox, QLineEdit, QWidget

from taskfy.core.text import fold
from taskfy.integrations.wallpaper_engine import Wallpaper
from taskfy.ui.components.empty_state import EmptyState
from taskfy.ui.components.picture_list import Entry, PictureList
from taskfy.ui.components.widgets import (
    ElidedLabel,
    button,
    card,
    last_line,
    page_layout,
    row,
    toast,
)
from taskfy.ui.utils.worker import run_in_background

KINDS = {"scene": "Cena", "video": "Vídeo", "web": "Página"}


class WallpapersPage(QWidget):
    """The wallpapers of Wallpaper Engine: see, choose, pause and mute."""

    def __init__(self, services, parent=None):
        super().__init__(parent)
        self.service = services.wallpaper_service
        self.items: dict[str, Wallpaper] = {}
        self.used = ""
        self.start_button = button("Abrir Wallpaper Engine", self.start, "play", primary=True)
        root = page_layout(
            self, "Papéis de parede", self.start_button, button("Sortear", self.use_random, "restore")
        )
        self.search = QLineEdit()
        self.search.setPlaceholderText("Procurar papel de parede")
        self.search.setAccessibleName("Procurar papel de parede")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._show)
        self.kind = QComboBox()
        self.kind.setAccessibleName("Tipo")
        for text, key in (("Todos os tipos", ""), ("Cenas", "scene"), ("Vídeos", "video"), ("Páginas", "web")):
            self.kind.addItem(text, key)
        self.kind.currentIndexChanged.connect(self._show)
        self.monitor = QComboBox()
        self.monitor.setAccessibleName("Tela")
        for index in range(len(QGuiApplication.screens())):
            self.monitor.addItem(f"Tela {index + 1}", index)
        self.monitor.setVisible(self.monitor.count() > 1)
        self.monitor.currentIndexChanged.connect(lambda _index: self.refresh())
        filters = row(self.search, self.kind, self.monitor)
        filters.setStretch(0, 1)
        root.addLayout(filters)
        self.list = PictureList("Papéis de parede", QSize(150, 150), grid=True, placeholder="image")
        self.list.currentItemChanged.connect(lambda *_items: self._show_chosen())
        self.list.itemActivated.connect(lambda _item: self.use())
        root.addWidget(self.list, 1)
        self.empty = EmptyState("Nada por aqui", "")
        self.empty_text = self.empty.description
        root.addWidget(self.empty, 1)
        self.name = ElidedLabel("", "TaskTitle")
        self.use_button = button("Usar", self.use, "check", primary=True)
        self.bar, layout = card()
        head = row(self.name, self.use_button)
        head.setStretch(0, 1)
        layout.addLayout(head)
        # The program does not say whether it is paused or muted, so each command has its own button.
        layout.addLayout(
            row(
                button("Pausar", lambda: self.command("pause", "Papel de parede pausado."), "pause"),
                button("Continuar", lambda: self.command("play", "Papel de parede em movimento."), "play"),
                button("Silenciar", lambda: self.command("mute", "Papel de parede sem som."), "close"),
                button("Ligar som", lambda: self.command("unmute", "Som do papel de parede ligado."), "music"),
                1,
            )
        )
        root.addWidget(self.bar)
        self.problem = "Lendo os seus papéis de parede..."
        self._show()

    def refresh(self) -> None:
        monitor = self._monitor()

        def ready(result: object) -> None:
            items, self.used, is_open = result
            self.items = {item.id: item for item in items}
            self.problem = ""
            self.start_button.setVisible(not is_open)
            self._show()

        def failed(error: str) -> None:
            self.items, self.problem = {}, last_line(error, "Não foi possível ler os papéis de parede.")
            self._show()

        service = self.service
        run_in_background(
            self, lambda: (service.wallpapers(), service.current(monitor), service.is_open()), ready, failed
        )

    def _monitor(self) -> int:
        return int(self.monitor.currentData() or 0)

    def _show(self, *_args) -> None:
        wanted, kind = fold(self.search.text().strip()), self.kind.currentData()
        shown = [item for item in self.items.values() if wanted in fold(item.title) and kind in ("", item.kind)]
        shown.sort(key=lambda item: item.id != self.used)  # The one in use comes first.
        self.list.set_entries(
            Entry(
                item.id,
                f"Em uso: {item.title}" if item.id == self.used else item.title,
                item.preview,
                f"{item.title}\n{KINDS[item.kind]}",
                item.id == self.used,
            )
            for item in shown
        )
        if shown and not self.list.currentItem():
            self.list.setCurrentRow(0)
        self.list.setVisible(bool(shown))
        self.empty.setVisible(not shown)
        self.empty_text.setText(self.problem or "Nenhum papel de parede com esse nome e tipo.")
        self.bar.setVisible(bool(self.items))
        self._show_chosen()

    def _show_chosen(self) -> None:
        item = self.items.get(self.list.current_key())
        self.name.setText(item.title if item else "")
        self.use_button.setEnabled(bool(item) and item.id != self.used)
        self.use_button.setText("Em uso" if item and item.id == self.used else "Usar")

    def _run(self, work: Callable[[], object], message: Callable[[object], str]) -> None:
        def done(result: object) -> None:
            toast(self, message(result))
            self.refresh()

        run_in_background(self, work, done, lambda error: toast(self, last_line(error, "O comando não funcionou.")))

    def use(self) -> None:
        item, monitor = self.items.get(self.list.current_key()), self._monitor()
        if item and item.id != self.used:
            self._run(lambda: self.service.use(item.id, monitor), lambda _done: f"Em uso: {item.title}")

    def use_random(self) -> None:
        monitor = self._monitor()
        self._run(lambda: self.service.use_random(monitor), lambda item: f"Em uso: {item.title}")

    def command(self, name: str, message: str) -> None:
        self._run(lambda: self.service.command(name), lambda _done: message)

    def start(self) -> None:
        self._run(self.service.open_program, lambda _done: "Abrindo o Wallpaper Engine...")
