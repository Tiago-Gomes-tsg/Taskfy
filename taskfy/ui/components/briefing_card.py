"""The summary of the day on the first page: read it, hear it, or put it away until tomorrow."""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QCheckBox, QGridLayout, QVBoxLayout

from taskfy.core.errors import ValidationError
from taskfy.core.time_utils import local_today
from taskfy.ui.components.command_palette import CommandPalette
from taskfy.ui.components.form_dialog import Field, open_form
from taskfy.ui.components.widgets import Panel, button, label, open_modal, row, run_busy, toast
from taskfy.ui.icons.icon_loader import icon

HIDDEN = "briefing.hidden"  # The day in which it was put away.
# Name, icon and page of each line.
PLACES = {
    "tasks": ("Tarefas", "tasks", "tasks"),
    "agenda": ("Agenda", "calendar", "google"),
    "mail": ("E-mails", "gmail", "google"),
    "bills": ("Contas", "wallet", "money"),
    "gym": ("Treino", "dumbbell", "gym"),
    "weather": ("Tempo", "globe", "world"),
    "study": ("Estudo", "cards", "study"),
}


class BriefingCard(Panel):
    page_requested = Signal(str)
    put_away = Signal()

    def __init__(self, services, teller, parent=None):
        super().__init__(parent=parent)
        self.services, self.teller = services, teller
        self.hear_button = button("Ouvir", teller.toggle, "play")
        self.aloud = QCheckBox("Falar ao abrir")
        self.aloud.setToolTip("Conta o resumo em voz alta na primeira vez que você abre o Taskfy no dia")
        self.aloud.setChecked(teller.aloud())
        self.aloud.clicked.connect(teller.set_aloud)
        close = button("", self.hide_today, "close", tooltip="Guardar o resumo até amanhã")
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 8, 10, 10)
        root.setSpacing(4)
        root.addLayout(row(label("Resumo do dia", "SectionTitle", wrap=False), 1, self.aloud, self.hear_button, close))
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(8)
        self.grid.setVerticalSpacing(2)
        self.grid.setColumnStretch(1, 1)
        self.grid.setColumnStretch(3, 1)
        root.addLayout(self.grid)
        self.parts = {}
        for key, (name, icon_name, _page) in PLACES.items():
            go = button(name, lambda k=key: self.open(k), icon_name)
            go.setProperty("buttonRole", "nav")
            text = label("", "")
            text.setAlignment(Qt.AlignmentFlag.AlignVCenter)
            self.parts[key] = (go, text)
        teller.changed.connect(self.refresh)

    def hidden_today(self) -> bool:
        return self.services.settings_service.get(HIDDEN) == local_today().isoformat()

    def hide_today(self) -> None:
        if self.teller.speaking:
            self.teller.toggle()
        self.services.settings_service.set(HIDDEN, local_today().isoformat())
        self.put_away.emit()

    def bring_back(self) -> None:
        self.services.settings_service.set(HIDDEN, "")
        self.put_away.emit()

    def refresh(self) -> None:
        self.hear_button.setText("Calar" if self.teller.speaking else "Ouvir")
        self.hear_button.setIcon(icon("stop" if self.teller.speaking else "play", "text"))
        found = {line.key: line for line in self.teller.lines()}
        place = 0
        for key, (go, text) in self.parts.items():
            self.grid.removeWidget(go)
            self.grid.removeWidget(text)
            line = found.get(key)
            go.setVisible(bool(line))
            text.setVisible(bool(line))
            if not line:
                continue
            text.setText(line.text)
            go.setAccessibleDescription(line.text)
            self.grid.addWidget(go, place // 2, place % 2 * 2)
            self.grid.addWidget(text, place // 2, place % 2 * 2 + 1)
            place += 1

    def open(self, key: str) -> None:
        if key == "weather" and not self.services.world_service.home():
            self.ask_city()
        else:
            self.page_requested.emit(PLACES[key][2])

    def ask_city(self) -> None:
        def search(values: dict) -> None:
            name = values["city"].strip()
            if len(name) < 2:
                raise ValidationError("Escreva o nome da cidade.")
            run_busy(
                self,
                "Procurando a cidade...",
                lambda: self.services.world_service.find_places(name),
                lambda found: self._choose_city(name, found),
                "A busca de cidades não respondeu.",
            )

        open_form(self, "A sua cidade", [Field("city", "Cidade", hint="Como Recife ou Porto Alegre")], search, "Procurar")

    def _choose_city(self, name: str, found: list[dict]) -> None:
        if not found:
            toast(self, f"Não encontrei a cidade {name}.")
            return
        titles = [", ".join(part for part in (item["name"], item["area"]) if part) for item in found]
        palette = CommandPalette([(str(index), title, "globe") for index, title in enumerate(titles)])
        palette.search.setPlaceholderText("Qual destas é a sua?")
        overlay = open_modal(self, palette)
        palette.cancelled.connect(overlay.close)

        def choose(index: str) -> None:
            overlay.close()
            self.services.world_service.set_home(found[int(index)])
            self.teller.look()
            self.refresh()

        palette.command_requested.connect(choose)
